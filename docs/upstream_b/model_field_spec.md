# model 字段格式定义（B2-5，供接口契约 v1.1 并入）

> 负责人：郭永亮（B 多模态感知） · 日期：2026-12-05 · 状态：待何普欣并入 `docs/interface_v1.md` v1.1
> 对应《第二周分工与交付清单》B2-5：给出统一格式 `供应商-模型名-版本`，附 1 个真实返回示例。

## 1. 字段定义（可直接并入接口契约表格）

| 字段 | 类型 | 格式约束 | 取值 / 说明 | 写入方 |
| --- | --- | --- | --- | --- |
| `model` | string | `{vendor}-{model}-{version}`，三段，全小写，连字符 `-` 分隔；`version` 段保留语义版本号小数点；非空 | 标识本次识别实际使用的视觉模型与版本；离线演示后端固定 `mock-deterministic-1.0` | B 感知节点 `image_understand`（经 `damage_detector.recognize` 写入 `image_result.model`） |

`image_result` 其余 7 字段口径不变：`image_id / damage_types / severity / confidence / bbox / model / raw_json`，另带 `error`（成功为 `null`）。

## 2. 格式规则

1. **三段结构**：`vendor`（供应商）- `model`（模型名）- `version`（版本），段间用连字符；不允许出现空格、下划线、大写字母。
2. **vendor 段**：小写供应商标识，当前取值：
   - `doubao`：火山方舟（Ark）豆包视觉模型；
   - `mock`：离线确定性演示后端（不调用真实模型）；
   - 其他接入本地/开源模型时按供应商另取小写标识（如 `qwen`、`local`），并在接口契约补登记。
3. **model 段**：模型名小写、连字符分词，去掉冗余后缀（如 `-32k` 上下文长度标注不进 model id，避免版本漂移导致 id 变化）。
4. **version 段**：语义版本 `major.minor`，**保留小数点**（如 `1.5`，不写成 `1-5`）；无明确版本时取模型发布日期或供应商内部版本，并在契约备注。
5. **空值禁止**：`model` 不允许为空字符串或 `null`；降级（E01/E04）结果同样回填实际使用/尝试的模型 id。

## 3. 代码落地与配置

- 规范拼接函数：`damage_detector.format_model_id(vendor, model, version)`，示例 `format_model_id("doubao", "vision-pro", "1.5")` → `doubao-vision-pro-1.5`。
- 真实后端 model id 解析优先级：
  1. 环境变量 `ARK_MODEL_ID`（直接给规范三段 id，推荐，上线前在 `.env` 配置）；
  2. 未配置时由 `ARK_VISION_MODEL` 原始模型 ID 清洗派生（小写、非法字符转连字符）；真实模型 ID 与版本以训练营实际开通为准。
- 离线 mock 后端固定 `model = mock-deterministic-1.0`；该值仅表示确定性演示结果，不代表任何真实模型版本。

## 4. 真实返回示例（接口形态；模型 ID 以训练营开通为准）

```json
{
  "image_id": "t_007",
  "damage_types": ["污渍"],
  "severity": 1,
  "confidence": 0.92,
  "bbox": [[120, 88, 430, 512]],
  "model": "doubao-vision-pro-1.5",
  "raw_json": "{\"damage_types\":[\"污渍\"],\"severity\":1,\"confidence\":0.92,\"bbox\":[[0.24,0.17,0.86,0.78]]}",
  "error": null
}
```

降级示例（图片不可读，`error=E01`，`model` 回填尝试使用的模型 id）：

```json
{
  "image_id": "t_013",
  "damage_types": ["需人工"],
  "severity": 1,
  "confidence": 0.0,
  "bbox": [],
  "model": "doubao-vision-pro-1.5",
  "raw_json": "[E01] base64 解码失败：Incorrect padding",
  "error": "E01"
}
```

## 5. 建议并入 v1.1 的 changelog 条目

| 日期 | 提出人 | 模块 | 变更 | 状态 |
| --- | --- | --- | --- | --- |
| 2026-12-05 | 郭永亮（B2-5） | 感知 `image_result.model` | 新增 `model` 字段格式定义：`{vendor}-{model}-{version}`；附真实返回示例；mock 固定 `mock-deterministic-1.0` | 待并入 interface v1.1（何普欣） |

> 备注：E 的 `/chat` 返回值应透传 `image_result.model`，便于评测与埋点区分真实模型 / 离线演示结果；第 3 周失败归因按 `model` 区分识别来源。
