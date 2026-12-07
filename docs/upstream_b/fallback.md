# B2-4 感知节点降级与异常回归（可复现）

- 版本：v2.0（第二周，经 `image_understand` 节点入口回归）
- 日期：2026-12-05
- 拟稿人：郭永亮（B 多模态感知）
- 对应交付物：《第二周分工与交付清单》B2-4；脚本 `vision/fallback_demo.py`；节点 `orchestrator/nodes/image_understand.py`

## 1. 目的与回归口径

视觉模型调用可能超时、额度不足、返回非法报文，或图片本身不可读。B2-4 用 `unittest.mock` 造异常，**不依赖真实 API Key、不发起真实网络请求**，在编排节点入口回归，验证：

1. 异常不外抛 traceback，节点不中断链路，统一收敛为降级结果；
2. 降级输出与正常输出**同 schema**（固定七字段齐全，`damage_types=["需人工"]`，`error` 填错误码）；
3. 节点返回只含 `image_result` 一个键，**不改写** `query / decision / rule_ids` 等他人字段；
4. 错误码来自 D-1 错误码表（`E01 图片不可读` / `E04 模型超时与服务异常`），感知侧不自行造码。

## 2. 复现命令

```bash
# 仓库根目录下，依次回归 4 个场景（exit 0 表示全部通过）
python vision/fallback_demo.py

# 单独回归某一场景
python vision/fallback_demo.py --scene e01           # ① 图片不可读 E01
python vision/fallback_demo.py --scene timeout      # ② API 超时 >30s E04
python vision/fallback_demo.py --scene quota        # ③ 额度不足 / 429 E04
python vision/fallback_demo.py --scene invalid_json # ④ 非法 JSON / 截断报文 E04

python vision/fallback_demo.py --help
```

每场景结束做两类断言：schema 校验（七字段齐全、`damage_types==["需人工"]`、`error` 正确、`model` 非空）与节点契约校验（返回仅含 `image_result`、哨兵字段未被改写）。断言失败以 exit 1 退出；运行日志同时写入 `vision/fallback_logs/fallback_demo_<时间戳>.log`。

> **依赖说明**：降级回归仅用 Python 标准库（`argparse/json/base64/unittest.mock/pathlib/copy` 等），读图用标准库读取字节并 base64，超时异常在缺少 `requests` 时用内置 `TimeoutError` 兜底；无需 `pip install`、无需 API Key、不发起网络请求。真实识别与批量测试仍需先安装 `vision/requirements.txt`。

## 3. 场景判定条件与降级输出

| 场景 | 错误码 | 判定条件（何时归入该码） | 触发方式（mock / 真实路径） | 降级输出要点 |
| --- | --- | --- | --- | --- |
| ① 图片不可读 | E01 | 图片文件不存在；图片无法解码或格式不支持；**base64 解码失败 / 为空 / 非合法 Data URL**；未提供图片路径或 base64 入参。判定发生在**进模型之前**，不调用视觉模型 | 传入不存在的图片路径（真实文件系统路径，不 mock） | 七字段齐全；`damage_types=["需人工"]`；`severity=1`、`confidence=0.0`、`bbox=[]`；`error="E01"`；`raw_json` 保留可读性校验失败原因 |
| ② API 超时 | E04 | 单次 HTTP 超时超过 `VISION_TIMEOUT`（默认 30s）；重试 1 次后仍超时；`requests.exceptions.Timeout` / 连接超时 | `mock.patch` 替换 `_call_ark` 抛超时异常 | 同上 schema；`error="E04"`；`raw_json` 保留超时异常片段；`model` 回填尝试使用的模型 id |
| ③ 额度不足 / 429 | E04 | HTTP 429 限流 / 额度不足（`RateLimitExceeded` 等）；500/502/503/504 服务端临时错误，重试 1 次后仍失败 | `mock.patch` 替换 `_call_ark` 抛 `HTTP 429` | 同上，`error="E04"`；`raw_json` 保留 `HTTP 429 / RateLimitExceeded` 原始片段便于区分 |
| ④ 非法 JSON / 截断报文 | E04 | 模型响应体解析失败：找不到 JSON 对象、报文被截断、`choices/message/content` 结构缺失、`json.loads` 抛错 | `mock.patch` 让 `_call_ark` 返回截断的 content 字符串 | 同上，`error="E04"`；`raw_json` 保留截断响应片段 |

> 429 / 额度不足归类：D-1 v1.0 仅 4 个错误码，未单列额度码；感知侧将 429 归入 **E04（模型服务异常）**，并在 `raw_json` 保留原始片段。若接口契约 v1.1 新增额度专用码，以冻结版为准同步常量，感知侧不自行造码。

## 4. 降级输出 schema（与正常识别完全一致）

```json
{
  "image_id": "fallback_demo",
  "damage_types": ["需人工"],
  "severity": 1,
  "confidence": 0.0,
  "bbox": [],
  "model": "doubao-vision-pro-1.5",
  "raw_json": "[E04] simulated read timeout after 30s (requests.exceptions.Timeout)",
  "error": "E04"
}
```

- `damage_types=["需人工"]`：表示无法可靠识别、转人工，**不是第 6 个破损枚举**（见 `docs/damage_label_map.md`）。
- `error=null` 表示调用成功；`error="E01"/"E04"` 表示系统侧降级。两类保持同一 schema，编排层（C）按 `error` 非空转“需人工”，感知节点不做业务裁决。
- `model` 字段格式为 `{vendor}-{model}-{version}`，定义与示例见 `docs/model_field_spec.md`（B2-5，待并入接口契约 v1.1）。

## 5. 节点行为与链路影响

- 节点 `image_understand(state)` 只读入参 state，返回 `{"image_result": ...}`；不拷贝、不写入 `query / decision / rule_ids / product_id / order_info` 等他人字段。
- 降级后节点不抛异常、不中断链路：编排层可据 `image_result.error` 非空转“需人工”，并继续写轨迹、记录错误码供 E 埋点统计与第 3 周归因。
- 缓存短路：B2-3 评测离线场景走标签缓存，不实时调模型；降级回归用 `use_cache=False`，确保异常路径不被缓存命中掩盖。

## 6. 留档说明

- 运行日志：`vision/fallback_logs/fallback_demo_<YYYYMMDD_HHMMSS>.log`（控制台与日志双写，含每场景断言结论与时间戳）。
- 第 1 周留档截图 `vision/fallback_logs/vision_fallback_*_20261129.png` 为旧 recognize 入口演示；第 2 周以节点入口现场复跑为准，验收会在验收机重跑后可按 `<模块>_<内容>_<日期>.png` 规范替换截图。
