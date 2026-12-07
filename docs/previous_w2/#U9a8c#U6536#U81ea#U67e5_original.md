# 第二周 C1–C5 交付验收自查

**项目：多模态电商售后 GraphRAG 智能体｜模块：C 编排与工具层｜负责人：刘昕沅**  
依据：《第二周分工与交付清单》C2-1～C2-5（对应用户所称 C1–C5）；《接口契约 v1.0》；项目立项书；第一周刘、郭工程及徐部署交付清单；何普欣 `validate.py`。记录日期：2026-12-03（附件环境实跑）。

**总体结论：C2-1、C2-2、C2-4 的 C 侧本地/离线自测满足清单可验证部分；C2-3 已完成裁决实现和模拟三档验证，正式 D gold 对比验收尚未执行；C2-5 真实模块接入代码已准备，E 容器实跑未完成。** 不代替组长的 M2 验收或签字。

## 一、交付物与验收对照

| 编号 | 清单逐项要求 | 交付文件及实际证据 | 自查结论 |
|---|---|---|---|
| C2-1 | intent 三枚举；只写 intent/product_id；无法分类归其他；5 条不同 query 用例 | `orchestrator/nodes/intent_route.py`；`docs/interface_c_v1.1_proposal.md`；`test_week2.py` 六条正常/脏输入 + 两条空白测试 | 代码、自测通过；枚举提案待何普欣并入正式 v1.1 |
| C2-2 | 五字段 order_info；mock 可换真接口；查无订单 null+E03；A orders.csv 为源 | `nodes/order_query.py`、`tools/a_seed.py`；三笔订单字段测试、未知订单和不一致订单测试；`docs/interface_c_v1.1_proposal.md` | C 侧自测通过；W1 3 笔，W2 10 笔未提供；pay_time=null 待 D 会签 |
| C2-3 | 仅据图谱、订单与标签裁决；多标签按优先级；缺输入人工；三档与正式 gold_answer 一致 | `nodes/decide.py`、`nodes/a_decision.py`、`tools/a_rule_reader.py`；规则结论变更测试（同条件改图谱决定即改裁决）、缺证据/多标签回归；自测 12/12 | 三档模拟通过；真实阈值/超窗语义、D 的正式 gold 比对待复检 |
| C2-4 | 每次 5 行、seq 1..5、指定字段；JSONL；两次重放 digest 一致；至少 15 行 | `trace.py`、`replay.py`；`logs/trace_sample.jsonl` 实际 60 行，`logs/replay_results.json` 12 次×2；篡改、错误分支重放测试 | 离线结构及重放通过；真实 LangGraph/E 容器证据待补 |
| C2-5 | 图谱真查询、感知真节点；仅订单 mock；同 task_id 撤 mock 前后对比；E 容器跑 | `demo_e2e.py`、`compare_modes.py`、`service.py`、`docs/integration_log.md`；A/B W1 原始源码接入；before 基线；真实 CLI exit 2 | 实现已提交工程包；after 未运行，不能判通过 |

## 二、C2-1 路由专项样例

| 输入 query | 预期与测试实际 intent | product_id |
|---|---|---|
| 商品编号 P001，申请退换 | 售后退换 | P001 |
| P007 退款怎么申请 | 售后退换 | P007 |
| 请问商品 P005 的售后政策 | 售后咨询 | P005 |
| 你好，今天有什么活动 | 其他 | null |
| @@@?? 123 ### | 其他（error=null） | null |
| 订单号 O20261125002，保修咨询 | 售后咨询 | P005（仅身份映射） |

非空脏文本归其他，无错误；空/全空格依 v1.0 返回 E02。测试用 sentinel 保证原 query、decision、rule_ids 等字段未被改动。见 `test_c2_1_*`，实际输出 `logs/intent_examples.json`。

## 三、C2-2 订单专项样例

以 A W1 CSV、参考日 2026-11-28 实跑，五键 `order_id/product_id/pay_time/signed_days/status`，`pay_time` 原数据缺失时为 null。

| order_id | product_id | pay_time | signed_days | status |
|---|---|---|---:|---|
| O20261125001 | P001 | null | 6 | 已签收 |
| O20261125002 | P005 | null | 13 | 已签收 |
| O20261125003 | P007 | null | 3 | 已签收 |
| UNKNOWN（P001） | — | — | — | order_info=null，E03 |

另测订单和商品不一致返回 E03，签收天数非法或无唯一订单号不猜测。实际输出 `logs/order_examples.json`。第一周图谱种子 10 项校验全 PASS，仅验证原 3 笔，不宣称 A2-2 10 笔完成。

## 四、C2-3 三档裁决与输入约束

| C 自测示例 | A 规则/窗口 | 视觉模拟标签 | 自测预期及实际 |
|---|---|---|---|
| c_smoke_001 | R1 / 7 天，签收6天 | 裂痕 | 可退换 |
| c_smoke_005 | R2 / 15 天，签收13天 | 裂痕 | 需人工 |
| c_smoke_009 | R3 / 7 天，签收3天 | 污渍 | 不可退换 |

`--a-demo-policy` 为显式标签级演示假设，非正式规则裁决认证；默认严格模式保留人工。测试修改图谱 R1 的 decision 为不可退换，同订单/视觉改为不可退换，证明结论从证据读取；最高优先标签 `缺件 > 包装破损 > 裂痕 > 污渍 > 无明显破损`；缺输入或错误转人工；未命中标准保留有效 3 跳转人工，空结果 E02。规则证据记入 trace，reason 含规则编号、签收天数和窗口（证据可用时）。

正式任务 `eval/tasks.json` 与对应图片、A W2 数据和 B 缓存未提供。不能宣布与 gold_answer 一致。C 自测集采用 12 条标准 7 字段格式（图片为 W1 生成的 fixture），原 `validate.py` PASS，答案分布各4，12/12 裁决、路径、跳数仅为离线演示结果。

## 五、C2-4 轨迹与重放

JSONL 每调用 5 行，字段：task_id/node/seq/duration_ms/input_digest/output_digest/status，附 run_id/ts/error/skipped/tool_mode/version/tool_calls 和 SHA-256。日志写入真实节点时序，错误也有 5 行；`input_digest` 为节点执行前 State 的稳定摘要，`output_digest` 为字段增量，摘要删除 raw_json/buyer_id。工具真实入参与返回快照留 trace；重放不读原图、数据库或模型，使用同一节点函数与录制工具结果重新计算，逐节点比较摘要和状态；不比较不可重复的运行耗时、run_id、时间戳。可检测摘要篡改（非数字签名，不保证防恶意重写）。

实际 `logs/trace_sample.jsonl` 60 行，12 个 run，各 seq=1..5，`logs/replay_results.json` 12 个 run 各两次一致。可执行 `python replay.py --trace logs/trace_sample.jsonl --task-id c_smoke_001` 单任务复核。第一周轨迹在独立归档，不能用第二周重放格式校验。

## 六、验收证据摘要与复检

| 证据 | 本次实测 | 对应文件 |
|---|---|---|
| Python 回归与专项测试 | 111 passed, 3 skipped | logs/pytest_result.txt |
| A 种子检查 | 10 项通过 | logs/week2_seed_check.txt |
| validate.py | PASS，12 条，三档各4 | logs/validate_smoke.txt |
| C 自测跑批 | 12/12，60 行，离线诊断 | logs/c_smoke/summary.json |
| 重放 | 12/12，每次两轮 | logs/replay_results.json |
| before/after | before 实测，after=null | logs/compare_before/comparison.json |
| 真实链路 | exit 2，缺依赖 | logs/live_attempt.txt |

**正式复检责任与前置：** A 提供 W2 查询及十笔订单；B 提供正式视觉节点和 20 条真实标签缓存；D/F 提供正式 20 条任务、路径审核、规则条件/接口 v1.1 会签；E 提供主库 Compose 及可用 Neo4j、Ark 配置。C 在 E 容器执行同 task_id 前后对比及 `replay.py`，留真实 stdout/JSONL、差异 JSON；组长复核后方能填最终通过状态。`docs/integration_log.md` 给出更详细的缺项和复检证据要求，`README.md` 给出现场执行命令。

组长最终验收：待现场复检；签字：未填写。
