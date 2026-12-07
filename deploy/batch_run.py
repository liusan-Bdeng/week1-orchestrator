"""从评测集逐条调用 /chat。标准库实现，可在 Windows 或 API 容器内运行。"""
import argparse
import base64
import csv
import hashlib
import http.client
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from contextlib import closing
from pathlib import Path
from tempfile import NamedTemporaryFile

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from eval.task_paths import image_file, path_matches


DECISIONS = {'可退换', '不可退换', '需人工'}
NODES = ['image_understand', 'intent_route', 'graph_retrieve', 'order_query', 'decide']
COLUMNS = ['task_id', 'status', 'decision', 'rule_ids', 'hops', 'gold_answer', 'gold_hit',
           'gold_hops', 'hops_hit', 'path_hit', 'trace_rows', 'attempts', 'http_status',
           'code', 'error', 'run_id', 'duration_ms', 'model', 'tool_mode']
COMPLETE = {'ok', 'domain_error'}
MAX_IMAGE = 10 * 1024 * 1024


def load_tasks(path, expected_count):
    doc = json.loads(path.read_text(encoding='utf-8-sig'))
    items = doc.get('tasks') if isinstance(doc, dict) else doc
    if not isinstance(items, list):
        raise ValueError('评测集应为 JSON 数组或含 tasks 数组的对象。')
    tasks = {}
    for number, task in enumerate(items, 1):
        task_id = task.get('task_id') if isinstance(task, dict) else None
        if not isinstance(task_id, str) or not task_id.strip() or task_id in tasks:
            raise ValueError(f'第 {number} 条的 task_id 缺失或重复。')
        tasks[task_id] = task
    if expected_count is not None:
        if len(tasks) > expected_count:
            raise ValueError('实际任务数超过 --expected-count，请核对评测集。')
        expected_ids = [f't_{i:03d}' for i in range(1, expected_count + 1)]
        if tasks.keys() <= set(expected_ids):
            return [(task_id, tasks.get(task_id)) for task_id in expected_ids]
        # 非 t_NNN 命名时不能推测缺少的 ID，保留空 ID 并显式标缺。
        return list(tasks.items()) + [(None, None)] * (expected_count - len(tasks))
    if not tasks:
        raise ValueError('评测集为空。')
    return list(tasks.items())


def prepare(task, dataset_dir, endpoint, formal=False):
    signature = hashlib.sha256(json.dumps(['c-v1.1', formal, endpoint, task], ensure_ascii=False, sort_keys=True).encode())
    for key in ('query', 'image_path', 'gold_answer'):
        if not isinstance(task.get(key), str) or not task[key].strip():
            return signature.hexdigest(), None, 'missing_' + key
    if task['gold_answer'] not in DECISIONS:
        return signature.hexdigest(), None, 'invalid_gold_answer'
    path = image_file(dataset_dir, task['image_path'])
    try:
        with path.open('rb') as stream:
            data = stream.read(MAX_IMAGE + 1)
    except OSError:
        return signature.hexdigest(), None, 'missing_image'
    if len(data) > MAX_IMAGE:
        return signature.hexdigest(), None, 'image_too_large'
    signature.update(data)
    body = {k: task[k] for k in ('task_id', 'query', 'order_id', 'product_id') if task.get(k) is not None}
    body.update(image_base64=base64.b64encode(data).decode('ascii'), image_name=path.name)
    return signature.hexdigest(), body, None


def submit(endpoint, payload, timeout, formal=False):
    headers = {'Content-Type': 'application/json'}
    if formal:
        headers['X-Eval-Mode'] = 'real-cache'
    request = urllib.request.Request(endpoint, json.dumps(payload, ensure_ascii=False).encode(),
                                     headers=headers, method='POST')
    try:
        try:
            reply = urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            reply = exc
        with reply:
            status, raw = reply.status, reply.read()
    except (OSError, http.client.HTTPException):
        return {'status': 'failed', 'code': 'network_error'}, True
    retry = status in (408, 429) or status >= 500
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError
        trace = data.get('trace', [])
        if not isinstance(trace, list) or any(not isinstance(row, dict) or
                row.get('task_id') != payload['task_id'] or row.get('seq') != i or
                type(row.get('duration_ms')) is not int or row['duration_ms'] < 0 or
                not all(isinstance(row.get(k), str) for k in ('node', 'status')) or
                not all(isinstance(row.get(k), (str, dict)) for k in ('input_digest', 'output_digest'))
                for i, row in enumerate(trace, 1)):
            raise ValueError
        result = {'http_status': status, 'trace': trace, 'error': data.get('error'), 'code': data.get('code')}
        if status != 200:
            result.update(status='failed', code=data.get('code') or f'http_{status}')
            if result['code'] in ('workflow_unavailable', 'formal_mode_unavailable') and formal:
                retry = False
            return result, retry
        if (data.get('task_id') != payload['task_id'] or data.get('decision') not in DECISIONS
                or type(data.get('hops')) is not int or data['hops'] < 0
                or not isinstance(data.get('rule_ids'), list) or not all(isinstance(r, str) for r in data['rule_ids'])
                or not isinstance(data.get('reasoning'), dict)
                or data.get('error') not in (None, 'E01', 'E02', 'E03', 'E04')
                or (data.get('error') and data['decision'] != '需人工')):
            raise ValueError
        result.update({k: data.get(k) for k in ('decision', 'rule_ids', 'hops', 'reasoning', 'reason',
                                                'rule_evidence', 'run_id', 'duration_ms', 'model')})
        result['tool_mode'] = trace[0].get('tool_mode') if trace else None
        result['status'] = 'domain_error' if result['error'] else 'ok'
        if not trace or ((formal or not result['error']) and [row['node'] for row in trace] != NODES):
            result.update(status='incomplete_trace', code='incomplete_trace')
        elif formal:
            # E01/E03/E04 或未实际查库的 E02 不提供可评分的图谱裁决。
            calls = [call for row in trace for call in row.get('tool_calls', [])]
            if any(not isinstance(call, dict) for call in calls):
                raise ValueError('invalid tool call')
            if not data.get('run_id') or any(
                    row.get('run_id') != data['run_id'] or row.get('version') != 'week2-c-v1.1-r3' or
                    row.get('tool_mode') != 'real-cache' or row.get('a_demo_policy') is not False or row.get('a_window_first',False) is not False for row in trace):
                result.update(status='unscorable', code='wrong_evaluation_mode')
            elif result['error'] in ('E01', 'E03', 'E04') or any('exception_type' in call for call in calls):
                result.update(status='unscorable', code='upstream_error')
            elif not any(call.get('tool') == 'retrieve_policy' and call.get('kind') == 'retrieval' and
                         isinstance(call.get('meta'), dict) and call['meta'].get('source') == 'neo4j-a3' and call['meta'].get('adapter') == 'graph.week2.retrieval.retrieve' and call['meta'].get('query_failed') is False
                         for call in calls):
                result.update(status='unscorable', code='no_graph_result')
        return result, False
    except (ValueError, TypeError, KeyError):
        return {'status': 'failed', 'code': 'invalid_response', 'http_status': status}, retry


def record(db, task_id, signature, result):
    db.execute('INSERT INTO attempts(task_id, signature, result) VALUES (?, ?, ?)',
               (task_id, signature, json.dumps(result, ensure_ascii=False)))
    db.commit()


def run_task(db, task, args):
    task_id = task['task_id']
    signature, payload, issue = prepare(task, args.tasks.resolve().parent, args.endpoint, args.formal)
    rows = db.execute('SELECT result FROM attempts WHERE task_id=? AND signature=? ORDER BY id DESC',
                      (task_id, signature)).fetchall()
    count = len(rows)
    if rows and not args.force:
        previous = json.loads(rows[0][0])
        if previous['status'] in COMPLETE:
            return previous, count
    if issue:
        result = {'status': 'missing' if issue.startswith('missing_') else 'invalid', 'code': issue}
        record(db, task_id, signature, result)
        return result, count + 1
    for index in range(args.retries + 1):
        options = {'formal': True} if args.formal else {}
        result, retry = submit(args.endpoint, payload, args.timeout, **options)
        record(db, task_id, signature, result)
        count += 1
        if not retry or index == args.retries:
            break
        time.sleep(min(2 ** index, 5))
    return result, count


def export_results(directory, results):
    def write_csv(stream):
        writer = csv.DictWriter(stream, COLUMNS, extrasaction='ignore')
        writer.writeheader()
        for task_id, task, result, count in results:
            gold = (task or {}).get('gold_answer')
            row = dict(result, task_id=task_id, gold_answer=gold, gold_hops=(task or {}).get('gold_hops'), attempts=count,
                       trace_rows=len(result.get('trace', [])))
            row['gold_hit'] = int(result['decision'] == gold) if result['status'] in COMPLETE else None
            if result['status'] in COMPLETE:
                if task.get('gold_hops') is not None:
                    row['hops_hit'] = int(result['hops'] == task['gold_hops'])
                if task.get('gold_path') is not None:
                    why = result['reasoning']
                    row['path_hit'] = int(path_matches(task['gold_path'], why['path_nodes'], why['path_rels']))
            if 'rule_ids' in result:
                row['rule_ids'] = json.dumps(result['rule_ids'], ensure_ascii=False)
            writer.writerow(row)

    def write_traces(stream):
        for _, _, result, _ in results:
            for row in result.get('trace', []):
                stream.write(json.dumps(row, ensure_ascii=False) + '\n')

    for name, encoding, writer in [('summary.csv', 'utf-8-sig', write_csv), ('traces.jsonl', 'utf-8', write_traces)]:
        with NamedTemporaryFile('w', encoding=encoding, newline='', dir=directory, delete=False) as tmp:
            path = Path(tmp.name)
            try:
                writer(tmp)
                tmp.close()
                os.replace(path, directory / name)
            finally:
                path.unlink(missing_ok=True)


def run(args):
    tasks = load_tasks(args.tasks, args.expected_count)
    args.out.mkdir(parents=True, exist_ok=True)
    # 独占锁随进程退出自动释放；逐次提交的检查点使用单独的 SQLite 文件。
    with closing(sqlite3.connect(args.out / '.writer.lock', timeout=0)) as lock:
        try:
            lock.execute('BEGIN EXCLUSIVE')
        except sqlite3.OperationalError as exc:
            raise ValueError('该输出目录正在跑批，请等当前任务结束。') from exc
        with closing(sqlite3.connect(args.out / 'run.sqlite3')) as db:
            db.execute('CREATE TABLE IF NOT EXISTS attempts (id INTEGER PRIMARY KEY, task_id TEXT, signature TEXT, result TEXT)')
            results = []
            for task_id, task in tasks:
                if task is None:
                    results.append((task_id, None, {'status': 'missing', 'code': 'missing_task'}, 0))
                else:
                    result, count = run_task(db, task, args)
                    results.append((task_id, task, result, count))
            export_results(args.out, results)
    complete = sum(r['status'] in COMPLETE for _, _, r, _ in results)
    print(f'共 {len(results)} 条，取得完整结果 {complete} 条，缺失或失败 {len(results) - complete} 条。输出 {args.out}')
    return 0 if complete == len(results) else 1


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tasks', type=Path, help='tasks.json 路径')
    parser.add_argument('--url', default='http://127.0.0.1:8000', help='API 根地址')
    parser.add_argument('--out', type=Path, default=Path('data/batch/week2'), help='输出和续跑目录')
    parser.add_argument('--retries', type=int, default=2, help='临时故障的额外重试次数')
    parser.add_argument('--timeout', type=float, default=90, help='每次请求的超时秒数')
    parser.add_argument('--expected-count', type=int, help='期望总条数，缺条在汇总显式标记')
    parser.add_argument('--force', action='store_true', help='对当前数据重新调用，包括已有结果')
    parser.add_argument('--formal', action='store_true', help='要求 C 正式图谱和真实视觉缓存；上游失败留空评分')
    args = parser.parse_args(argv)
    if args.retries < 0 or args.timeout <= 0 or (args.expected_count is not None and args.expected_count < 1):
        parser.error('重试次数须为非负整数，超时和期望条数须大于零。')
    args.endpoint = args.url.rstrip('/') + '/chat'
    try:
        return run(args)
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f'跑批未能完成：{exc}', file=sys.stderr)
        return 2


if __name__ == '__main__':
    sys.exit(main())
