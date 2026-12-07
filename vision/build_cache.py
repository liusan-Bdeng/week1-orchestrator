# -*- coding: utf-8 -*-
"""Generate real image cache; absent formal images stay missing."""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))

import damage_detector as dd  # noqa: E402
from cache import LabelCache, validate_result, DEFAULT_CACHE_PATH  # noqa: E402

DEFAULT_IMAGES_DIR = ROOT / "eval" / "images"
DEFAULT_COUNT = 20
IMAGE_SUFFIXES = (".jpg", ".jpeg", ".png")


def _find_image(images_dir: Path, stem: str) -> Optional[Path]:
    """在目录下找 <stem>.<jpg/jpeg/png> 的图片；找不到返回 None。"""
    for suffix in IMAGE_SUFFIXES:
        candidate = images_dir / f"{stem}{suffix}"
        if candidate.is_file():
            return candidate
    return None


def _resolve_dir(raw: str) -> Path:
    p = Path(raw)
    if not p.is_absolute():
        p = ROOT / p
    return p


def build(images_dir: Path, cache_path: Path, provider: Optional[str],
          demo_from: Optional[Path], count: int) -> Dict[str, Any]:
    """构建缓存并落盘，返回统计 dict；缺图标 missing，不抛 traceback。"""
    cache = LabelCache(cache_path)
    cache.data["items"] = {}  # 整体重建，避免旧条目残留

    if demo_from is not None:
        raise ValueError('禁止将样例图片映射为正式评测图')

    missing: List[str] = []
    sources: Counter[str] = Counter()
    recognized = 0

    for i in range(1, count + 1):
        stem = f"t_{i:03d}"
        default_name = f"{stem}.jpg"
        image = _find_image(images_dir, stem)

        if image is not None:
            result = dd.recognize(str(image), provider=provider, image_id=stem)
            result["image_id"] = stem
            problems = validate_result(result)
            if problems:
                raise AssertionError(f"{image.name} 识别结果未通过校验：{problems}")
            source = "ark-real"
            cache.put(image.name, result, source=source)
            from hashlib import sha256
            cache.data["items"][image.name]["image_sha256"] = sha256(image.read_bytes()).hexdigest()
            sources[source] += 1
            recognized += 1
            continue

        cache.mark_missing(default_name, f"评测图未交付：{images_dir / default_name} 不存在")
        missing.append(default_name)

    out_path = cache.save()
    stats: Dict[str, Any] = {
        "count": len(cache),
        "ok": recognized,
        "missing": len(missing),
        "missing_files": missing,
        "sources": dict(sources),
        "cache_file": str(out_path),
    }
    return stats


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python vision/build_cache.py",
        description="B2-3 批量预生成评测图标签缓存（只读复用，不实时调模型）。",
    )
    p.add_argument("--images-dir", default=str(DEFAULT_IMAGES_DIR),
                   help="评测图目录（默认 eval/images），图片编号 t_001..t_020")
    p.add_argument("--cache", default=str(DEFAULT_CACHE_PATH), help="缓存 JSON 输出路径")
    p.add_argument("--provider", choices=["ark", "auto"], default=None,
                   help="识别后端：ark/auto 真实模型")
    p.add_argument("--demo-from", default=None,
                   help="已停用：禁止将样例映射成正式评测图")
    p.add_argument("--count", type=int, default=DEFAULT_COUNT, help="评测图条数，默认 20")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = _build_parser().parse_args(argv)
    images_dir = _resolve_dir(args.images_dir)
    demo_from = _resolve_dir(args.demo_from) if args.demo_from else None

    if demo_from is not None and not demo_from.is_dir():
        print(f"【错误】演示图目录不存在：{demo_from}")
        return 2
    if not images_dir.is_dir():
        # 评测图目录尚未交付属正常情况：仅在未给 demo-from 时提示，但不阻断（条目标 missing）
        print(f"【提示】评测图目录不存在：{images_dir}；缺失条目将在缓存中显式标记 missing。")

    try:
        stats = build(images_dir, Path(args.cache), args.provider, demo_from, args.count)
    except AssertionError as exc:
        print(f"【错误】缓存构建中止：{exc}")
        return 1
    except Exception as exc:  # 不抛 traceback 给验收现场
        print(f"【错误】缓存构建失败：{type(exc).__name__}: {exc}")
        return 1

    print("=" * 72)
    print(f"B2-3 标签缓存构建完成：共 {stats['count']} 条，ok={stats['ok']}，missing={stats['missing']}")
    print(f"来源分布：{json.dumps(stats['sources'], ensure_ascii=False)}")
    if stats["missing_files"]:
        print(f"缺失评测图：{', '.join(stats['missing_files'])}")
    print(f"缓存文件：{stats['cache_file']}")
    print("说明：跑批与离线评测只读本缓存，不实时调模型；评测图到位后重跑本脚本覆盖。")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    sys.exit(main())
