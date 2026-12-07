# 接口契约文档 v1.1

> **版本**：v1.1　|　**初版**：v1.0（2026-11-28）　|　**本次修订**：2026-12-04　|　**维护人**：何普欣（D）
> **状态**：v1.1 定稿。原 §8 三项待会签（`intent` / `order_info` / `model`）已并入正文；v1.1 新增可选字段 `rule_evidence`（第 16 字段）。待五方签字后生效。
> **v1.0 → v1.1 性质**：加功能、原 15 字段一个不改，下游代码不改也能跑（新增字段缺省 `null`）。
>
> 本文是各模块之间**唯一**的接口依据。字段名、类型、枚举值以本文为准，代码与本文不一致的，改代码。

---

## 1. 适用范围

覆盖链路：图片 → 视觉识别 → 意图路由 → 图谱检索 → 订单查询 → 裁决。

对应模块与负责人：

| 代号 | 模块 | 负责人 | 本周交付 |
|---|---|---|---|
| A | 图谱与数据工程 | 杨昊博 | A-1~A-4 |
| B | 多模态感知 | 郭永亮 | B-1~B-4 |
| C | 编排与工具层 | 刘昕沅 | C-1~C-4 |
| E | 部署与可观测性 | 徐峻威 | E-1~E-4 |
| D+F | 评测与集成 | 何普欣 | D-1~D-4 |

---

## 2. 全局约定

1. **命名**：全部 `snake_case`，禁止 camelCase、禁止中文键名。
2. **空值**：用 `null`（JSON）/ `None`（Python），禁止用 `""` 或 `-1` 表示“没有”。
3. **枚举**：一律用中文原值，**逐字**匹配，不加空格、不加引号、不写别称。
   - `decision` ∈ `可退换` / `不可退换` / `需人工`（3 值）
   - `damage_types` 元素 ∈ `裂痕` / `污渍` / `缺件` / `包装破损` / `无明显破损`（5 值）
4. **错误**：任何模块失败都**不抛异常给上游**，统一写 `state["error"] = E0x`，错误码只能来自 `common/error_codes.py`。
5. **时间**：`ts` 用 ISO 8601（`2026-11-29T20:15:30+08:00`）；耗时用整数毫秒。
6. **幂等**：同一输入重复调用，输出必须一致（列表按 `rule_id` 排序）。

---

## 3. state 字段定义表（C-2 契约，16 字段；v1.1 新增 `rule_evidence`）

| 字段名 | 类型 | 必填 | 默认值 | 写入方 | 说明 |
|---|---|---|---|---|---|
| `task_id` | string | 是 | 无 | C | 一次调用的唯一标识，评测集里唯一 |
| `query` | string | 是 | 无 | C | 用户原始诉求文本，**不改写、不截断** |
| `image_path` | string \| null | 否 | null | C | 图片绝对或相对路径 |
| `image_result` | object \| null | 否 | null | B | 见 §4.6，7 字段结构 |
| `intent` | string | 是 | 无 | C | 意图标签，三值枚举见 §8.3 |
| `category_id` | string \| null | 否 | null | A | 品类 ID，如 `C_MOBILE` |
| `product_id` | string \| null | 否 | null | A | 商品 ID，如 `P001` |
| `path_nodes` | array\<string\> | 否 | `[]` | A | 路径节点序列，如 `["Product:P001","Category:C_MOBILE","Rule:R1","Window:W_R1"]` |
| `path_rels` | array\<string\> | 否 | `[]` | A | 路径关系序列，长度比 `path_nodes` 少 1 |
| `hops` | int | 否 | 0 | A | 跳数，**只允许 3 或 4**；口径见 §3.1 |
| `rule_ids` | array\<string\> | 否 | `[]` | A | 命中的规则 ID，按 `rule_id` 升序 |
| `rule_evidence` | object \| null | 否 | null | A | **v1.1 新增**。规则证据（是否非人为、判定阈值），结构见 §8.1；为 null 时 `decide` 一律转 `需人工` |
| `order_info` | object \| null | 否 | null | C | 订单事实，5 字段结构见 §8.2 |
| `decision` | string \| null | 否 | null | C | `可退换` / `不可退换` / `需人工` |
| `reason` | string \| null | 否 | null | C | 裁决理由，需含命中的 rule_id 与窗口天数 |
| `error` | string \| null | 否 | null | 任意 | 错误码 `E01`~`E04`，正常时为 null |

### 3.1 跳数口径（一致性验收第 3 项）

| 路径 | hops |
|---|---|
| 商品 → 品类 → 规则 → 时间窗口 | **3** |
| 商品 → 品类 → 规则 → 破损标准 | **3** |
| 商品 → 品类 → 规则 → 窗口 → 破损标准 | **4** |

- 节点数 = hops + 1；`path_rels` 长度 = hops。
- `gold_hops`（评测集）必须等于查询实际返回的 `hops`，三处（A-3 查询、C-2 字段、D-3 标注）口径一致。

---

## 4. 五个节点函数签名

统一形态：`f(state: State) -> State`，**入参出参都是 state 字典**，只写自己负责的字段，不改别人的字段，可单独 `invoke`。

### 4.1 `image_understand`

```python
def image_understand(state: dict) -> dict:
    """视觉理解节点：读 image_path，调用 recognize()，把结果写进 image_result。"""
```

| 项 | 内容 |
|---|---|
| 入参 | `image_path`（必填，缺失→`E01`） |
| 出参 | 写入 `image_result`（7 字段，见 §4.6） |
| 异常 | 不抛异常；失败写 `error = E01`（图不可读）/ `E04`（模型超时） |
| 约束 | 不写 `intent`、`decision`；不改 `query` |

### 4.2 `intent_route`

```python
def intent_route(state: dict) -> dict:
    """意图路由节点：把 query（+ image_result）归到售后意图，写 intent 与 product_id 候选。"""
```

| 项 | 内容 |
|---|---|
| 入参 | `query`（必填）、`image_result`（可选） |
| 出参 | 写入 `intent`；如能解析出商品则写 `product_id` |
| 异常 | 无法归类时 `intent = "其他"`，不报错；`query` 为空写 `E02` |
| 约束 | **不得写 `decision`、`rule_ids`** |

### 4.3 `graph_retrieve`

```python
def graph_retrieve(state: dict) -> dict:
    """图谱检索节点：按 product_id 调 A-3 的 Cypher，写回四字段。"""
```

| 项 | 内容 |
|---|---|
| 入参 | `product_id`（必填，缺失→`E02`） |
| 出参 | 写入 `path_nodes` / `path_rels` / `hops` / `rule_ids` / `rule_evidence`，并回填 `category_id` |
| 异常 | 查不到规则→`error = E02`，四字段给空值（`[]`、`0`），**不得报 500** |
| 约束 | 返回结构**原样透传** A-3，不加多余嵌套；字段名逐字一致 |

### 4.4 `order_query`

```python
def order_query(state: dict) -> dict:
    """订单查询节点：按 product_id / order_id 查订单事实，写 order_info。"""
```

| 项 | 内容 |
|---|---|
| 入参 | `product_id`（必填） |
| 出参 | 写入 `order_info` |
| 异常 | 查不到→`error = E03`，`order_info = null` |
| 约束 | 本周可用 mock，但返回结构须与真接口一致 |

### 4.5 `decide`

```python
def decide(state: dict) -> dict:
    """裁决节点：依据图谱规则 + 订单事实给 decision 与 reason。"""
```

| 项 | 内容 |
|---|---|
| 入参 | `rule_ids` / `hops` / `order_info` / `image_result.damage_types`（缺任一→`需人工`） |
| 出参 | 写入 `decision`（3 值）、`reason` |
| 异常 | 规则缺失→`E02`；订单缺失→`E03`；模型超时→`E04` |
| 约束 | **业务判断只能来自图谱规则，禁止在代码里写「含破损就不可退」这类硬编码**；多标签冲突取最严重（`缺件 > 包装破损 > 裂痕 > 污渍 > 无明显破损`） |

### 4.6 外部依赖 `recognize`（B-1，被 4.1 调用）

```python
def recognize(image_path: str) -> dict:
    """视觉识别：返回固定 7 字段。超时 30s、失败重试 1 次，异常不外抛。"""
```

| 字段 | 类型 | 说明 |
|---|---|---|
| `image_id` | string | 图片标识（建议用文件名去扩展名） |
| `damage_types` | array\<string\> | 元素取自 5 值枚举；无破损给 `["无明显破损"]` |
| `severity` | int | 严重度 1~3，**不是 0~100** |
| `confidence` | float | 0~1 浮点，**不是百分数** |
| `bbox` | array | `[[x1,y1,x2,y2], ...]`，像素坐标 |
| `model` | string | `供应商-模型名-版本`，如 `doubao-vision-1.5`（v1.1 定稿，见 §8.4） |
| `raw_json` | string | 原始响应字符串（未解析），便于回溯 |
| `error` | string \| null | 失败时给错误码，其余字段按上表给默认值 |

---

### 4.7 外部接口字段（A-3 图谱返回 / E-3 健康检查）

**A-3 `graph_retrieve` 内部查询返回**（对应 §3 的 4 个字段，字段名逐字固定，禁止自造 `path` / `relations`）：

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `path_nodes` | array\<string\> | 是 | 节点序列，写不出结果时给 `[]` |
| `path_rels` | array\<string\> | 是 | 关系序列，长度 = `path_nodes` 长度 - 1 |
| `hops` | int | 是 | 3 或 4；查不到时给 `0`，不得给 null |
| `rule_ids` | array\<string\> | 是 | 按 `rule_id` 升序；查不到时给 `[]` |

**E-3 `GET /health` 返回**（4 字段，全部顶层，不加嵌套）：

| 字段 | 类型 | 必填 | 取值 | 说明 |
|---|---|---|---|---|
| `status` | string | 是 | `ok` / `degraded` | 依赖异常时 `degraded`，**HTTP 仍返回 200** |
| `neo4j` | string | 是 | `connected` / `disconnected` | 探活超时 2s |
| `version` | string | 是 | git 短哈希 或 `0.1.0` | 与镜像标签一致 |
| `ts` | string | 是 | ISO 8601 | 服务端当前时间，含时区 |

**E-3 `GET /version`**：返回 `{"version": "<同上>"}`。

> 对齐要求：`status` 只有 2 值、`neo4j` 只有 2 值，**不得改名**（如 `state` / `db`）；
> 停库时 `/health` 必须仍是 200，不得 500 或挂住。

---

## 5. 错误码表

常量来源：`common/error_codes.py`（全员 `import`，禁止手写字符串）。

| 码 | 名称 | 触发条件 | 产生模块 | 用户可见话术 |
|---|---|---|---|---|
| `E01` | 图片不可读 | 路径不存在 / 格式不支持 / 文件损坏 / 解码失败 | B（也可由 C 校验入参时给） | 图片没能读取成功，请重新上传一张清晰的商品图。 |
| `E02` | 无匹配规则 | 按 `product_id`/`category_id` 在图中查不到任何规则；或缺 `product_id` | A（查询空结果）、C（入参缺失） | 这件商品暂时没有匹配到售后规则，请补充品类或联系人工客服。 |
| `E03` | 订单缺失 | 订单号/商品在订单侧查不到 | C | 没有查到这笔订单，请确认订单号后再试。 |
| `E04` | 模型超时 | 视觉或模型调用单次 > 30s，重试 1 次后仍失败（含 429 额度不足降级） | B、E | 识别服务响应超时，已为你转人工处理。 |

**约定**：`error` 非空时，`decision` 一律为 `需人工`，不得给 `可退换`/`不可退换`。

---

## 6. 时序图

```mermaid
sequenceDiagram
    autonumber
    participant U as 用户/CLI
    participant C as C 编排层
    participant B as B 感知层
    participant A as A 图谱层
    participant O as 订单系统
    participant D as D 评测

    U->>C: query + image_path
    C->>C: 生成 task_id，初始化 state
    C->>B: image_understand(state)
    B->>B: recognize(image_path) 超时30s/重试1次
    alt 识别失败
        B-->>C: state.error = E01 / E04
        C->>C: decision = 需人工
    else 识别成功
        B-->>C: state.image_result（7字段）
        C->>C: intent_route(state) → intent
        C->>A: graph_retrieve(state, product_id)
        A-->>C: path_nodes/path_rels/hops/rule_ids
        alt 无规则
            A-->>C: state.error = E02
            C->>C: decision = 需人工
        else 命中规则
            C->>O: order_query(state)
            O-->>C: order_info（或 E03）
            C->>C: decide(state) → decision/reason
        end
    end
    C-->>U: 裁决结果 + reason + rule_ids + hops
    C->>D: trace.jsonl（每节点一行，seq 1..5）
```

---

## 7. 与各模块交付的对应关系

| 本文内容 | 对齐对象 | 验收方式 |
|---|---|---|
| §3 state 16 字段 | C-2 `docs/state_schema.md` + `orchestrator/state.py` | 逐行对表，不多不少 |
| §3.1 跳数口径 | A-3 `q_rule_1..3.cypher` 实际返回 | Browser 跑查询记录实际 hops |
| §4.6 recognize 7 字段 | B-1 `vision/damage_detector.py` | 打印返回 dict 逐个核类型 |
| §5 错误码 | 各模块代码常量 | `grep -r "E01"` 能查到 import |
| §4.5 decide 约束 | C-1 五节点 + C-4 demo | 检查无业务硬编码 |
| §6 时序 | E-3 `/health` 与 `/chat` 链路 | 现场跑 `demo_e2e.py` |

---

## 8. v1.1 定稿项（原 §8 三项待会签，已并入正文）

| 项 | 提出人 | 提出日期 | 定稿结论 | 影响模块 |
|---|---|---|---|---|
| `intent` 枚举 | 刘昕沅（C2-1） | 2026-12-02 | `售后退换` / `售后咨询` / `其他`，三值逐字 | C |
| `order_info` 字段 | 刘昕沅（C2-2） | 2026-12-02 | 5 字段，见 §8.2 | C、A |
| `model` 字段格式 | 郭永亮（B2-5） | 2026-12-02 | `供应商-模型名-版本`，见 §8.4 | B、E |
| `rule_evidence` | 杨昊博（A 侧反馈） | 2026-12-01 | 新增第 16 字段，见 §8.1 | A、C、D |

### 8.1 `rule_evidence`（v1.1 新增，可选字段，A 写入）

| 子字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `standard_id` | string | 是 | 命中的标准节点 ID，如 `S_R1_crack` |
| `damage_type` | string | 是 | 5 值枚举之一，逐字 |
| `is_non_human` | bool | 是 | 是否属非人为，取自 Standard 节点 |
| `threshold` | string | 是 | 判定阈值原文，如 `长度≥5mm 或影响显示` |

- 由 `graph_retrieve` 在返回四字段时顺带回填；**不进 `path_nodes` / `path_rels`，不影响 `hops`**。
- 多条标准命中时按 `rule_id`、`damage_type` 排序取第一条。
- 查不到标准（如破损类型未被规则覆盖）→ 整体 `null`；`null` 时 `decide` **一律给 `需人工`**，禁止仅凭 `rule_ids` 推断“人为破损不该退换”。

### 8.2 `order_info`（5 字段，C 写入；本周可为 mock，结构须与真接口一致）

| 子字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `order_id` | string | 是 | 订单号，如 `O20261125001` |
| `product_id` | string | 是 | 指向商品，如 `P001` |
| `pay_time` | string | 是 | ISO 8601，含时区 |
| `signed_days` | int | 是 | **签收至今天数**（整数，≥0），由订单侧算好写入；`decide` 用它对比窗口天数 |
| `status` | string | 是 | 订单状态，如 `已签收` |

- 查不到订单 → `order_info = null` 且 `error = E03`，不抛异常、不 500。

### 8.3 `intent` 枚举

`售后退换` / `售后咨询` / `其他`。无法归类的 query 归 `其他`，不报错。

### 8.4 `model` 字段格式

`供应商-模型名-版本`，示例 `doubao-vision-1.5`；不得只写模型名，不得写内部部署编号。

---

## 9. v1.1 已读与签字确认（五人）

| 成员 | 模块 | 已读 v1.1 | 签字日期 | 截图路径 |
|---|---|---|---|---|
| 杨昊博 | A 图谱与数据工程 | ☐ | | `docs/week2_acceptance/read_v11_yanghaobo.png` |
| 郭永亮 | B 多模态感知 | ☐ | | `docs/week2_acceptance/read_v11_guoyongliang.png` |
| 刘昕沅 | C 编排与工具层 | ☐ | | `docs/week2_acceptance/read_v11_liuxinyuan.png` |
| 徐峻威 | E 部署与可观测性 | ☐ | | `docs/week2_acceptance/read_v11_xujunwei.png` |
| 宋昭颖 | D+F 组长 | ☐ | | `docs/week2_acceptance/read_v11_songzhaoying.png` |