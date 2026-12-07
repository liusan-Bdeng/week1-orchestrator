"""第二周 /chat 接口及编排层适配。业务裁决由 C 返回。"""
import base64
import binascii
import hashlib
import importlib
import inspect
import io
import json
import logging
import os
import re
import uuid
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path, PureWindowsPath
from tempfile import NamedTemporaryFile
from time import perf_counter_ns
from typing import Literal

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from PIL import Image
from pydantic import BaseModel, Field, ValidationError
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.datastructures import UploadFile

from common.error_codes import E01
from orchestrator.state import RuleEvidence
from api.c_runtime import InputMismatch, NATIVE_TARGET, RuntimeUnavailable
from api.telemetry import NODE_NAMES, NodeTrace, TraceRow, current_trace, graph_callbacks


router = APIRouter()
ROOT = Path(__file__).resolve().parents[1]
MAX_IMAGE = 10 * 1024 * 1024
MAX_BASE64 = 4 * ((MAX_IMAGE + 2) // 3)
IMAGE_TYPES = {'JPEG': ('image/jpeg', '.jpg'), 'PNG': ('image/png', '.png'), 'WEBP': ('image/webp', '.webp')}
Decision = Literal['可退换', '不可退换', '需人工']
DomainError = Literal['E01', 'E02', 'E03', 'E04']


class ChatInput(BaseModel, extra='forbid'):
    query: str = Field(description='用户原始诉求，原样传给编排层')
    image_base64: str = Field(description='JPEG、PNG 或 WebP 的标准 base64，可带 data:image/...;base64, 前缀，解码后至多 10 MiB')
    task_id: str | None = Field(None, description='评测集的任务 ID，省略时自动生成')
    image_name: str | None = Field(None, description='可选的原图文件名，供离线标签缓存按文件名匹配')
    order_id: str | None = Field(None, description='已知的订单号')
    product_id: str | None = Field(None, description='已知的商品 ID')


class Reasoning(BaseModel):
    reason: str | None = None
    path_nodes: list[str]
    path_rels: list[str]
    rule_evidence: RuleEvidence | None = None


class ChatResult(BaseModel):
    task_id: str
    decision: Decision
    rule_ids: list[str]
    hops: int = Field(ge=0, strict=True)
    reasoning: Reasoning
    model: str | None = Field(None, description='感知节点实际返回的模型名与版本')
    reason: str | None = None
    rule_evidence: RuleEvidence | None = None
    run_id: str | None = Field(None, description='C 为本次调用生成的运行 ID')
    duration_ms: int | None = Field(None, ge=0, strict=True, description='C 五节点总耗时，整数毫秒')
    error: DomainError | None = None
    trace: list[TraceRow]


class Failure(BaseModel):
    task_id: str
    code: str
    message: str
    error: DomainError | None = None
    decision: Literal['需人工'] | None = None
    trace: list[TraceRow]


class ChatError(Exception):
    def __init__(self, status, code, message, domain=None):
        self.status, self.code, self.message, self.domain = status, code, message, domain


def image_error(message, status=400):
    return ChatError(status, 'invalid_image', message, E01)


def decode_image(encoded):
    mime = None
    if encoded.startswith('data:'):
        header, separator, encoded = encoded.partition(',')
        if not separator or not header.endswith(';base64'):
            raise image_error('图片 data URI 格式无效。')
        mime = header[5:-7].lower()
    if len(encoded) > MAX_BASE64:
        raise image_error('图片超过 10 MiB。', 413)
    try:
        return base64.b64decode(encoded, validate=True), mime
    except (ValueError, binascii.Error):
        raise image_error('图片 base64 无法解码。') from None


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        temp_path = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.close()
            temp_path.replace(path)
        finally:
            temp_path.unlink(missing_ok=True)


def save_image(data, mime, image_name):
    if len(data) > MAX_IMAGE:
        raise image_error('图片超过 10 MiB。', 413)
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as im:
                if im.format not in IMAGE_TYPES:
                    raise image_error('仅支持 JPEG、PNG、WebP。', 415)
                actual_mime, extension = IMAGE_TYPES[im.format]
                im.verify()
            with Image.open(io.BytesIO(data)) as im:
                im.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise image_error('图片为空、损坏或像素尺寸过大。') from None
    if mime and mime != actual_mime:
        raise image_error('声明的图片类型与文件内容不一致。', 415)
    # 评测缓存按文件名查找；用内容摘要隔离不同图片，避免同名覆盖。
    source = PureWindowsPath(image_name or ('image' + extension))
    stem = re.sub(r'[^\w.-]', '_', source.stem)[:96].strip('. ')
    if not stem or PureWindowsPath(stem).is_reserved():
        stem = 'image'
    suffix = source.suffix if source.suffix.lower() in ({'.jpg', '.jpeg'} if extension == '.jpg' else {extension}) else extension
    path = Path(os.getenv('UPLOAD_DIR', ROOT / 'data/uploads')) / hashlib.sha256(data).hexdigest() / (stem + suffix)
    if not path.is_file():
        write_atomic(path, data)
    return str(path.resolve())


async def read_input(request):
    content_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()
    if content_type == 'application/json':
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_BASE64 + 256 * 1024:
                raise image_error('请求体超过图片上传限制。', 413)
            body.extend(chunk)
        try:
            fields = json.loads(body)
        except (ValueError, UnicodeError):
            raise ChatError(400, 'invalid_request', '请求正文必须是有效的 JSON。') from None
        data = mime = None
    elif content_type == 'multipart/form-data':
        async with request.form(max_files=1, max_fields=8) as form:
            image = form.get('image')
            if not isinstance(image, UploadFile):
                raise image_error('表单中缺少 image 文件。')
            data, mime = await image.read(MAX_IMAGE + 1), image.content_type
            fields = {k: v for k, v in form.items() if k not in ('image', 'order_no')}
            if 'order_no' in form:
                fields.setdefault('order_id', form['order_no'])
            fields.update(image_name=image.filename, image_base64='')
    else:
        raise ChatError(415, 'invalid_request', '使用 application/json 或 multipart/form-data。')
    if isinstance(fields, dict) and isinstance(fields.get('task_id'), str) and fields['task_id'].strip():
        request.state.chat_task_id = fields['task_id']
    try:
        inputs = ChatInput.model_validate(fields)
    except ValidationError as exc:
        locations = [str(e['loc'][0]) for e in exc.errors(include_input=False) if e['loc']]
        if 'image_base64' in locations:
            raise image_error('请提供字符串字段 image_base64。') from None
        raise ChatError(422, 'invalid_request', '请求字段无效：' + '、'.join(locations)) from None
    if not inputs.query.strip() or (inputs.task_id is not None and not inputs.task_id.strip()):
        raise ChatError(422, 'invalid_request', 'query 和已提供的 task_id 须为非空文本。')
    if data is None:
        data, mime = decode_image(inputs.image_base64)
    image_path = await run_in_threadpool(save_image, data, mime, inputs.image_name)
    state = {'task_id': request.state.chat_task_id, 'query': inputs.query, 'image_path': image_path}
    for key in ('order_id', 'product_id'):
        if getattr(inputs, key) is not None:
            state[key] = getattr(inputs, key)
    return state


def load_workflow(app):
    target = os.getenv('CHAT_WORKFLOW') or NATIVE_TARGET
    if target == NATIVE_TARGET:
        return app.state.team_runtime
    try:
        module, name = target.split(':')
        return getattr(importlib.import_module(module), name)
    except (ValueError, AttributeError, ImportError):
        raise ChatError(503, 'workflow_unavailable', '编排入口尚不可用，请核对 CHAT_WORKFLOW 和编排模块的依赖。') from None


async def invoke_workflow(workflow, state, trace):
    # 已编译的 LangGraph 可直接挂回调；普通函数可用 timed_node 或返回 C 自己的 trace。
    method = getattr(workflow, 'ainvoke', None) or getattr(workflow, 'invoke', None)
    config = {}
    token = None
    if trace is not None:
        if method is not None:
            config['config'] = graph_callbacks(trace)
        else:
            token = current_trace.set(trace)
    try:
        call = method or workflow
        if inspect.iscoroutinefunction(call):
            return await call(state, **config)
        result = await run_in_threadpool(call, state, **config)
        return await result if inspect.isawaitable(result) else result
    finally:
        if token is not None:
            current_trace.reset(token)


def make_result(state, task_id, trace):
    if not isinstance(state, dict) or state.get('task_id', task_id) != task_id:
        raise ValueError('invalid workflow state')
    native = 'run_id' in state and 'reasoning' in state
    rows = [] if trace is None else (state.get('trace') or trace.rows)
    vision = state.get('image_result')
    if native:
        reasoning = Reasoning.model_validate(state['reasoning'])
        if (reasoning.reason != state['reason'] or reasoning.rule_evidence != state['rule_evidence']
                or not isinstance(state['run_id'], str) or not state['run_id'] or type(state['duration_ms']) is not int):
            raise ValueError('inconsistent C v1.1 response')
        if trace is not None:
            if (tuple(row['node'] for row in rows) != NODE_NAMES
                    or any(row['run_id'] != state['run_id'] for row in rows)):
                raise ValueError('incomplete C v1.1 trace')
            # Preserve C's replay payload and hashes. Display the same instant in UTC+08.
            tz = timezone(timedelta(hours=8))
            rows = [dict(row, ts=datetime.fromisoformat(row['ts']).astimezone(tz).isoformat()) for row in rows]
    else:
        reasoning = Reasoning(reason=state.get('reason'), path_nodes=state.get('path_nodes', []),
                              path_rels=state.get('path_rels', []), rule_evidence=state.get('rule_evidence'))
    result = ChatResult(
        task_id=task_id, decision=state['decision'], rule_ids=state.get('rule_ids', []), hops=state.get('hops', 0),
        reasoning=reasoning, reason=reasoning.reason, rule_evidence=reasoning.rule_evidence,
        run_id=state.get('run_id'), duration_ms=state.get('duration_ms'),
        model=state.get('model') if native else (vision.get('model') if isinstance(vision, dict) else None),
        error=state.get('error'), trace=rows,
    )
    if result.error and result.decision != '需人工':
        raise ValueError('invalid error decision')
    if not result.error and not (result.reasoning.reason or '').strip():
        raise ValueError('missing decision reason')
    if result.decision != '需人工' and not result.rule_ids:
        raise ValueError('missing rules')
    if any(row.task_id != task_id or row.seq != i for i, row in enumerate(result.trace, 1)):
        raise ValueError('invalid trace')
    if result.hops not in (0, 3, 4) or (result.hops == 0 and result.decision != '需人工'):
        raise ValueError('invalid hop count')
    if result.hops != len(result.reasoning.path_rels) or (
        result.reasoning.path_nodes and len(result.reasoning.path_nodes) != result.hops + 1
    ) or (result.hops and not result.reasoning.path_nodes):
        raise ValueError('inconsistent graph path')
    return result


def persist_trace(request_id, result, status, elapsed):
    log = {'task_id': result.task_id, 'ts': datetime.now(timezone(timedelta(hours=8))).isoformat(),
           'http_status': status, 'duration_ms': elapsed, 'code': getattr(result, 'code', None),
           'run_id': getattr(result, 'run_id', None),
           'error': result.error, 'trace': [row.model_dump() for row in result.trace]}
    path = Path(os.getenv('CHAT_TRACE_DIR', ROOT / 'data/traces')) / (request_id + '.json')
    try:
        write_atomic(path, json.dumps(log, ensure_ascii=False).encode('utf-8'))
        if log['run_id'] and log['trace']:
            lines = ''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in log['trace'])
            write_atomic(path.with_suffix('.jsonl'), lines.encode('utf-8'))
    except OSError:
        logging.getLogger(__name__).exception('无法写入 /chat 轨迹文件')


FORM_SCHEMA = {
    'type': 'object', 'required': ['query', 'image'],
    'properties': {'query': {'type': 'string'}, 'order_no': {'type': 'string', 'description': '订单号'},
                   'image': {'type': 'string', 'format': 'binary'}, 'task_id': {'type': 'string'}},
}


@router.post('/chat', summary='提交售后诉求和图片', response_model=ChatResult,
             responses={s: {'model': Failure} for s in (400, 413, 415, 422, 500, 502, 503)},
             openapi_extra={'requestBody': {'required': True, 'content': {
                 'application/json': {'schema': ChatInput.model_json_schema()},
                 'multipart/form-data': {'schema': FORM_SCHEMA},
             }}})
async def chat(request: Request):
    started = perf_counter_ns()
    request_id = uuid.uuid4().hex
    request.state.chat_task_id = request_id
    enabled = os.getenv('CHAT_TRACE_ENABLED', '1').strip().lower() not in ('0', 'false', 'off', 'no')
    trace = None
    status = 200
    try:
        initial = await read_input(request)
        trace = NodeTrace(initial['task_id']) if enabled else None
        if request.headers.get('X-Eval-Mode') == 'real-cache' and (
            (os.getenv('CHAT_WORKFLOW') or NATIVE_TARGET) != NATIVE_TARGET
            or os.getenv('CHAT_TOOL_MODE', 'real-cache') != 'real-cache' or not enabled
        ):
            raise ChatError(503, 'formal_mode_unavailable', '正式跑批需要 C 的缓存模式和开启的节点轨迹。')
        workflow = load_workflow(request.app)
        try:
            final = await invoke_workflow(workflow, initial, trace)
        except RuntimeUnavailable as exc:
            raise ChatError(503, 'workflow_unavailable', str(exc)) from None
        except InputMismatch as exc:
            raise ChatError(422, 'invalid_request', str(exc)) from None
        except Exception:
            raise ChatError(502, 'workflow_failed', '编排执行失败，请按任务 ID 查看轨迹。') from None
        try:
            result = make_result(final, request.state.chat_task_id, trace)
        except (KeyError, TypeError, ValueError):
            raise ChatError(502, 'invalid_workflow_result', '编排返回的裁决、路径或轨迹不符合接口约定。') from None
    except Exception as exc:
        if isinstance(exc, HTTPException):
            exc = ChatError(exc.status_code, 'invalid_request', '请求格式无效。')
        elif not isinstance(exc, ChatError):
            logging.getLogger(__name__).exception('/chat 请求处理失败')
            exc = ChatError(500, 'service_error', '服务处理失败，请按任务 ID 排查。')
        status = exc.status
        result = Failure(task_id=request.state.chat_task_id, code=exc.code, message=exc.message,
                         error=exc.domain, decision='需人工' if exc.domain else None,
                         trace=trace.rows if trace is not None else [])
    if enabled:
        await run_in_threadpool(persist_trace, request_id, result, status, (perf_counter_ns() - started) // 1_000_000)
    return JSONResponse(result.model_dump(mode='json'), status_code=status)
