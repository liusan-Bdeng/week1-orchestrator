# 多模态电商售后 GraphRAG · W2 编排与工具层（C2-1～C2-5）

刘昕沅 C 模块 · 第二周交付工程（基于 W1 1.1 原工程升级）

**交付状态：代码和离线自测已完成；C2-3 正式 gold 对比及 C2-5 E 容器内 A/B 真实联调待复检。** 不能将本包的离线样例作为 M2 全组通过证据。`docs/week2_acceptance/验收自查.md` 逐项对照第二周清单，`docs/interface_c_v1.1_proposal.md` 是提交给何普欣的 C 侧字段定义，未替代冻结的 `docs/interface_v1.md`，未代签。

## 1. 工程入口

| 入口 | 用途 |
|---|---|
| `orchestrator/nodes/intent_route.py`、`order_query.py`、`decide.py` | C2-1～C2-3，公开节点 `f(state, *, tools=None) -> state` |
| `orchestrator/graph.py` | 真正 LangGraph 五节点（显式注入工具）；`offline_invoke` 仅诊断及重放 |
| `orchestrator/trace.py`、`replay.py` | C2-4 轨迹、校验与重放 |
| `orchestrator/demo_e2e.py`、`compare_modes.py`、`service.py` | C2-5 真 A/B 单条 CLI、撤 mock 对比、E 的 `/chat` 接入 |
| `orchestrator/evaluate.py` | 正式任务校验、逐条 gold 对比、批量轨迹与重放；正式批量使用 B 缓存 |
| `eval/validate.py` | 何普欣上传原脚本，保持不变 |
| `eval/c_smoke_tasks.json` | C 自测专用 12 条，**不是正式 eval/tasks.json** |
| `graph/`、`vision/damage_detector.py` | 上传包中的 A 第一周查询/种子及 B 第一周实际封装，保留来源哈希；待上游 W2 替换 |
| `logs/` | 本次真实执行的离线日志、依赖/真实 CLI 失败记录；`week1_archive/` 为旧证据 |

链路：`image_understand → intent_route → graph_retrieve → order_query → decide`。异常仍记录 5 行，保留首次错误，未执行外部工具的节点标记 `skipped`。正式 State 15 字段，`hops=0` 仅空路径，正常为 3 或 4。决策始终来自图谱证据或降级人工，不从 D 的 gold 读取决策。

## 2. 本地自测（无 API Key / Neo4j 也能验证）

在仓库根目录执行。团队运行环境为 Python 3.11.9；本次附件环境 Python 3.13.5 缺 LangGraph、Neo4j、Docker 且依赖安装失败，所以已实际执行的仅离线诊断与单元测试。

```bash
python -m pip install -r requirements.txt
python -m pytest -q orchestrator/tests
python eval/validate.py --file eval/c_smoke_tasks.json
python -m orchestrator.evaluate --smoke --offline-diagnostic --tasks eval/c_smoke_tasks.json --as-of 2026-11-28 --a-demo-policy --out logs/c_smoke_rerun
python replay.py --trace logs/c_smoke_rerun/trace_sample.jsonl
python replay.py --trace logs/trace_sample.jsonl --task-id c_smoke_001
```

本次：111 项测试通过、3 项跳过（两项真实 LangGraph、一项真实 Neo4j）；C 自测 12 条（每档 4 条），答案/跳数/路径均 12/12，60 行轨迹，12 次原始调用各重放两次摘要一致。自测采用 W1 A CSV 和 fixture 视觉标签，显式开启未会签的标签级演示规则，结果不可替代正式 20 条评测。

如需在已装 LangGraph 的环境用同样测试数据验证真正图编排，将上面 `evaluate` 命令中的 `--offline-diagnostic` 去掉；依然是显式模拟诊断，不是正式 A/B 联调。

## 3. 正式 E 容器内联调（C2-5）

1. 将本包 C 代码按原相对路径合入 E 主库，不覆盖 E 自己的 `api/`、`deploy/`；A/B 第二周版本到位后，用其正式 `graph/queries`、`graph/seed/orders.csv`（10 笔）、`vision/damage_detector.py` 替换对应 W1 快照。更新 E 容器的 Python 依赖，复用 E 的 Compose 和初始化流程。
2. 由 E 配置根 `.env` / Compose 环境变量（见 `.env.example`）：`NEO4J_URI=bolt://neo4j:7687`、`NEO4J_USER`、`NEO4J_PASSWORD`、`NEO4J_DATABASE`、`ARK_API_KEY`、`ARK_VISION_MODEL`、`ORDER_AS_OF`。真实密钥不得提交。`ORDER_AS_OF` 与 D 标注参考日一致。本包 W1 自测使用 2026-11-28，不是正式评测日。
3. 确认 Neo4j 已灌数、容器工作目录为主库根目录，Compose 的 API 服务名按 E 实际配置（下面采用清单中的 `api`）。**不能改用本机验收。**

```bash
docker compose -f deploy/docker-compose.yml up -d --build
docker compose -f deploy/docker-compose.yml exec -T api python -m orchestrator.demo_e2e --mode real --task-id c_real_001 --query "订单号 O20261125001，商品编号 P001，申请退换" --image vision/samples/sample_crack.jpg --as-of 2026-11-28 --trace logs/live/trace.jsonl
docker compose -f deploy/docker-compose.yml exec -T api python -m orchestrator.compare_modes --task-id c_real_001 --query "订单号 O20261125001，商品编号 P001，申请退换" --image vision/samples/sample_crack.jpg --as-of 2026-11-28 --out logs/compare_live
docker compose -f deploy/docker-compose.yml exec -T api python replay.py --trace logs/live/trace.jsonl
```

上述样例使用上传 B 的 W1 真实图片、A W1 订单 ID 和参考日期，仅用于接通接口；替换成组长确认的同一真实任务 ID、文本、图片、参考日期。真实模式强制 B `provider='ark'`，不能自动退回 mock；实际 Neo4j 三条 Cypher + 精确规则详情读取；订单仅 CSV mock。`compare_modes` 的 before 是显式模拟基线，after 必须为真实模块，输出逐字段差异、两套 trace、检查状态。`logs/compare_before/` 已留存模拟基线，after 未运行，未填写虚假差异。

容器内正式 20 条批跑（D/F 确认标注、B 提供真实缓存后）：

```bash
docker compose -f deploy/docker-compose.yml exec -T api python eval/validate.py
docker compose -f deploy/docker-compose.yml exec -T api python -m orchestrator.evaluate --tasks eval/tasks.json --cache vision/cache/labels.json --as-of YYYY-MM-DD --out logs/live_eval
```

用 D 实际冻结日期替换占位。正式批跑只读 B 缓存，不实时调用模型；图谱仍使用 Neo4j。`--a-demo-policy` 仅在 A/D/F 明确会签标签级匹配假设后才可用于正式跑批；默认保守，不对文字标准或未定义超窗结论做无依据推断。详见 `docs/integration_log.md`。

## 4. E 的调用边界

`orchestrator.service.open_runtime` 放到 E FastAPI lifespan 中，关闭时释放 driver；`chat(app, task_id=..., query=..., image_path=...)` 返回 `decision/rule_ids/hops/reasoning/error/run_id/trace`，E 复用 trace `duration_ms` 埋点。base64 校验、临时图片保存、请求体、HTTP 状态由 E 实现，C 不另造 `/chat`。示例见 `docs/e_integration.md`。

## 5. 需要确认的输入

A2-2 的 10 笔订单、A2-1 W2 查询、B2-1 正式节点/B2-3 缓存、D 的 20 条正式任务、何普欣 v1.1 会签版、E 的主库 Compose 未随附件提供。第一周 CSV 无 `pay_time`，本包严格输出五键并以 `null` 表示缺值；参考日显式传入，未臆造数据。A 图谱规则证据暂留 trace，不新增第 16 个 State 字段。规则文字阈值的机器可判定语义、超窗结论和 A2-1 `signed_days` 参数时序需 A/D/F 确认。
