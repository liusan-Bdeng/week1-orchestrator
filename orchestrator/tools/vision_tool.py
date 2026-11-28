"""B recognizer adapter and reproducible offline labels (not real recognition)."""
from pathlib import Path
import json
from importlib import import_module
from ..errors import ToolFailure


def mock_recognize(image_path):
    name = Path(image_path).stem
    labels = {'crack': ['裂痕'], 'stain': ['污渍'], 'missing': ['缺件']}
    if name not in labels:
        raise ToolFailure('Mock 仅支持指定 fixture 文件名，不能识别任意图片')
    return {'image_id': name, 'damage_types': labels[name], 'severity': 2,
            'confidence': 0.95, 'bbox': [], 'model': 'mock-fixture-v1',
            'raw_json': json.dumps({'fixture': name}, ensure_ascii=False)}


def load_recognizer(spec='vision.damage_detector:recognize'):
    module, name = spec.split(':', 1)
    fn = getattr(import_module(module), name)
    if not callable(fn):
        raise TypeError('recognizer 必须可调用')
    return fn
