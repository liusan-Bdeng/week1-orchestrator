# -*- coding: utf-8 -*-
"""多模态电商售后 GraphRAG 智能体 —— B 多模态感知：视觉识别接口封装。

模块职责（对应《第1周交付与验收清单》B-1）：
    封装视觉模型调用，输入破损图片路径，输出固定 7 字段的结构化识别结果。

固定输出字段（成功 / 失败均保持同一 schema，失败时额外带 error 错误码）：
    image_id      str            图片标识，默认取文件名（不含扩展名）
    damage_types  list[str]      破损标签，正常取自 5 值枚举；异常/无法映射时为 ["需人工"]
    severity      int            严重度 1-3（缺件/包装破损=3，裂痕=2，污渍/无明显破损=1）
    confidence    float          置信度 0-1
    bbox          list[list]     破损区域像素坐标 [[x1,y1,x2,y2], ...]，无框为 []
    model         str            实际使用的模型名与版本
    raw_json      str            模型原始响应字符串（失败时为错误/响应片段）
    error         str|None       错误码：None 表示成功；E01 图片不可读 / E04 模型服务异常

错误码口径来自第 1 周清单 D-1（接口契约 v1.0 冻结后逐字对齐 docs/interface_v1.md）：
    E01 图片不可读（文件不存在、无法解码、格式不支持）
    E02 无匹配规则（感知侧不产生，保留常量供编排层使用）
    E03 订单缺失（感知侧不产生，保留常量供编排层使用）
    E04 模型超时 / 模型服务异常（含超时、连接失败、429 限流/额度不足、非法 JSON 解析失败）

设计要点：
    * 超时 30s，失败重试 1 次（共 2 次尝试）；
    * 任何异常都不外抛 traceback，统一收敛为 error 字段；
    * 无 ARK_API_KEY 时返回 E04，不生成模拟标签；
    * 配好 .env 后使用火山方舟（Ark）OpenAI 兼容视觉接口，无需改代码。

用法：
    python vision/damage_detector.py --image vision/samples/sample_crack.jpg
    python vision/damage_detector.py --image v_001.jpg --provider ark
    python vision/damage_detector.py --help
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import logging
import os
import re
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

# ---------------------------------------------------------------------------
# 0. 常量：枚举、严重度、错误码、模型与提示词
# ---------------------------------------------------------------------------

# B-2 冻结的 5 个标准破损枚举（与 A-2 graph/seed/standards.csv 的 damage_type 逐字一致）
DAMAGE_ENUMS: Tuple[str, ...] = ("裂痕", "污渍", "缺件", "包装破损", "无明显破损")

# 兜底状态：不是第 6 个破损类型，而是“无法可靠识别 → 转人工”的流程状态（见 B-2 文档 3.1/3.3）
NEED_MANUAL = "需人工"

# 严重度精细排序（B-2 冲突规则：缺件 > 包装破损 > 裂痕 > 污渍 > 无明显破损）
# rank 仅用于多标签取最严重；对外 severity 收敛到 1-3 整数。
SEVERITY_RANK: Dict[str, int] = {
    "缺件": 5,
    "包装破损": 4,
    "裂痕": 3,
    "污渍": 2,
    "无明显破损": 1,
}
# rank -> 对外 severity(1-3)
RANK_TO_SEVERITY: Dict[int, int] = {5: 3, 4: 3, 3: 2, 2: 1, 1: 1}

# D-1 错误码（感知侧实际只会产生 E01 / E04；E02/E03 保留以与契约表一致）
ERR_IMAGE_UNREADABLE = "E01"
ERR_NO_RULE = "E02"
ERR_ORDER_MISSING = "E03"
ERR_MODEL_FAILED = "E04"

# 模型调用默认参数
DEFAULT_TIMEOUT = 30          # 秒（B-1 要求超时 30s）
DEFAULT_MAX_RETRIES = 1       # 失败重试 1 次
DEFAULT_MAX_IMAGE_SIDE = 2048  # 预处理后最长边，控制 base64 请求体大小
ARK_DEFAULT_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
ARK_DEFAULT_MODEL = "doubao-1.5-vision-pro-32k"  # 占位默认值，以训练营发放的模型 ID 为准

# ---------------------------------------------------------------------------
# B2-5 model 字段规范：统一格式 `{vendor}-{model}-{version}`，全小写、连字符分隔，三段。
# 定义与示例见 docs/model_field_spec.md（供何普欣并入接口契约 v1.1）。
# ---------------------------------------------------------------------------


def format_model_id(vendor: str, model: str, version: str) -> str:
    """按 B2-5 规范拼出 model id：vendor-model-version，全小写、连字符分隔三段。

    vendor/model 段非法字符转连字符；version 段保留语义版本号中的小数点。
    例：format_model_id("doubao", "vision-pro", "1.5") -> "doubao-vision-pro-1.5"
    """
    def _clean_vm(part: str) -> str:
        part = re.sub(r"[^a-z0-9]+", "-", str(part).strip().lower()).strip("-")
        return re.sub(r"-{2,}", "-", part)

    ver = re.sub(r"[^0-9a-z.\-]+", "-", str(version).strip().lower()).strip("-.")
    ver = re.sub(r"-{2,}", "-", ver)
    return "-".join(p for p in (_clean_vm(vendor), _clean_vm(model), ver) if p)


def _ark_model_id(raw_model: str) -> str:
    """真实后端 model id：优先环境变量 ARK_MODEL_ID（规范三段）；否则由原始模型 ID 清洗得到。

    清洗保留语义版本号小数点；规范三段格式与示例见 docs/model_field_spec.md。
    """
    explicit = os.getenv("ARK_MODEL_ID", "").strip()
    if explicit:
        return explicit
    cleaned = re.sub(r"[^0-9a-z.\-]+", "-", raw_model.strip().lower()).strip("-.")
    return re.sub(r"-{2,}", "-", cleaned)

# 模型原始标签 -> 标准枚举（B-2 映射表的代码镜像，需与 docs/damage_label_map.md 保持一致）
# 键统一小写、去空格；命中即映射。未命中的标签走“需人工”兜底，绝不自造第 6 类。
LABEL_MAP: Dict[str, str] = {
    # 裂痕
    "裂痕": "裂痕", "裂纹": "裂痕", "裂缝": "裂痕", "开裂": "裂痕", "碎裂": "裂痕",
    "破碎": "裂痕", "屏幕碎裂": "裂痕", "玻璃碎裂": "裂痕", "crack": "裂痕",
    "cracked": "裂痕", "cracks": "裂痕", "broken screen": "裂痕", "screen broken": "裂痕",
    "broken glass": "裂痕", "fracture": "裂痕", "fractured": "裂痕",
    # 污渍
    "污渍": "污渍", "污迹": "污渍", "污点": "污渍", "油渍": "污渍", "咖啡渍": "污渍",
    "泥渍": "污渍", "茶渍": "污渍", "水渍": "污渍", "污垢": "污渍", "发黄": "污渍",
    "脏污": "污渍", "脏": "污渍", "stain": "污渍", "stained": "污渍", "dirt": "污渍",
    "dirty": "污渍", "smudge": "污渍", "smudged": "污渍", "spot": "污渍", "spots": "污渍",
    # 缺件
    "缺件": "缺件", "缺少配件": "缺件", "少配件": "缺件", "配件缺失": "缺件",
    "配件不全": "缺件", "缺少零件": "缺件", "缺失": "缺件", "少一只": "缺件",
    "missing part": "缺件", "missing parts": "缺件", "missing accessory": "缺件",
    "missing accessories": "缺件", "incomplete": "缺件", "missing item": "缺件",
    "missing component": "缺件", "short shipment": "缺件",
    # 包装破损
    "包装破损": "包装破损", "纸箱破损": "包装破损", "包装损坏": "包装破损",
    "快递盒损坏": "包装破损", "纸箱压扁": "包装破损", "压扁": "包装破损",
    "撕裂": "包装破损", "包装撕裂": "包装破损", "泡水": "包装破损", "受潮": "包装破损",
    "泡沫碎裂": "包装破损", "破损包装": "包装破损", "damaged package": "包装破损",
    "broken package": "包装破损", "crushed box": "包装破损", "crushed": "包装破损",
    "torn packaging": "包装破损", "torn box": "包装破损", "package damaged": "包装破损",
    "damaged box": "包装破损", "water damaged": "包装破损",
    # 无明显破损
    "无明显破损": "无明显破损", "无破损": "无明显破损", "完好": "无明显破损",
    "外观完好": "无明显破损", "正常": "无明显破损", "无损": "无明显破损",
    "no damage": "无明显破损", "intact": "无明显破损", "good condition": "无明显破损",
    "undamaged": "无明显破损", "no obvious damage": "无明显破损", "fine": "无明显破损",
    # 无法映射 / 模型自报不确定 -> 需人工（业务兜底，非第 6 枚举）
    "需人工": NEED_MANUAL, "无法判断": NEED_MANUAL, "无法识别": NEED_MANUAL,
    "不确定": NEED_MANUAL, "unknown": NEED_MANUAL, "other": NEED_MANUAL,
    "其他": NEED_MANUAL, "未知": NEED_MANUAL, "unclear": NEED_MANUAL,
}

# 发给视觉模型的提示词：强制只输出 JSON，枚举与代码一致
VISION_PROMPT = (
    "你是电商售后破损质检助手。请判断这张商品售后图片的破损情况，只输出一个 JSON 对象，"
    "不要输出任何解释或 markdown 代码块。JSON 字段如下：\n"
    "damage_types：数组，元素只能是以下 5 个值之一或多个：裂痕、污渍、缺件、包装破损、无明显破损；"
    "若图片无法判断或不属于上述类型，返回 [\"需人工\"]。\n"
    "severity：整数 1-3，缺件/包装破损=3，裂痕=2，污渍/无明显破损=1；多标签取最严重。\n"
    "confidence：0 到 1 之间的浮点数。\n"
    "bbox：破损区域归一化坐标数组，每项为 [x1,y1,x2,y2]，取值 0-1；无破损区域返回空数组 []。\n"
    "示例：{\"damage_types\":[\"裂痕\"],\"severity\":2,\"confidence\":0.91,\"bbox\":[[0.31,0.22,0.68,0.71]]}"
)

logger = logging.getLogger("vision.damage_detector")

# ---------------------------------------------------------------------------
# 1. 环境与图片预处理
# ---------------------------------------------------------------------------

def _load_dotenv() -> None:
    """尽力加载 vision/.env 或仓库根 .env；未安装 python-dotenv 或文件不存在时静默跳过。"""
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:
        return
    here = Path(__file__).resolve().parent
    for candidate in (here / ".env", here.parent / ".env"):
        if candidate.exists():
            load_dotenv(candidate, override=False)
            break


def _resolve_provider(provider: Optional[str]) -> str:
    p = (provider or os.getenv("VISION_PROVIDER", "ark")).strip().lower()
    if p not in ("ark", "auto"):
        raise ValueError("仅支持真实 Ark 视觉模型")
    return "ark"


def _prepare_image_b64(image_path: Path) -> Tuple[str, int, int]:
    """打开并预处理图片，返回 (data_url, width, height)。无法读取时抛 ValueError(E01)。"""
    try:
        from PIL import Image
    except Exception as exc:  # Pillow 缺失属于环境问题，按图片不可读处理
        raise ValueError(f"Pillow 未安装：{exc}") from exc

    if not image_path.exists() or not image_path.is_file():
        raise FileNotFoundError(f"图片不存在：{image_path}")
    try:
        with Image.open(image_path) as im:
            im.load()
            im = im.convert("RGB")
            w, h = im.size
            if max(w, h) > DEFAULT_MAX_IMAGE_SIDE:
                scale = DEFAULT_MAX_IMAGE_SIDE / max(w, h)
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))))
                w, h = im.size
            import io
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=90)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    except (OSError, ValueError) as exc:
        raise ValueError(f"图片无法解码：{image_path}（{exc}）") from exc
    return f"data:image/jpeg;base64,{b64}", w, h


def _decode_b64_bytes(image_b64: str) -> bytes:
    """解析 base64 字符串（纯 base64 或 Data URL）并解码为原始字节；失败抛 ValueError。"""
    if image_b64 is None or str(image_b64).strip() == "":
        raise ValueError("base64 图片入参为空")
    text = str(image_b64).strip()
    # 去掉 Data URL 前缀
    if "," in text and text.lower().startswith("data:"):
        _, text = text.split(",", 1)
    try:
        raw = base64.b64decode(text, validate=False)
    except Exception as exc:
        raise ValueError(f"base64 解码失败：{exc}") from exc
    if not raw:
        raise ValueError("base64 解码结果为空")
    return raw


def _load_image_from_b64(image_b64: str) -> Tuple[str, int, int]:
    """B2-2：直接从 base64 字符串加载图片，返回 (data_url, width, height)。

    支持两种入参：纯 base64，或 `data:image/<fmt>;base64,<payload>` 形式的 Data URL。
    解码失败 / 格式不支持 / 无法打开时抛 ValueError（由 recognize 收敛为 E01，不进模型）。
    """
    raw = _decode_b64_bytes(image_b64)
    try:
        from PIL import Image
        import io
        with Image.open(io.BytesIO(raw)) as im:
            im.load()
            im = im.convert("RGB")
            w, h = im.size
            if max(w, h) > DEFAULT_MAX_IMAGE_SIDE:
                scale = DEFAULT_MAX_IMAGE_SIDE / max(w, h)
                im = im.resize((max(1, int(w * scale)), max(1, int(h * scale))))
                w, h = im.size
            buf = io.BytesIO()
            im.save(buf, format="JPEG", quality=90)
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception as exc:
        raise ValueError(f"base64 图片无法解码：{exc}") from exc
    return f"data:image/jpeg;base64,{b64}", w, h


# ---------------------------------------------------------------------------
# 2. 标签归一化与结果构造
# ---------------------------------------------------------------------------

def map_raw_label(raw: str) -> str:
    """把模型原始标签映射到 5 枚举或“需人工”。未命中返回 NEED_MANUAL（不造第 6 类）。"""
    if raw is None:
        return NEED_MANUAL
    key = str(raw).strip().lower().replace(" ", "")
    if not key:
        return NEED_MANUAL
    if key in LABEL_MAP:
        return LABEL_MAP[key]
    # 包含式兜底（如 “screen crack” 含 crack），仍命中已知枚举
    for known, std in LABEL_MAP.items():
        if known and known in key:
            return std
    return NEED_MANUAL


def _normalize_bbox(bbox: Any, w: int, h: int) -> List[List[int]]:
    """把模型 bbox 统一为像素坐标 [[x1,y1,x2,y2], ...]，非法项丢弃。"""
    out: List[List[int]] = []
    if not isinstance(bbox, list):
        return out
    for item in bbox:
        try:
            if not isinstance(item, (list, tuple)) or len(item) != 4:
                continue
            x1, y1, x2, y2 = [float(v) for v in item]
            if not (0 <= x1 <= 1 and 0 <= y1 <= 1 and 0 <= x2 <= 1 and 0 <= y2 <= 1):
                # 可能已是像素坐标
                if x1 > 1 or y1 > 1 or x2 > 1 or y2 > 1:
                    px = [x1, y1, x2, y2]
                else:
                    px = [x1 * w, y1 * h, x2 * w, y2 * h]
            else:
                px = [x1 * w, y1 * h, x2 * w, y2 * h]
            x1, y1, x2, y2 = px
            x1, x2 = sorted((max(0, min(w, x1)), max(0, min(w, x2))))
            y1, y2 = sorted((max(0, min(h, y1)), max(0, min(h, y2))))
            if x2 - x1 >= 1 and y2 - y1 >= 1:
                out.append([int(round(x1)), int(round(y1)), int(round(x2)), int(round(y2))])
        except (TypeError, ValueError):
            continue
    return out


def _severity_from_types(types: List[str]) -> int:
    """按严重度排序取最高，收敛到 1-3；含“需人工”时给最低 1（转人工由裁决层决定）。"""
    if NEED_MANUAL in types or not types:
        return 1
    rank = max(SEVERITY_RANK.get(t, 1) for t in types)
    return RANK_TO_SEVERITY.get(rank, 1)


def _clip_confidence(value: Any) -> float:
    """置信度归一到 0-1；兼容模型误返回 0-100 的情况。"""
    try:
        c = float(value)
    except (TypeError, ValueError):
        return 0.0
    if c > 1.0:  # 0-100 写法兼容
        c = c / 100.0
    return round(max(0.0, min(1.0, c)), 4)


def _success_result(image_id: str, types: List[str], severity: int, confidence: float,
                    bbox: List[List[int]], model: str, raw_json: str) -> Dict[str, Any]:
    """构造成功结果（7 固定字段 + error=None）。"""
    # 去重并按严重度降序排列，保证输出稳定
    seen: List[str] = []
    for t in types:
        if t not in seen:
            seen.append(t)
    seen.sort(key=lambda t: SEVERITY_RANK.get(t, 0), reverse=True)
    return {
        "image_id": image_id,
        "damage_types": seen,
        "severity": int(severity),
        "confidence": float(confidence),
        "bbox": bbox,
        "model": model,
        "raw_json": raw_json,
        "error": None,
    }


def _error_result(image_id: str, model: str, raw_json: str, code: str) -> Dict[str, Any]:
    """构造降级结果：与正常同 schema（7 字段齐全），damage_types=["需人工"]，error=错误码。"""
    return {
        "image_id": image_id,
        "damage_types": [NEED_MANUAL],
        "severity": 1,
        "confidence": 0.0,
        "bbox": [],
        "model": model,
        "raw_json": (raw_json or "")[:8000],
        "error": code,
    }


# ---------------------------------------------------------------------------
# 3. 真实后端：火山方舟 Ark（OpenAI 兼容视觉接口）
# ---------------------------------------------------------------------------

def _call_ark(image_b64_url: str, timeout: int, max_retries: int) -> Tuple[str, str]:
    """调用 Ark 视觉接口，返回 (模型原始响应文本, 实际模型名)。失败抛异常由上层收敛。"""
    import requests  # 延迟导入，仅真实模型请求时使用

    api_key = os.getenv("ARK_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未配置 ARK_API_KEY，请在 vision/.env 中填写训练营发放的密钥")
    base_url = os.getenv("ARK_BASE_URL", ARK_DEFAULT_BASE_URL).rstrip("/")
    model = os.getenv("ARK_VISION_MODEL", ARK_DEFAULT_MODEL).strip()
    url = f"{base_url}/chat/completions"
    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": VISION_PROMPT},
                    {"type": "image_url", "image_url": {"url": image_b64_url}},
                ],
            }
        ],
    }

    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):  # 首次 + 重试 1 次
        try:
            resp = requests.post(url, headers=headers, json=payload, timeout=timeout)
            if resp.status_code in (429, 500, 502, 503, 504):
                # 限流 / 服务端临时错误：重试 1 次
                last_exc = RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
                if attempt < max_retries:
                    time.sleep(2)
                    continue
                raise last_exc
            if resp.status_code >= 400:
                # 401/403/400 等不重试（密钥、参数问题），直接抛出由上层归 E04
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:300]}")
            return resp.text, model
        except requests.exceptions.Timeout as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(2)
                continue
            raise
        except requests.exceptions.ConnectionError as exc:
            last_exc = exc
            if attempt < max_retries:
                time.sleep(2)
                continue
            raise
    raise last_exc or RuntimeError("模型调用失败")


def _parse_model_content(raw_text: str) -> Dict[str, Any]:
    """从 Ark 响应中取出 content 并解析为 dict；兼容 ```json 代码块与前后多余文字。"""
    try:
        envelope = json.loads(raw_text)
        content = envelope["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError):
        # 响应体本身可能就是模型 content（少数网关直接返回文本）
        content = raw_text

    if isinstance(content, dict):
        return content
    text = str(content).strip()
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S | re.I)
    if fence:
        text = fence.group(1).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("模型返回中找不到 JSON 对象（报文可能被截断）")
    return json.loads(text[start:end + 1])


# ---------------------------------------------------------------------------
def recognize(image_path: Optional[str | Path] = None, image_b64: Optional[str] = None,
              provider: Optional[str] = None, timeout: int = DEFAULT_TIMEOUT,
              max_retries: int = DEFAULT_MAX_RETRIES,
              image_id: Optional[str] = None) -> Dict[str, Any]:
    """识别单张破损图片，返回固定 7 字段（+error）的 dict；任何异常都不向外抛。

    B2-2：图片路径与 base64 字符串二选一，同时给定时优先路径；两者都空按 E01 降级。

    :param image_path: 图片路径（jpg/png 等 Pillow 支持格式）
    :param image_b64: base64 字符串（纯 base64 或 data:image/...;base64,<payload>）；解码失败按 E01，不进模型
    :param provider: "ark" 真实视觉模型 / None 使用真实 Ark
    :param timeout: 单次 HTTP 超时秒数，默认 30
    :param max_retries: 失败重试次数，默认 1
    :param image_id: 图片标识；缺省取路径文件名（不含扩展名），base64 入参时取内容哈希前 8 位
    :return: 结果 dict；成功 error=None，失败 error 为 E01/E04，damage_types=["需人工"]
    """
    _load_dotenv()
    used_provider = _resolve_provider(provider)
    model_name = _ark_model_id(os.getenv("ARK_VISION_MODEL", ARK_DEFAULT_MODEL))

    # 5.0 入参二选一解析（B2-2）
    path: Optional[Path] = None
    source: Optional[str] = None
    if image_path:
        path = Path(image_path)
        source = "path"
        if not image_id:
            image_id = path.stem
    elif image_b64:
        source = "base64"
        if not image_id:
            image_id = "image-" + hashlib.md5(str(image_b64).encode("utf-8")).hexdigest()[:8]
    else:
        return _error_result(image_id or "image", model_name,
                             "[E01] 未提供图片路径或 base64 入参", ERR_IMAGE_UNREADABLE)

    # 5.1 图片可读性（E01）；base64 解码失败同样在进模型前收敛为 E01
    fingerprint = ""
    try:
        if source == "path":
            raw_bytes = path.read_bytes()
            fingerprint = hashlib.md5(raw_bytes).hexdigest()[:16]
            data_url, w, h = _prepare_image_b64(path)
            key = path.name
        else:
            raw_bytes = _decode_b64_bytes(image_b64)
            fingerprint = hashlib.md5(raw_bytes).hexdigest()[:16]
            data_url, w, h = _load_image_from_b64(image_b64)
            key = image_id or "image"
    except Exception as exc:
        logger.warning("图片不可读 E01: %s", exc)
        return _error_result(image_id, model_name, f"[E01] {exc}", ERR_IMAGE_UNREADABLE)

    # 5.3 真实 Ark 后端（E04 收敛超时 / 429 / 非法 JSON / 网络与鉴权异常）
    try:
        raw_text, raw_model = _call_ark(data_url, timeout, max_retries)
        model_name = _ark_model_id(raw_model)
        parsed = _parse_model_content(raw_text)
        raw_types = parsed.get("damage_types", [])
        if isinstance(raw_types, str):
            raw_types = [raw_types]
        mapped: List[str] = []
        for rt in raw_types:
            std = map_raw_label(str(rt))
            if std == NEED_MANUAL:
                # 任一标签无法映射：保守转人工，不把未知标签塞进 5 枚举
                mapped = [NEED_MANUAL]
                break
            if std not in mapped:
                mapped.append(std)
        if not mapped:
            mapped = [NEED_MANUAL]

        confidence = _clip_confidence(parsed.get("confidence", 0.0))
        bbox = _normalize_bbox(parsed.get("bbox", []), w, h)
        severity = _severity_from_types(mapped)
        return _success_result(image_id, mapped, severity, confidence, bbox,
                               model_name, raw_text[:8000])
    except Exception as exc:
        logger.warning("视觉模型调用失败 E04: %s", exc)
        snippet = ""
        try:
            snippet = str(exc)[:800]
        except Exception:
            pass
        return _error_result(image_id, model_name, f"[E04] {snippet}", ERR_MODEL_FAILED)


# ---------------------------------------------------------------------------
# 6. 命令行入口
# ---------------------------------------------------------------------------

def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python vision/damage_detector.py",
        description="多模态售后破损识别（B-1/B2-2）：图片路径或 base64 二选一，输出固定 7 字段 JSON。",
        epilog="示例：python vision/damage_detector.py --image vision/samples/sample_crack.jpg",
    )
    parser.add_argument("--image", help="待识别图片路径（与 --image-b64 / --image-b64-file 二选一）")
    parser.add_argument("--image-b64", help="base64 图片字符串（纯 base64 或 Data URL）")
    parser.add_argument("--image-b64-file", help="含 base64 图片的文本文件路径（便于命令行演示）")
    parser.add_argument("--provider", choices=["ark", "auto"], default=None,
                        help="识别后端：ark/auto=火山方舟真实模型")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help="单次调用超时秒数，默认 30")
    parser.add_argument("--max-retries", type=int, default=DEFAULT_MAX_RETRIES, help="失败重试次数，默认 1")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """命令行入口：缺图片入参时打印中文提示并以退出码 2 结束（不抛 traceback）。"""
    parser = _build_parser()
    args = parser.parse_args(argv)

    b64 = args.image_b64
    if args.image_b64_file:
        b64 = Path(args.image_b64_file).read_text(encoding="utf-8").strip()

    if not args.image and not b64:
        print("【用法提示】请通过 --image 指定图片路径，或通过 --image-b64 / --image-b64-file 传入 base64，例如：")
        print("    python vision/damage_detector.py --image vision/samples/sample_crack.jpg")
        print("可选参数：--provider ark|auto  --timeout 30  --max-retries 1")
        return 2
    if args.image and not Path(args.image).exists():
        print(f"【错误 E01】图片不存在或不可读：{args.image}")
        print("请检查路径是否正确（相对路径相对于仓库根目录或当前工作目录）。")
        return 2

    result = recognize(image_path=args.image, image_b64=b64, provider=args.provider,
                       timeout=args.timeout, max_retries=args.max_retries)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    # 识别成功（error=None）返回 0；降级/失败返回 1，便于脚本判断
    return 0 if result.get("error") is None else 1


if __name__ == "__main__":
    sys.exit(main())
