
"""C-1 图片理解节点：校验图片并接入 B 的视觉识别工具。"""

import logging
import math
import re
from pathlib import Path

from PIL import Image

from common.error_codes import E01, E04
from ..errors import ToolFailure
from ..state import DAMAGE_PRIORITY


logger = logging.getLogger(__name__)


# B 角色视觉接口的七个核心字段
VISION_FIELDS = {
    "image_id",
    "damage_types",
    "severity",
    "confidence",
    "bbox",
    "model",
    "raw_json"
}


def failed(code):
    """返回统一的视觉节点失败结果。"""
    return {
        "image_result": None,
        "error": code
    }


def valid_model(model):
    return (isinstance(model, str) and not model.lower().startswith(("ep-", "deployment-"))
            and re.fullmatch(r"[A-Za-z0-9]+-[A-Za-z0-9][A-Za-z0-9._-]*-v?\d+(?:\.\d+)*", model) is not None)


def valid_vision_result(result):
    """校验视觉模型返回结果是否符合 v1.1 契约。"""

    if not isinstance(result, dict):
        return False

    # 检查必备字段，允许额外的 error 字段
    keys = set(result)

    if (
        not VISION_FIELDS <= keys
        or keys - VISION_FIELDS - {"error"}
    ):
        return False

    # 检查字符串字段
    if not all(
        isinstance(result[k], str)
        for k in ("image_id", "model", "raw_json")
    ):
        return False

    # §8.4 供应商-模型名-版本；禁止裸模型名或内部部署 ID。
    if not valid_model(result["model"]):
        return False

    # 检查破损标签
    labels = result["damage_types"]

    if (
        not isinstance(labels, list)
        or not labels
        or not all(
            isinstance(x, str) and x in DAMAGE_PRIORITY
            for x in labels
        )
    ):
        return False

    # 检查严重程度：1~3
    severity = result["severity"]

    if type(severity) is not int or not 1 <= severity <= 3:
        return False

    # 检查置信度：0~1
    confidence = result["confidence"]

    if (
        type(confidence) is not float
        or not 0 <= confidence <= 1
    ):
        return False

    # 检查目标框格式
    boxes = result["bbox"]

    if not isinstance(boxes, list):
        return False

    return all(
        isinstance(box, list)
        and len(box) == 4
        and all(
            type(x) in (int, float) and math.isfinite(x)
            for x in box
        )
        for box in boxes
    )


def check_image(path):
    """Local preflight; no model call for invalid images."""
    try:
        if not isinstance(path, str) or not path.strip() or not Path(path).is_file():
            return False
        with Image.open(path) as img:
            img.load()
        return True
    except (OSError, ValueError, TypeError, Image.DecompressionBombError):
        return False


def image_understand(state: dict, *, tools=None) -> dict:
    """符合 interface_v1.md 的公开节点入口。"""
    from ..tools.factory import public_node
    return public_node(state, image_understand_with_tools, tools, kind="image")


def image_understand_with_tools(state: dict, tools=None) -> dict:
    """
    图片理解节点内部实现，支持工具依赖注入。

    输入：
        image_path：图片路径

    输出：
        image_result：结构化视觉识别结果

    异常：
        E01：图片不可读
        E04：模型调用超时或暂定的视觉服务异常

    约束：
        不修改 query、intent、decision；
        不新增 damage_type 顶层字段；
        保留上游错误码。
    """

    # 1. 保留已有错误
    if state.get("error"):
        return {}

    # 2. 获取并校验图片路径
    path = state.get("image_path")

    try:
        checker = getattr(tools, "image_check", None) or check_image
        if not checker(path):
            return failed(E01)
    except Exception:
        return failed(E01)

    # 3. 调用视觉识别工具
    try:
        if tools is None:
            raise RuntimeError("缺少显式工具依赖；请使用公开节点入口")

        result = tools.recognize(path)

        # 4. 处理 B 角色返回的错误码
        if (
            isinstance(result, dict)
            and result.get("error") is not None
        ):
            code = result["error"]

            if code in (E01, E04):
                return {
                    "image_result": ({k: result[k] for k in VISION_FIELDS}
                                     if valid_vision_result(result) else None),
                    "error": code
                }

            logger.warning("视觉工具返回未约定错误码")
            return failed(E04)

        # 5. 校验正常返回结构
        if not valid_vision_result(result):
            logger.warning("视觉工具返回结构不符合契约")
            return failed(E04)

        # 6. 只更新本节点负责的字段
        return {
            "image_result": {k: result[k] for k in VISION_FIELDS}
        }

    except TimeoutError:
        return failed(E04)

    except ToolFailure as exc:
        logger.warning(
            "视觉工具失败：%s",
            type(exc).__name__
        )

        return failed(
            getattr(exc, "code", None)
            if getattr(exc, "code", None) in (E01, E04)
            else E04
        )

    except Exception as exc:
        logger.warning(
            "视觉工具异常：%s",
            type(exc).__name__
        )

        return failed(E04)
