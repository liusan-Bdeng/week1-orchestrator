# B-4 感知节点降级与异常样例（可复现）

- 版本：v1.0
- 日期：2026-11-28
- 拟稿人：郭永亮（B 多模态感知）
- 对应交付物：《第1周交付与验收清单》B-4
- 脚本：`vision/fallback_demo.py`
- 截图：`vision/fallback_logs/vision_fallback_timeout_20261129.png`、`vision_fallback_quota_20261129.png`、`vision_fallback_invalid_json_20261129.png`

## 1. 目的

视觉模型调用可能超时、额度不足或返回非法报文。B-4 用 `unittest.mock` 造异常，**不依赖真实 API Key、不发起真实网络请求**，可在任意机器复现 3 个规定场景，验证：

1. 异常不外抛 traceback，统一收敛为降级结果；
2. 降级输出与 B-1 正常输出**同 schema**（固定 7 字段齐全，`damage_types=["需人工"]`，`error` 填错误码）；
3. 错误码来自 D-1 错误码表（`E01 图片不可读` / `E04 模型超时与服务异常`），不自行造码。

## 2. 复现命令

```bash
# 仓库根目录下，依次演示 3 个规定场景（exit 0 表示全部通过）
python vision/fallback_demo.py

# 单独演示某一场景
python vision/fallback_demo.py --scene timeout      # ① API 超时
python vision/fallback_demo.py --scene quota        # ② 额度不足 / 429
python vision/fallback_demo.py --scene invalid_json # ③ 返回非法 JSON（截断报文）

# 补充：图片不可读 E01（B-1 图片读取路径，非规定 3 场景之一）
python vision/fallback_demo.py --scene e01

# 查看用法
python vision/fallback_demo.py --help
```

脚本每场景结束会做 schema 断言（7 字段齐全、`damage_types==["需人工"]`、`error` 正确），断言失败以 exit 1 退出；运行日志同时写入 `vision/fallback_logs/fallback_demo_<时间戳>.log`。

## 3. 三个规定场景

| 场景 | 触发方式（mock） | 输入 | 实际返回片段 | 降级输出要点 | 预期用户可见结论 | 错误码 |
| --- | --- | --- | --- | --- | --- | --- |
| ① API 超时（>30s） | `mock.patch` 让 `_call_ark` 抛 `requests.exceptions.Timeout`，重试 1 次仍超时 | `vision/samples/sample_crack.jpg` | `read timed out after 30s` | 7 字段齐全；`damage_types=["需人工"]`；`severity=1`、`confidence=0.0`、`bbox=[]`；`error="E04"` | 图片识别服务响应超时，已自动重试仍未成功，已转人工复核，请稍后重试或重新上传更清晰照片 | E04 |
| ② 额度不足 / 429 | `mock.patch` 让 `_call_ark` 抛 `HTTP 429 RateLimitExceeded / quota exceeded` | 同上 | `HTTP 429: {"error":{"code":"RateLimitExceeded",...}}` | 同上，`error="E04"` | 识别服务繁忙或额度不足，已自动降级为人工复核，售后申请已记录，客服将尽快结合原图处理 | E04 |
| ③ 返回非法 JSON（截断报文） | `mock.patch` 让 `_call_ark` 返回被截断的 content 字符串，`json.loads` 失败 | 同上 | `{"choices":[{"message":{"content":"{\"damage_types\":[\"裂痕\",\"污渍...`（中途截断） | 同上，`error="E04"` | 识别结果解析异常，为避免误判已转人工复核，请客服结合原图确认破损类型 | E04 |

补充场景 `--scene e01`：传入不存在的图片路径，`recognize` 在调用模型前的图片可读性校验即收敛，返回 `error="E01"`、`damage_types=["需人工"]`，用户可见结论为“图片无法读取或格式不支持，请重新上传清晰的 JPG/PNG 照片”。

## 4. 降级输出 schema（与 B-1 完全一致）

降级结果始终包含 B-1 固定 7 字段 + `error`，示例（场景①）：

```json
{
  "image_id": "sample_crack",
  "damage_types": ["需人工"],
  "severity": 1,
  "confidence": 0.0,
  "bbox": [],
  "model": "doubao-1.5-vision-pro-32k",
  "raw_json": "[E04] simulated read timeout after 30s (requests.exceptions.Timeout)",
  "error": "E04"
}
```

- `damage_types` 固定为 `["需人工"]`：表示无法可靠识别、转人工，**不是第 6 个破损枚举**（见 B-2 `docs/damage_label_map.md` 3.1/3.4）。
- `error=None` 表示调用成功（含“模型返回无法映射标签 → 业务兜底需人工”的情况）；`error="E01"/"E04"` 表示系统侧降级。两类都保持同一 schema，编排层（C）可统一按 `error` 字段决定是否进入人工裁决。

## 5. 错误码口径与待冻结项

- 错误码来自第 1 周清单 D-1 已明确的 4 码：`E01 图片不可读`、`E02 无匹配规则`、`E03 订单缺失`、`E04 模型超时`。感知侧只产生 **E01 / E04**。
- **429/额度不足的归类**：D-1 v1.0 仅设 4 个错误码，未单列“额度”码；感知侧将 429 限流/额度不足归入 **E04（模型服务异常）**，并在 `raw_json` 保留 `HTTP 429 / RateLimitExceeded` 原始片段便于区分。若何普欣 `docs/interface_v1.md` v1.0 冻结时新增额度专用码，以冻结版为准同步常量，**本周不自行造码**。
- 用户可见话术为感知侧建议稿，最终以 D-1 接口契约 v1.0 的“触发条件 + 用户可见话术”为准。

## 6. 截图留档说明

`vision/fallback_logs/` 下 3 张 PNG 为云主机环境**真实运行** `fallback_demo.py --scene <场景>` 的终端输出渲染留档（标题栏含命令与运行时间，正文为真实 stdout/stderr），文件名按验收清单 G11 示例命名（`vision_fallback_<场景>_20261129.png`）。验收会现场以组长本机 `python vision/fallback_demo.py` 复跑为准；若在 Windows 本机重跑，可用 `Win+Shift+S` 截取真实终端替换本目录截图，保持文件名不变。

## 7. 与第 2 周工作的衔接

- 感知节点（C 编排层 `image_understand`）接入本 `recognize()`，超时/重试/降级逻辑直接复用；
- 评测跑批前批量预生成标签并缓存（第 2 周），跑批阶段不再实时调用模型，从源头降低超时与额度风险（风险提示第 3 条，责任人郭永亮、徐峻威）；
- 降级样本进入失败案例台账时，`error` 码与 D-1 口径一致，便于第 3 周“模态未融合”归因区分“识别错误”与“标签未进入检索条件”。

> （注：部分内容由豆包 AI 生成）