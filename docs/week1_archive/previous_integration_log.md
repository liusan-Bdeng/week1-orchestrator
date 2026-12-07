# C2-5 撤 mock 与联调记录

## 已接入的真实调用链

- A：W1 刘包所含三条实际 Cypher 原样保留，`Neo4jGraphTool` 通过官方 Neo4j driver 逐条参数化查询并交叉校验 q1/q2/q3；`a_rule_reader.py` 精确读取命中路径的 Rule/Window/Standard 属性。四字段原样透传，不调用 CSV 图谱模拟作为真实模式兜底。
- B：郭永亮 W1 压缩包中的 `vision/damage_detector.py` 原样保留（`docs/B_source_sha256.txt`），C 的 `load_recognizer` 强制 `provider='ark'`，不允许 B 的 auto 在没 Key 时回落 mock。B W1 `mock`/C mock 仅留在显式诊断或测试。正常 state.image_result 7 字段，错误映射 E01/E04。
- 订单：唯一允许保留的 mock，是 A CSV 订单事实适配。W1 3 笔订单保留，未替 A 伪造第二周 10 笔。
- E：`orchestrator.service.open_runtime`/`chat` 可供 E `/chat` 调用。E 实际主库和容器未提供，本包不自建另一套 Compose 作为验收环境。

## 本次实测记录（2026-12-03 附件运行环境）

| 项目 | 实测结果 | 证据 |
|---|---|---|
| C 五节点历史/专项单元测试 | 111 passed, 3 skipped | `logs/pytest_result.txt` |
| A W1 种子完整性 | 10/10 PASS（3 笔订单） | `logs/week2_seed_check.txt` |
| C 自测（A CSV+fixture 标签+离线 Python） | 12/12，60 行 | `logs/c_smoke/summary.json` |
| B 真封装适配测试 | 注入 HTTP 返回/异常，验证强制 Ark 和 E04；非真实模型请求 | `orchestrator/tests/test_week2.py` |
| 撤 mock 前基线 | 同一 task_id=c_real_001，B W1 mock + A W1 CSV，5 行 | `logs/compare_before/comparison.json`、`before.jsonl` |
| 撤 mock 后真实 CLI 尝试 | exit 2，缺 Neo4j 依赖；无真实 5 行 | `logs/live_attempt.txt` |
| E 容器联调 | 未执行；无 Docker、LangGraph/neo4j 驱动，pip 安装失败；无容器文件/模型凭据 | `logs/week2_dependency_install*.txt`、`logs/live_attempt.txt` |

## 同一任务前后对比（待 E 容器实跑）

| 字段 | Before 实际基线 | After | 差异 |
|---|---|---|---|
| task_id | c_real_001 | 同 task_id，待运行 | 待计算 |
| query | 订单号 O20261125001，商品编号 P001，申请退换 | 相同 | 待验证 |
| image_path | vision/samples/sample_crack.jpg | 相同 | 待验证 |
| reference date | 2026-11-28 | 相同（若换正式任务则两侧同一冻结日期） | 待验证 |
| engine | offline-diagnostic | LangGraph（目标，非已测） | 待验证 |
| 视觉 | B mock | B Ark | 待验证 |
| 图谱 | A CSV 模拟 | Neo4j A 查询 | 待验证 |
| 订单 | A CSV mock | 同一 CSV mock | 待验证 |
| 裁决、reason、rule_ids、hops、error | 详见实际 before JSON | 未运行 | 未产生 |
| trace/replay | before 5 行 | 待运行 5 行 | 待验证 |

已归档 before 使用标签级演示假设；正式对比脚本将以本次指定的同一开关设置重新产生 before/after（默认保守），不要把已归档的演示 before 与不同设置的 after 直接比较。

正式现场请执行 README 中 `compare_modes` 命令（不带 `--offline-before-only`），脚本会自动跑同输入两次、对比 State 字段、检查真实 source/model、五节点/错误和重放。`RUN_PASS_PENDING_E_F_CONFIRMATION` 也仅是脚本核验成功，必须在 E 容器现场记录/签字才能判正式 C2-5 通过。

## 规则口径与限制

A W1 `Standard.threshold` 是自然语言（如裂痕长度≥5mm 或影响显示），视觉 7 字段无法证实该条件或真实成因；A W1 亦没有独立的超窗/未命中裁决属性。默认保守人工；显式 `--a-demo-policy` 仅将已命中标准的标签级条件视为成立，读取图谱 Rule.decision，不硬编码品类、规则编号或破损类型与结论的映射。该假设未获 A/D/F 会签，不用于宣称正式 gold 全通过。A W2 如果增加机器可读条件，应据新接口修改 evaluator；不把立项书示例直接当数据库规则。

## 待复检清单

| 依赖 | 负责人 | 复检证据 |
|---|---|---|
| A2-1/2-2 查询与十笔订单 | 杨昊博 | W2 Cypher 现场运行、订单种子/参考日；A 的属性/路径核验 |
| B2-1/2-3/2-5 | 郭永亮 | 实际 Ark 识别七字段，20 条真实标签缓存、model 格式 |
| D2-1/D2-2/D2-3 | 宋昭颖、何普欣 | 20 条 tasks.json、图片、路径复核签字，接口 v1.1、规则证据/裁决会签 |
| E2-1/E2-4 | 徐峻威 | 主库与容器内命令输出，实际 `/chat` 响应、trace 与对比 JSON |
| C2-5/F2-1 | 刘昕沅、宋昭颖 | 同 task_id 撤 mock 前后差异，现场 5 行与重放证据 |
