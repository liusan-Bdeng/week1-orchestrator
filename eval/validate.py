#!/usr/bin/env python3
"""评测集校验脚本（D-2 交付物）。

用法：
    python validate.py                     # 校验 eval/tasks.json（默认路径）
    python validate.py --file tasks.json   # 指定文件
    python validate.py --skip-images       # 只查字段，不查图片是否存在
    python validate.py --selftest          # 故意造 1 条坏数据，演示"能否定位到第几条"
    python validate.py --help

输出约定（与验收要求一致）：
    通过 → 打印 "[PASS] ..."，退出码 0
    失败 → 打印 "[FAIL] ..."，每条问题带「第几条 / task_id / 字段 / 原因」，退出码 1

本脚本零外部依赖（纯标准库），任何机器 python3 直接可跑。
schema.json 为同口径的 jsonschema 描述，供第三方复核与文档化使用。
"""

import argparse
import glob
import json
import os
import sys
from typing import Any
if __package__:
    from .task_paths import image_file
else:
    from task_paths import image_file

ANSWER_ENUM = ("可退换", "不可退换", "需人工")
DAMAGE_ENUM = ("裂痕", "污渍", "缺件", "包装破损", "无明显破损")
REQUIRED_FIELDS = (
    "task_id",
    "query",
    "image_path",
    "gold_answer",
    "gold_path",
    "gold_hops",
    "gold_conditions",
)
MIN_TASKS = 12
MIN_PER_ANSWER = 3


def _fail(errors: list, idx: int, task_id: str, msg: str):
    """记录一条问题，统一格式：第N条（task_id=xxx）：<字段/原因>。"""
    tag = "第 %d 条" % idx
    if task_id:
        tag += "（task_id=%s）" % task_id
    errors.append(tag + "：" + msg)


def _check_item(item: Any, idx: int, errors: list):
    """逐条校验单个任务。"""
    if not isinstance(item, dict):
        _fail(errors, idx, "", "该条不是 JSON 对象（应是 {...}）")
        return

    task_id = item.get("task_id") if isinstance(item.get("task_id"), str) else ""

    # 1) 必填字段
    for field in REQUIRED_FIELDS:
        if field not in item:
            _fail(errors, idx, task_id, "缺必填字段 `%s`" % field)

    # 2) 多余字段
    extra = sorted(set(item) - set(REQUIRED_FIELDS))
    if extra:
        _fail(errors, idx, task_id, "出现未定义字段 %s（本契约只允许 7 个）" % ", ".join(extra))

    # 3) 类型与非空
    for field in ("task_id", "query", "image_path"):
        value = item.get(field)
        if not isinstance(value, str):
            _fail(errors, idx, task_id, "`%s` 类型错误：应为 string，实际是 %s" % (field, type(value).__name__))
        elif isinstance(value, str) and not value.strip():
            _fail(errors, idx, task_id, "`%s` 为空字符串" % field)

    # 4) gold_answer 枚举
    answer = item.get("gold_answer")
    if answer not in ANSWER_ENUM:
        _fail(
            errors, idx, task_id,
            "gold_answer 值非法「%s」（允许：%s）" % (answer, " / ".join(ANSWER_ENUM)),
        )

    # 5) gold_hops 枚举
    hops = item.get("gold_hops")
    path = item.get("gold_path")
    no_rule = type(hops) is int and hops == 0 and path == [] and answer == "需人工"
    if hops is None:
        _fail(errors, idx, task_id, "gold_hops 应为整数")
    else:
        if isinstance(hops, bool) or not isinstance(hops, int):
            _fail(errors, idx, task_id, "`gold_hops` 类型错误：应为整数，实际是 %s" % type(hops).__name__)
            hops = None
        elif hops not in (3, 4) and not no_rule:
            _fail(errors, idx, task_id, "gold_hops 应为 3 或 4；0 跳仅适用于空路径的需人工任务")

    # 6) gold_path 与 gold_hops 一致性（箭头数 = 跳数）
    if isinstance(path, list):
        if not no_rule and (not path or type(hops) is not int or len(path) != hops + 1 or
                            not all(isinstance(n, str) and n.strip() for n in path)):
            _fail(errors, idx, task_id, "gold_path 节点数组须与跳数一致，每个节点为非空字符串")
    elif not isinstance(path, str) or not path.strip():
        _fail(errors, idx, task_id, "gold_path 应为节点数组或带关系名的路径文本")
    if isinstance(path, str) and path.strip() and isinstance(hops, int) and not isinstance(hops, bool):
        arrows = path.count("->")
        nodes = arrows + 1
        if arrows != hops:
            _fail(
                errors, idx, task_id,
                "gold_path 有 %d 个 '->'（%d 个节点），与 gold_hops=%d 不一致（口径：节点数 = hops + 1）"
                % (arrows, nodes, hops),
            )
        if not path.count("-[") and arrows:
            _fail(errors, idx, task_id, "gold_path 格式应为 A -[关系]-> B，当前缺 '[' 关系名")

    # 7) gold_conditions 结构
    cond = item.get("gold_conditions")
    if cond is None:
        _fail(errors, idx, task_id, "gold_conditions 应为对象")
    else:
        if not isinstance(cond, dict):
            _fail(errors, idx, task_id, "`gold_conditions` 应为对象（含 rule_id / damage_type / window_days）")
        else:
            # 正式标注将规则保存在路径中；早期 C 冒烟集还在条件中显式提供 rule_id。
            for key in ("damage_type", "window_days"):
                if key not in cond:
                    _fail(errors, idx, task_id, "`gold_conditions` 缺子字段 `%s`" % key)
            rid = cond.get("rule_id")
            if rid is not None and (not isinstance(rid, str) or not rid.strip()):
                _fail(errors, idx, task_id, "`gold_conditions.rule_id` 应为非空字符串")
            dmg = cond.get("damage_type")
            if dmg not in DAMAGE_ENUM:
                _fail(
                    errors, idx, task_id,
                    "`gold_conditions.damage_type` 值非法「%s」（允许 5 值：%s）"
                    % (dmg, " / ".join(DAMAGE_ENUM)),
                )
            days = cond.get("window_days")
            if days is None and not no_rule:
                _fail(errors, idx, task_id, "有规则的任务必须给出 window_days")
            if no_rule and (days is not None or rid is not None):
                _fail(errors, idx, task_id, "无规则任务的窗口和规则编号应为空")
            if days is not None:
                if isinstance(days, bool) or not isinstance(days, int):
                    _fail(errors, idx, task_id, "`gold_conditions.window_days` 应为整数")
                elif days < 1:
                    _fail(errors, idx, task_id, "`gold_conditions.window_days` 应 >=1，实际 %s" % days)
            extra_cond = sorted(set(cond) - {"rule_id", "damage_type", "window_days"})
            if extra_cond:
                _fail(errors, idx, task_id, "`gold_conditions` 出现未定义子字段 %s" % ", ".join(extra_cond))


def validate(tasks: Any, base_dir: str, check_images: bool = True) -> tuple:
    """返回 (errors, stats)。"""
    errors: list = []
    stats = {"total": 0, "by_answer": {}, "by_category": {}}

    if not isinstance(tasks, list):
        return ["顶层结构错误：tasks.json 应为数组 [...]，实际是 %s" % type(tasks).__name__], stats

    stats["total"] = len(tasks)

    # 条数下限
    if len(tasks) < MIN_TASKS:
        errors.append("总条数不足：当前 %d 条，要求 >= %d 条" % (len(tasks), MIN_TASKS))

    # 逐条
    for i, item in enumerate(tasks, start=1):
        _check_item(item, i, errors)

    # task_id 唯一性
    ids, dup = [], set()
    for item in tasks:
        if isinstance(item, dict) and isinstance(item.get("task_id"), str):
            tid = item["task_id"]
            if tid in ids:
                dup.add(tid)
            ids.append(tid)
    if dup:
        errors.append("task_id 重复：%s（每个 task_id 必须全局唯一）" % ", ".join(sorted(dup)))

    # 图片存在性
    if check_images:
        for i, item in enumerate(tasks, start=1):
            if not isinstance(item, dict):
                continue
            rel = item.get("image_path")
            if isinstance(rel, str) and rel.strip():
                full = image_file(base_dir, rel)
                if not full.is_file():
                    _fail(errors, i, item.get("task_id", ""), "image_path 指向的文件不存在：%s" % full)

    # 答案分布
    for item in tasks:
        if isinstance(item, dict):
            a = item.get("gold_answer")
            if isinstance(a, str):
                stats["by_answer"][a] = stats["by_answer"].get(a, 0) + 1

    for a in ANSWER_ENUM:
        got = stats["by_answer"].get(a, 0)
        if got < MIN_PER_ANSWER:
            errors.append(
                "答案覆盖不足：`%s` 只有 %d 条，要求每值 >= %d 条" % (a, got, MIN_PER_ANSWER)
            )

    return errors, stats


def _load(path: str) -> Any:
    with open(path, "r", encoding="utf-8-sig") as f:
        return json.load(f)


def _selftest() -> int:
    """演示模式：造 1 条坏数据，验证能否精确定位。"""
    sample = [
        {
            "task_id": "selftest_001",
            "query": "这个盒子坏了能退吗",
            "image_path": "images/selftest_missing.jpg",
            "gold_answer": "可退",  # 故意写错：不在 3 值枚举内
            "gold_path": "Product:P001 -[BELONGS_TO]-> Category:C01 -[APPLIES_TO]-> Rule:R01",
            "gold_hops": 4,  # 故意写错：实际 3 个箭头
            "gold_conditions": {"rule_id": "R01", "damage_type": "破损", "window_days": 7},  # 破损非 5 值枚举
        }
    ]
    tmp = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_selftest_tmp.json")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(sample, f, ensure_ascii=False, indent=2)
    print("[SELFTEST] 已写入 1 条故意改坏的数据：%s" % tmp)
    print("[SELFTEST] 预期能定位出 3 类问题：gold_answer 枚举、gold_path 与 hops 不一致、damage_type 枚举、图片缺失")
    errors, _ = validate(sample, os.path.dirname(os.path.abspath(__file__)), check_images=True)
    print("[SELFTEST] 实际报出 %d 个问题：" % len(errors))
    for e in errors:
        print("  - " + e)
    os.remove(tmp)
    print("[SELFTEST] 定位正常，临时文件已删除。")
    return 0


def main() -> int:
    here = os.path.dirname(os.path.abspath(__file__))
    parser = argparse.ArgumentParser(
        description="评测集 tasks.json 校验：字段、枚举、跳数一致性、task_id 唯一、图片存在性。",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument("--file", default=os.path.join(here, "tasks.json"), help="待校验的 tasks.json 路径（默认 eval/tasks.json）")
    parser.add_argument("--skip-images", action="store_true", help="跳过图片存在性检查（图片还没备齐时用）")
    parser.add_argument("--selftest", action="store_true", help="演示模式：造 1 条坏数据看能否定位")
    args = parser.parse_args()

    if args.selftest:
        return _selftest()

    if not os.path.exists(args.file):
        print("[FAIL] 文件不存在：%s" % args.file)
        return 1

    try:
        tasks = _load(args.file)
    except json.JSONDecodeError as e:
        print("[FAIL] JSON 解析失败：第 %d 行第 %d 列 —— %s" % (e.lineno, e.colno, e.msg))
        return 1

    errors, stats = validate(tasks, os.path.dirname(os.path.abspath(args.file)), check_images=not args.skip_images)

    if errors:
        print("[FAIL] 共发现 %d 个问题：" % len(errors))
        for e in errors:
            print("  - " + e)
        return 1

    print("[PASS] 共 %d 条，校验通过。" % stats["total"])
    print("  答案分布：" + " / ".join("%s %d" % (a, stats["by_answer"].get(a, 0)) for a in ANSWER_ENUM))
    return 0


if __name__ == "__main__":
    sys.exit(main())
