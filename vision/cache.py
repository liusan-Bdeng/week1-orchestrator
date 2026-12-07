# -*- coding: utf-8 -*-
"""B2-3 评测图标签缓存：批量预生成识别结果，供跑批与离线评测只读复用。

口径（对应《第二周分工与交付清单》B2-3）：
    * 评测图 t_001.jpg .. t_020.jpg 的识别结果一次性落缓存文件 vision/cache/labels.json；
    * 缓存条目的 ``image_result`` 字段与 ``damage_detector.recognize`` 返回完全一致
      （image_id / damage_types / severity / confidence / bbox / model / raw_json / error）；
    * key 用图片文件名；跑批与离线评测只读缓存，不实时调模型（规避 token 额度）；
    * 缓存条数 = 评测图片数；缺图条目 ``status="missing"`` 并在 ``missing_reason`` 显式说明，
      跑批汇总须把缺图显式标出，不得静默丢弃。

缓存文件结构（JSON，UTF-8 无 BOM，2 空格缩进，ensure_ascii=False）::

    {
      "meta": {"version": "v1.0", "owner": "郭永亮(B)", "count": 20, "missing_count": 0, ...},
      "items": {
        "t_001.jpg": {
          "status": "ok",            # ok | missing
          "source": "ark-real",     # 只接受真实推理来源
          "cached_at": "2026-12-05T20:00:00+08:00",
          "image_result": { ...recognize 返回的 7 字段 + error... }
        },
        "t_020.jpg": {
          "status": "missing", "source": "n/a",
          "missing_reason": "eval/images/t_020.jpg 未交付", "image_result": null
        }
      }
    }
"""

from __future__ import annotations

import json
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import damage_detector as dd

# recognize 返回的固定字段（7 个业务字段 + error；成功 error=None）
RESULT_FIELDS: Tuple[str, ...] = (
    "image_id", "damage_types", "severity", "confidence", "bbox", "model", "raw_json", "error",
)
# 降级结果允许的错误码（感知侧只产生 E01 / E04；E02/E03 由其他模块产生，缓存中不应出现）
_ALLOWED_ERRORS = {None, dd.ERR_IMAGE_UNREADABLE, dd.ERR_MODEL_FAILED}

HERE = Path(__file__).resolve().parent
DEFAULT_CACHE_PATH = HERE / "cache" / "labels.json"
CACHE_DIR = HERE / "cache"

_CST = timezone(timedelta(hours=8))


def _now() -> str:
    return datetime.now(_CST).replace(microsecond=0).isoformat()


def validate_result(result: Any) -> List[str]:
    """校验一条 image_result 是否符合固定 schema；返回问题列表（空列表表示通过）。

    校验项：字段齐全；damage_types 只取 5 值枚举或兜底“需人工”（不出现第 6 类）；
    error ∈ {None, E01, E04}；severity 为 1-3 整数；confidence 为 0-1 浮点；bbox 为 list。
    """
    problems: List[str] = []
    if not isinstance(result, dict):
        return [f"image_result 不是 dict：{type(result).__name__}"]

    missing = [f for f in RESULT_FIELDS if f not in result]
    if missing:
        problems.append(f"缺少字段：{missing}")

    types = result.get("damage_types")
    if not isinstance(types, list):
        problems.append("damage_types 必须是 list[str]")
    else:
        bad = [t for t in types if t not in dd.DAMAGE_ENUMS and t != dd.NEED_MANUAL]
        if bad:
            problems.append(f"damage_types 出现非枚举值：{bad}（只允许 5 值枚举或“需人工”）")

    error = result.get("error", "MISSING")
    if error not in _ALLOWED_ERRORS:
        problems.append(f"error 非法：{error}（感知侧只允许 None/E01/E04，不得自造错误码）")

    severity = result.get("severity")
    if not isinstance(severity, int) or not (1 <= severity <= 3):
        problems.append(f"severity 必须为 1-3 整数，实际：{severity}")

    conf = result.get("confidence")
    if not isinstance(conf, (int, float)) or not (0.0 <= float(conf) <= 1.0):
        problems.append(f"confidence 必须为 0-1 数值，实际：{conf}")

    bbox = result.get("bbox")
    if not isinstance(bbox, list):
        problems.append("bbox 必须是 list")

    model = result.get("model")
    if not isinstance(model, str) or not model:
        problems.append("model 字段不能为空（格式见 docs/model_field_spec.md）")
    return problems


class LabelCache:
    """标签缓存读写与校验。"""

    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else DEFAULT_CACHE_PATH
        self.data: Dict[str, Any] = {
            "meta": {
                "version": "v1.0",
                "updated": None,
                "owner": "郭永亮(B)",
                "module": "vision",
                "purpose": "B2-3 评测图批量预生成标签缓存；跑批与离线评测只读缓存，不实时调模型",
                "key_rule": "key=图片文件名（如 t_001.jpg）；image_result 字段与 recognize 返回完全一致",
                "result_fields": list(RESULT_FIELDS),
                "enum_source": "裂痕 / 污渍 / 缺件 / 包装破损 / 无明显破损（与 A-2 standards.csv、D-3 gold_conditions 逐字一致）",
                "model_field_format": "vendor-model-version（定义见 docs/model_field_spec.md，供接口契约 v1.1 并入）",
                "note": "离线演练缓存：评测图 eval/images/t_001..t_020 与 eval/tasks.json 由 D2-1 交付后，"
                        "运行 python vision/build_cache.py --provider auto 重新生成；missing 条目表示评测图缺失，"
                        "跑批汇总须显式标缺。",
                "count": 0,
                "missing_count": 0,
            },
            "items": {},
        }

    # -- 持久化 -------------------------------------------------------------
    @classmethod
    def load(cls, path: Optional[Path] = None) -> "LabelCache":
        cache = cls(path)
        if cache.path.exists():
            loaded = json.loads(cache.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                cache.data["meta"].update(loaded.get("meta", {}))
                cache.data["items"] = loaded.get("items", {}) or {}
        return cache

    def save(self) -> Path:
        items = self.data["items"]
        self.data["meta"]["count"] = len(items)
        self.data["meta"]["missing_count"] = sum(
            1 for v in items.values() if v.get("status") == "missing"
        )
        self.data["meta"]["updated"] = _now()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return self.path

    # -- 条目读写 -----------------------------------------------------------
    def put(self, filename: str, result: Dict[str, Any], source: str = "ark-real",
            note: Optional[str] = None) -> None:
        """写入一条识别结果；写入前校验 schema，校验失败抛 AssertionError（避免脏缓存进入评测）。"""
        if source != 'ark-real' or 'mock' in str(result.get('model','')).lower():
            raise ValueError('禁止写入非真实视觉缓存')
        problems = validate_result(result)
        if problems:
            raise AssertionError(f"缓存条目 {filename} 未通过 schema 校验：{problems}")
        entry: Dict[str, Any] = {
            "status": "ok",
            "source": source,
            "cached_at": _now(),
            "image_result": result,
        }
        if note:
            entry["note"] = note
        self.data["items"][filename] = entry

    def mark_missing(self, filename: str, reason: str) -> None:
        """显式标记评测图缺失：image_result=null，跑批不得实时补调模型。"""
        self.data["items"][filename] = {
            "status": "missing",
            "source": "n/a",
            "cached_at": _now(),
            "missing_reason": reason,
            "image_result": None,
        }

    def get_entry(self, filename: str) -> Optional[Dict[str, Any]]:
        """返回整个缓存条目（含 status/source/image_result）；未命中返回 None。"""
        return self.data["items"].get(filename)

    def get_result(self, filename: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        """返回 (image_result, status)；missing/未命中时 image_result=None。

        status ∈ {"ok", "missing", "absent"}：absent=缓存里根本没有该 key。
        """
        entry = self.get_entry(filename)
        if entry is None:
            return None, "absent"
        return entry.get("image_result"), entry.get("status", "absent")

    def missing_filenames(self) -> List[str]:
        return [k for k, v in self.data["items"].items() if v.get("status") == "missing"]

    def filenames(self) -> List[str]:
        return sorted(self.data["items"].keys())

    def __len__(self) -> int:
        return len(self.data["items"])
