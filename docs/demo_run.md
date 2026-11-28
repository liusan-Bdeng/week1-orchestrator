# C-4 运行及联调说明 — A 接入版

运行命令、四种模式、Neo4j 初始化和真实验证见根 README。三条 A 查询文件及真实 Schema 已就位；规则详情读取不再要求外部 reader。当前仍未收到 B 的实际代码、D 的固定评测任务或可用数据库连接。不要用旧 P_MOCK_01 运行 A 模式。

## 实测记录与正式验收

当前 `logs/a_seed_diagnostic/demo_outputs.txt` 记录三笔 A 订单的离线 CSV 演示；`logs/a_seed_diagnostic/trace_sample.jsonl` 为15行离线实测。正负例需显式 --a-demo-policy（未会签的标签级假设）。这不是 C-4 实际 A/B 联调。保留之前 `logs/offline_diagnostic/` 为历史 C Mock 记录。

真实 C-4 需在 Neo4j 已灌 A 数据、B 模块可调用、D 提供两条正式任务及参考日期后运行。以下参数占位需替换，不能把 gold 传入 State。

```powershell
python -m orchestrator.demo_e2e --mode real --as-of "D确认参考日期" --image "D图片路径" --query "D原始query" --task-id "D任务ID" --trace logs/real_trace.jsonl
```

如需额外订单，`--orders 路径.csv` 必须使用 A 表头 order_id,product_id,signed_date,buyer_id,status。真实 B 的 `recognize` 默认 `vision.damage_detector:recognize`，可配置 `--recognizer module:function`。默认规则详情读取器 `orchestrator.tools.a_rule_reader:read_rule_details`。D/F 必须确认正式裁决条件；演示开关不应自动加入正式验收命令。

正式验收补录：两条 D task_id/query/image_path/gold_answer 与实际 decision/rule_ids/hops/reason/error、真实节点日志、gold 比对结论；异常图片 E01 记录；Neo4j 查询验证、耗时检查与 Mermaid 图。未完成项及临时策略见 a_integration.md。
