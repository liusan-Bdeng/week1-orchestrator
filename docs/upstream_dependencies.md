# C 第一周上游依赖 — 收到 A 后更新

| 负责人 | 交付状态 | 文件 / 待确认事项 |
|---|---|---|
| A 杨昊博 | 已取得并接入 | graph/schema.cypher、neo4j_schema.md、seed 六份CSV（含可选订单）、check_seed.py、init_graph.py、三条 q_rule Cypher 和 query_notes.md；C 新增只读详情查询。需 A 确认真实运行及文字 threshold、超窗、多候选语义 |
| B 郭永亮 | 待取得 | vision/damage_detector.py、vision/requirements.txt、vision/.env.example、vision/samples/、docs/damage_label_map.md、docs/fallback.md；B 真实 recognize 与 30秒超时重试实现 |
| D/F 何普欣 | 部分取得 | interface_v1 已有；待正式 common/error_codes.py、interface_changelog.md、eval/tasks.json、eval/schema.json、两组固定样本及图片、gold_answer/path/hops/conditions、订单和参考日；会签 order_info、标签级演示假设、文字标准及短路口径 |
| E 徐峻威 | 待取得/可自行启动专用库 | deploy/docker-compose.yml、deploy/.env.example、deploy_guide.md 或实际授权 Neo4j 连接；确认 A 数据已灌；E 服务入口/health 后续对齐 |

C-1/C-2/C-3 可以先 Mock；C-4 必须真实 A/B 及 D gold 对齐。A-4 自己的报告、截图是 A 验收证据，C 不重复提交或冒充。A 的图谱文件已集成，当前不是缺三条 Cypher，而是缺真实运行环境、B/D 及裁决口径。详细见 a_integration.md。
