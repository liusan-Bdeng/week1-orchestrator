# 郭永亮（B 多模态感知）第二周自检表

- 日期：2026-12-05
- 角色：B 多模态感知（视觉识别、破损标签映射、降级、标签缓存、感知节点）
- 对应清单：《第二周分工与交付清单》B2-1 ～ B2-5、X2-1
- 自检口径：以仓库文件 + 本机可复跑脚本为准；口头说明不计入通过项。

## 一、验收要点逐条对照（清单 G10）

| 验收要点 | 结论 | 证据 / 复跑命令 |
| --- | --- | --- |
| G10① `image_understand` 单节点 invoke 输出 `image_result` 七字段，`damage_types` 只取 5 值枚举，无第六类 | 通过 | `python orchestrator/nodes/image_understand.py --image eval/images/t_009.jpg`；返回仅含 `image_result`；`cache.validate_result` 逐条校验标签 ∈ 枚举 ∪ {需人工}，非枚举被归一为“需人工” |
| G10② 坏图、超时、额度不足三场景均降级不抛异常，`error` 落 E01/E04，链路继续往下走 | 通过 | `python vision/fallback_demo.py` 回归坏图 E01、超时 E04、429 E04、非法 JSON E04 共 4 场景，exit 0；节点契约校验：返回仅含 `image_result`，不改写 `query/decision/rule_ids`；打印“链路未中断，编排可转需人工” |
| G10③ 缓存条数 = 20，跑批只读缓存不实时调模型；`model` 字段格式已在 v1.1 落文 | 部分通过（依赖上游） | 缓存 `vision/cache/labels.json` 共 20 条；`python vision/run_cache_demo.py` 全部命中缓存、`model_called=0`、exit 0；`model` 格式定义见 `docs/model_field_spec.md`（B2-5），**待何普欣并入接口契约 v1.1** |

## 二、清单分工内容完成情况（B2-1 ～ B2-5、X2-1）

| 编号 | 交付物 | 完成 | 落位 |
| --- | --- | --- | --- |
| B2-1 | 感知节点接入 LangGraph（state 入参出参，只写 `image_result`） | 完成 | `orchestrator/nodes/image_understand.py`、`vision/damage_detector.py` |
| B2-2 | base64 图片入参支持（与路径二选一，解码失败 E01 不进模型，七字段不变，附调用示例） | 完成 | `vision/damage_detector.py`（`image_b64` 入参）、`vision/examples_base64.py`、节点 `image_base64` 入参 |
| B2-3 | 批量预生成标签缓存（字段同 `image_result`，key=文件名；跑批/离线只读缓存；缺图标 missing） | 完成（演练数据） | `vision/cache.py`、`vision/build_cache.py`、`vision/cache/labels.json`、`vision/run_cache_demo.py` |
| B2-4 | 降级与异常回归（超时/429/非法 JSON + 坏图；降级仍七字段；脚本一次跑完 exit 0；文档写清判定条件与输出） | 完成 | `vision/fallback_demo.py`、`docs/fallback.md` |
| B2-5 | `model` 字段格式定义（供应商-模型名-版本 + 真实返回示例，并入 v1.1） | 文档完成，待并入 | `docs/model_field_spec.md`、`damage_detector.format_model_id` |
| X2-1 | 日报三行、3.11.9 容器口径、依赖锁定精确版本、自检表 | 完成 | `requirements.txt`、`vision/requirements.txt`、本表 |

### B2-1 节点契约说明

- 节点为纯 Python dict 契约，**不 import LangGraph**：`image_understand(state) -> {"image_result": ...}`，与 LangGraph 节点签名一致，C 层 `add_node("image_understand", image_understand)` 可直接接入；需注入缓存/后端时用 `make_node(cache=..., provider=...)` 工厂。
- 节点读取：`task_id / image_path / image_base64(或 image_b64) / use_cache`；只写：`image_result`。`query / decision / rule_ids / product_id / order_info` 等他人字段不读不写。
- state 字段名以 C2 `orchestrator/state.py` 与接口契约 v1.1 冻结为准；本节点字段取值与候选清单一致，冻结后如改名只需调整节点读取键。

## 三、未完成 / 待外部依赖（不臆造、不冒充完成）

1. **真实视觉模型识别未在本环境复现**：云主机未配置 `ARK_API_KEY`，当前结果来自离线 mock 后端；配 Key 后 `python vision/damage_detector.py --provider ark` / 节点 `provider="ark"` 可复跑，真实模型 ID 以训练营开通为准。
2. **缓存标签为离线演练数据**：`labels.json` 20 条由 `vision/testset` 20 张自建演示图按序映射生成（`source="mock-demo"`），`image_id` 已对齐 `t_001..t_020`；D2-1 评测图 `eval/images/t_001..t_020` 与 `eval/tasks.json` 交付后，须重跑 `python vision/build_cache.py --provider auto` 用真实识别结果覆盖。
3. **B2-5 model 格式待并入 v1.1**：规范与示例已备齐，等何普欣接收并写入 `docs/interface_v1.md` v1.1 与 changelog。
4. **枚举/标签会签仍是上周遗留**：5 枚举与严重度排序沿用第 1 周冻结口径；A-2 `standards.csv`、D-3 `gold_conditions` 会签字段名待对应成员落地后逐项核对。
5. **验收截图待验收机重跑替换**：本周留档为 `vision/cache/run_log.json` 与 `vision/fallback_logs/*.log`；第 1 周 PNG 截图为旧入口演示，验收会在验收机重跑后按 `<模块>_<内容>_<日期>.png` 替换。

## 四、卡在等谁

| 事项 | 等待对象 | 阻塞的交付 |
| --- | --- | --- |
| 评测图 `t_001..t_020` 与 `tasks.json`（7 字段标注） | 组长宋昭颖（D2-1） | 真实标签缓存、缓存与 gold_conditions 对齐 |
| 接口契约 v1.1：并入 `intent` 枚举、`order_info` 字段、`model` 格式 | 何普欣（D2-3） | 节点/返回字段名冻结、E `/chat` 透传 model |
| state 字段定义与 LangGraph 五节点接入 | 刘昕沅（C2-1/C2-5） | 节点并入正式编排图、轨迹字段对齐 |
| `standards.csv` 与标准路径口径 | 杨昊博（A2-1/A2-6） | 标签映射与检索条件会签复核 |

## 五、下周风险与准备（第 3 周）

1. 第 3 周牵头“**模态未融合**”归因：感知侧需提供 `image_result.error`、`damage_types`、`model` 与缓存命中来源，供区分“识别错误 / 标签未进入检索条件 / 模态未融合”。
2. 真实模型接入后复核：标签映射命中率、置信度分布、bbox 归一化；如模型输出新标签，先入映射表或兜底“需人工”，不新增第 6 类枚举。
3. 缓存与评测对齐：`tasks.json` 的 `image_path` 文件名须与缓存 key 逐字一致；缺图条目在 E 跑批汇总中显式标缺，不静默丢弃。
4. 回归基线：本周 `run_testset.py --no-mock-demo`、`examples_base64.py`、`build_cache.py`、`run_cache_demo.py`、`fallback_demo.py` 作为第 3 周改动的回归基线，改动后须全部 exit 0。

## 六、本机复跑记录（2026-12-05，云主机 Python 3.12，代码兼容 3.11）

| 命令 | 结果 |
| --- | --- |
| `python vision/build_cache.py --demo-from vision/testset` | exit 0；缓存 20 条，ok=20，missing=0，source=mock-demo |
| `python vision/run_cache_demo.py` | exit 0；total=20，all_from_cache=True，model_called=0 |
| `python vision/fallback_demo.py` | exit 0；E01 / E04×3 四场景 schema 与节点契约校验通过 |
| `python vision/examples_base64.py` | exit 0；路径 / 纯 base64 / Data URL 通路成功，非法 base64 收敛 E01 |
| `python vision/run_testset.py --no-mock-demo` | exit 0；第 1 周批处理回归未破坏 |
| `python orchestrator/nodes/image_understand.py --help` | 帮助正常；单节点 invoke 契约校验通过 |
| `python -m py_compile vision/*.py orchestrator/nodes/*.py` | 编译通过 |

## 七、日报三行样例（X2-①，群内同步格式）

- **今天完成**：`image_understand` 感知节点（只写 `image_result`）、base64 入参与 E01 降级、20 条标签缓存与只读跑批、四场景降级回归、`model` 字段格式规范。
- **明天要做**：配合 C 把节点接入五节点链路；评测图与 tasks.json 到位后重跑缓存；按 v1.1 冻结结果回填字段名。
- **卡在谁**：等组长 D2-1 评测图与标注；等何普欣并入 v1.1；等刘昕沅 state.py 冻结字段名。
