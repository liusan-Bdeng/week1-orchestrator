"""C/B boundary: explicit diagnostics or forced real Ark; never auto fallback."""
from pathlib import Path
import json
import os
from importlib import import_module
from inspect import signature, Parameter
from ..errors import ToolFailure
from common.error_codes import E01, E04
from ..state import DAMAGE_PRIORITY


def load_recognizer(spec='vision.damage_detector:recognize', *, live=True):
    """Always call B's real recognizer; no fallback to synthetic labels.
    C retains seven business fields; error is promoted by image_understand.
    Unknown labels from W1 B are failures, never a sixth damage class.
    """
    if not live:
        raise ValueError('模拟视觉已停用；请使用真实 Ark 或真实缓存')
    module, name = spec.split(':', 1)
    fn = getattr(import_module(module), name)
    if not callable(fn):
        raise TypeError('recognizer 必须可调用')
    params = signature(fn).parameters
    accepts_provider = 'provider' in params or any(p.kind == Parameter.VAR_KEYWORD for p in params.values())
    def recognize(path):
        result = fn(path, provider='ark') if accepts_provider else fn(path)
        if not isinstance(result, dict):
            raise ToolFailure('视觉返回非对象', E04)
        result = dict(result)
        code = result.get('error')
        if code in (E01, E04):
            return result
        if code is not None or not isinstance(result.get('damage_types'), list) or not result['damage_types'] or any(x not in DAMAGE_PRIORITY for x in result['damage_types']):
            raise ToolFailure('无法可靠识别/非法视觉标签', E04)
        model = result.get('model')
        if live and os.getenv("VISION_MODEL_CANONICAL") and model == os.getenv("ARK_VISION_MODEL") and isinstance(model,str) and "mock" not in model.lower():
            # B/E explicitly configure the canonical name for the configured model ID.
            result["model"] = model = os.environ["VISION_MODEL_CANONICAL"]
        if live and (not isinstance(model, str) or not model.strip() or 'mock' in model.lower()):
            raise ToolFailure('真实模式拒绝模拟视觉返回', E04)
        return result
    return recognize



def vision_unavailable(path):
    """Explicit service outage: never create a successful result, label, or model identity."""
    raise ToolFailure('视觉服务尚未验收或已停用', E04)


def configured_recognizer(spec='vision.damage_detector:recognize'):
    """Fail closed until an operator explicitly enables the real Ark integration."""
    provider = os.getenv('VISION_PROVIDER', 'disabled').strip().lower()
    if provider == 'disabled':
        return vision_unavailable
    if provider == 'ark':
        return load_recognizer(spec)
    raise ValueError('VISION_PROVIDER 只允许 disabled 或 ark')


class CachedRecognizer:
    """Read B W2 envelope, fail closed for missing, demo or mismatched images.
    No model calls. Accept only explicit ark-real provenance, exact filename and image hash.
    """
    def __init__(self,path):
        data=json.loads(Path(path).read_text(encoding='utf-8-sig'))
        if not isinstance(data,dict) or not isinstance(data.get('items'),dict):
            raise ValueError('需要 B v1.0 缓存对象 meta/items；旧平铺缓存不可作为正式证据')
        self.labels=data['items']
    def __call__(self,image_path):
        from copy import deepcopy
        from hashlib import sha256
        from ..nodes.image_understand import valid_vision_result
        name=Path(image_path).name
        entry=self.labels.get(name)
        if not isinstance(entry,dict) or entry.get('status')=='missing':
            raise ToolFailure('B 缓存缺图/缺标签',E01)
        if entry.get('status')!='ok' or entry.get('source')!='ark-real':
            raise ToolFailure('正式评测拒绝非真实缓存',E04)
        result=entry.get('image_result')
        if not isinstance(result,dict) or not isinstance(result.get('model'),str) or 'mock' in result['model'].lower():
            raise ToolFailure('正式评测拒绝模拟或非法视觉返回',E04)
        try:
            image_hash=sha256(Path(image_path).read_bytes()).hexdigest()
        except OSError as exc:
            raise ToolFailure('图片不可读',E01) from exc
        if entry.get('image_sha256')!=image_hash:
            raise ToolFailure('缓存与输入图片 SHA256 不一致或未绑定',E04)
        if result.get('error') in (E01,E04):
            return deepcopy(result)
        if not valid_vision_result(result):
            raise ToolFailure('缓存结构不符合 v1.1',E04)
        return deepcopy(result)
