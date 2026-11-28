
"""C-1 图片理解节点：校验图片并接入 B 的视觉识别工具。"""

import logging
import math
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


def valid_vision_result(result):
    """校验视觉模型返回结果是否符合 v1.0 契约。"""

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


def image_understand(state: dict) -> dict:
    """符合 interface_v1.md 的公开节点入口。"""
    return {**state, **image_understand_with_tools(state)}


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
        if (
            not isinstance(path, str)
            or not path.strip()
            or not Path(path).is_file()
        ):
            return failed(E01)

        # 检查图片是否能够正常解码
        with Image.open(path) as img:
            img.load()

    except (
        OSError,
        ValueError,
        TypeError,
        Image.DecompressionBombError
    ):
        return failed(E01)

    # 3. 调用视觉识别工具
    try:
        if tools is None:
            from ..tools.factory import mock_tools
            tools = mock_tools()

        result = tools.recognize(path)

        # 4. 处理 B 角色返回的错误码
        if (
            isinstance(result, dict)
            and result.get("error") is not None
        ):
            code = result["error"]

            if code in (E01, E04):
                return {
                    "image_result": (
                        result
                        if valid_vision_result(result)
                        else None
                    ),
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
            "image_result": result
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
