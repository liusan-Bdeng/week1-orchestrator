# -*- coding: utf-8 -*-
"""B2-3 缓存只读跑批演示：20 条评测标签全部读缓存，不实时调模型。

对应《第二周分工与交付清单》B2-3 与验收要点 G10③：
    * 缓存条数 = 评测图片数（默认 20，t_001.jpg .. t_020.jpg）；
    * 跑批与离线评测只读缓存，不实时调模型——脚本启动后会把 ``damage_detector.recognize``
      替换为“禁止调用”桩；若流程中真的触发了模型调用，演示直接失败退出 1；
    * 缺图条目 ``status="missing"`` 在汇总中显式标出，不静默丢弃；
    * 每条输出与 ``image_result`` 七字段一致，schema 不通过即失败退出 1。

用法：
    python vision/run_cache_demo.py                  # 读 vision/cache/labels.json 跑 20 条
    python vision/run_cache_demo.py --cache <路径>
    python vision/run_cache_demo.py --help
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import damage_detector as dd  # noqa: E402
from cache import LabelCache, validate_result, DEFAULT_CACHE_PATH  # noqa: E402

_CST = timezone(timedelta(hours=8))
RUN_LOG = HERE / "cache" / "run_log.json"


def _pred_main_label(result: Dict[str, Any]) -> str:
    types = result.get("damage_types") or []
    if not types:
        return dd.NEED_MANUAL
    if dd.NEED_MANUAL in types:
        return dd.NEED_MANUAL
    return max(types, key=lambda t: dd.SEVERITY_RANK.get(t, 0))


def run(cache_path: Path) -> Dict[str, Any]:
    """只读缓存跑批；返回运行统计。任何模型实时调用视为失败。"""
    # 1. 禁止实时调模型：替换 recognize 为桩，被调用即抛错
    def _forbidden(*_args: Any, **_kwargs: Any) -> Dict[str, Any]:
        raise RuntimeError("B2-3 跑批只读缓存，禁止实时调用视觉模型（token 规避）")

    original_recognize = dd.recognize
    dd.recognize = _forbidden  # type: ignore[assignment]

    rows: List[Dict[str, Any]] = []
    problems: List[str] = []
    model_called = False
    try:
        cache = LabelCache.load(cache_path)
        if len(cache) == 0:
            raise FileNotFoundError(f"缓存为空或不存在：{cache_path}（请先运行 python vision/build_cache.py）")

        for filename in cache.filenames():
            entry = cache.get_entry(filename) or {}
            status = entry.get("status", "absent")
            if status == "missing":
                rows.append({
                    "file": filename, "status": "missing", "source": entry.get("source", "n/a"),
                    "damage_types": [], "severity": None, "confidence": None,
                    "model": None, "error": "MISSING",
                    "missing_reason": entry.get("missing_reason", ""), "from_cache": True,
                })
                continue

            result = entry.get("image_result")
            schema_problems = validate_result(result)
            if schema_problems:
                problems.append(f"{filename}: {schema_problems}")
                continue
            rows.append({
                "file": filename,
                "status": "ok",
                "source": entry.get("source", "n/a"),
                "damage_types": result.get("damage_types", []),
                "severity": int(result.get("severity", 1)),
                "confidence": round(float(result.get("confidence", 0.0)), 4),
                "model": result.get("model"),
                "error": result.get("error"),
                "from_cache": True,
            })
    except RuntimeError as exc:  # 桩被调用
        model_called = True
        problems.append(str(exc))
    finally:
        dd.recognize = original_recognize  # 还原，避免影响同进程其他环节

    if problems:
        raise AssertionError("；".join(problems))

    ok_rows = [r for r in rows if r["status"] == "ok"]
    missing_rows = [r for r in rows if r["status"] == "missing"]
    stats: Dict[str, Any] = {
        "run_at": datetime.now(_CST).replace(microsecond=0).isoformat(),
        "cache_file": str(cache_path),
        "total": len(rows),
        "ok": len(ok_rows),
        "missing": len(missing_rows),
        "model_called": model_called,
        "all_from_cache": all(r["from_cache"] for r in rows),
        "error_dist": dict(Counter(str(r["error"]) for r in ok_rows)),
        "main_label_dist": dict(Counter(_pred_main_label(r) for r in ok_rows)),
        "source_dist": dict(Counter(r["source"] for r in rows)),
        "rows": rows,
    }
    RUN_LOG.parent.mkdir(parents=True, exist_ok=True)
    RUN_LOG.write_text(json.dumps(stats, ensure_ascii=False, indent=2), encoding="utf-8")
    return stats


def _print_report(stats: Dict[str, Any]) -> None:
    print("=" * 86)
    print(f"B2-3 缓存只读跑批：共 {stats['total']} 条，ok={stats['ok']}，missing={stats['missing']}")
    print(f"是否全部来自缓存：{stats['all_from_cache']}；实时模型调用次数：{int(stats['model_called'])}")
    print(f"来源分布：{json.dumps(stats['source_dist'], ensure_ascii=False)}")
    print(f"错误码分布：{json.dumps(stats['error_dist'], ensure_ascii=False)}")
    print(f"主标签分布：{json.dumps(stats['main_label_dist'], ensure_ascii=False)}")
    print("-" * 86)
    print(f"{'file':<12} {'status':<9} {'damage_types':<22} {'sev':<4} {'conf':<6} {'error':<6} source")
    for r in stats["rows"]:
        types = "|".join(r["damage_types"]) or "-"
        sev = "-" if r["severity"] is None else r["severity"]
        conf = "-" if r["confidence"] is None else r["confidence"]
        err = r["error"] or "-"
        print(f"{r['file']:<12} {r['status']:<9} {types:<22} {str(sev):<4} {str(conf):<6} {err:<6} {r['source']}")
    if stats["missing"]:
        print("-" * 86)
        for r in stats["rows"]:
            if r["status"] == "missing":
                print(f"  [missing] {r['file']}：{r['missing_reason']}")
    print("=" * 86)
    print(f"运行日志已写出：{RUN_LOG}")


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python vision/run_cache_demo.py",
        description="B2-3 20 条评测标签只读缓存跑批演示（不实时调模型）。",
    )
    p.add_argument("--cache", default=str(DEFAULT_CACHE_PATH), help="标签缓存 JSON 路径")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    cache_path = Path(args.cache)
    try:
        stats = run(cache_path)
    except FileNotFoundError as exc:
        print(f"【错误】{exc}")
        return 2
    except AssertionError as exc:
        print(f"【演示失败】{exc}")
        return 1
    except Exception as exc:
        print(f"【错误】{type(exc).__name__}: {exc}")
        return 1
    _print_report(stats)
    return 0


if __name__ == "__main__":
    sys.exit(main())
