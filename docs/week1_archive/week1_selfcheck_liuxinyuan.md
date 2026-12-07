# 第一周个人自查表 · 1.0

负责人：刘昕沅｜C 编排与工具层｜2026-11-28｜提交前请本人确认

## 一、已完成

- **C-1**：五节点骨架、独立调用、异常处理及 Mermaid 流程图生成（`orchestrator/graph.py`、`orchestrator/nodes/`、`orchestrator/tests/`）。本人本机 Python 3.11.9 实测 84 passed、1 skipped、1 warning；节点筛选测试 39 passed，缺参测试 5 passed；Mock 工作流五节点全部 ok。真实 Neo4j 是唯一跳过项。需补齐实际截图及无业务硬编码核查后提交组长判定。
- **C-2**：15 字段 State、必填 task_id/query/intent，冻结契约测试通过（`orchestrator/state.py`、`docs/state_schema.md`）。本交付包静态字段名 15/15 一致；本人旧文档比对命令 FAIL，修正后本机复测待补。
- **C-3**：日志生成器、校验器与独立 Trace 已实现（`orchestrator/trace.py`、`orchestrator/generate_acceptance.py`、`orchestrator/check_trace.py`）。本机 3 次、15 行结构检查 PASS，尚未满足耗时条件。
- **C-4**：接入 A 原始 Schema、CSV、三条 Cypher 及规则属性读取适配；`a-seed` 实测可退换 R1/4 跳、不可退换 R3/4 跳，异常图片 E01/需人工。完整演示输出见 `docs/demo_run.md`，不等于真实 A/B 和 D gold 验收。

## 二、未完成

- C-2：本人本机重新执行字段文档比对；与 B 七字段、E `/health`、D/F 意图及订单结构核对。
- C-3：三次真实 LangGraph Mock 的耗时误差为 35.56%、81.82%、90.91%，均未满足严格小于 20%；需复测真实工具并在必要时修正计时边界。当前交付只有本机终端文本及历史离线 JSONL，须补本机原始 `logs/trace_sample.jsonl`、`logs/run_summary.json`。
- C-4：真实数据库尝试因 NEO4J_URI 缺失中断；B 实际视觉、D 两条正式任务和 gold_answer 尚未完成真实联调。
- X-1：本机 Git 曾显示 working tree clean，无法确认本人最终提交次数和短哈希；GitHub push 曾发生 TLS 证书名称校验失败，未提供之后成功记录。真实截图及已读确认截图未上传，仓库上传、提交记录及密钥检查需本人补证。

## 三、卡在等谁

- A 杨昊博：真实数据库图谱验证、文字 threshold 与超窗裁决语义确认。
- B 郭永亮：`vision/damage_detector.py`、依赖、真实模型配置及视觉输出。
- E 徐峻威：已灌数 Neo4j 运行环境、连接信息、`/health` 与 `/chat` 接入及时序联调。
- D/F 何普欣：两条正式评测任务、图片、gold_answer、参考日期、订单结构与演示假设会签。

## 四、下周风险

1. 视觉标签无法单独证明物理阈值和人为成因；未经会签不能将演示结论作为真实政策，可能影响正负例一致性。
2. 真实图谱与视觉工具联调、日志耗时口径及 C/E 超时和异常短路策略仍需确认；GitHub 上传及最终证据需补齐。

本表是依据已上传工程和本人终端记录整理的自查稿，并非组长验收结论。
