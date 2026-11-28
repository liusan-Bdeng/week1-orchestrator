# 第1周个人自查表

负责人：刘昕沅

角色：C — 编排与工具层

## 一、已完成

- C-1：完成 LangGraph 五节点骨架，已进行本地 pytest 回归测试。
  - 文件：orchestrator/graph.py、orchestrator/nodes/、orchestrator/tests/
- C-2：完成 interface_v1 的15字段 State 适配。
  - 文件：orchestrator/state.py、docs/state_schema.md
- C-3：完成独立 Trace 轨迹机制及校验脚本。
  - 文件：orchestrator/trace.py、orchestrator/check_trace.py
- C-4：完成 A 图谱工具及种子数据适配，提供端到端运行入口。
  - 文件：orchestrator/demo_e2e.py、docs/demo_run.md

## 二、未完成

- 补录 C-3 的实际15行日志检查及耗时验收结果。
- 完成真实 Neo4j 与 B 视觉接口的端到端联调。
- 完成两组正式案例与 D 的 gold_answer 对比。

## 三、卡在等谁

- 杨昊博、徐峻威：真实 Neo4j 环境及连接信息。
- 郭永亮：真实视觉识别代码和运行配置。
- 何普欣：正式评测案例、对应图片及裁决条件确认。

## 四、下周风险

- A 的自然语言破损标准无法完全由 B 的现有视觉字段证明，需统一裁决条件。
- C 与 E 的 API 调用入口、超时时间及异常处理时序仍需联调确认。