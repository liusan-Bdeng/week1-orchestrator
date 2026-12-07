> **版本提示：** 本文件保留早期 E 对接说明。1.3 实际操作、A 路径与本机配置以 [LOCAL_DEBUG.md](LOCAL_DEBUG.md) 为准。

# E-4 正式种子导入与复验 · v0.1.0

第二周种子位于 `graph/week2/seed/`，共用现有 Schema。在 [README](../README.md) 的新目录流程中，`init-data` 在 Neo4j 健康后调用 `deploy/init_data.py --snapshot week2`。导入后应为 38 节点、33 关系。下面的无参数命令与 33/28 证据对应第一周配置。

从仓库根目录启动 Compose 后运行。第 1 条列出用法，第 2 条完成正常导入。需要重新灌数时用第 3 条，核对显示的节点数并手动输入 `RESET`。

```powershell
docker compose exec api python /app/deploy/init_data.py --help
docker compose exec api python /app/deploy/init_data.py
docker compose exec api python /app/deploy/init_data.py --reset
```

部署入口调用杨昊博的 `graph/seed/check_seed.py` 校验输入，应用 `graph/schema.cypher`，再复用 `graph/init_graph.py` 的 `load_seed`。API 只读挂载 `/app/graph`，Neo4j 只读挂载 `/seed`。`graph/logs/`、`deploy/logs/` 和 `docs/` 接收日志及报告。桌面两份 Schema 文件、A-4 脚本和 ZIP 的七个成员均已与仓库副本按 SHA-256 比对一致。

E-4 导入的种子使用 `EcommerceSeed` 标签标记归属。`--reset` 只统计和删除带该标签的节点。即使同库外部节点使用相同订单号，也会保留。若待删节点仍连接到外部数据，重置会失败并回滚。早期版本或 A-4 直接写入的无归属标签节点会保留。如果这类节点占用了商品、品类或规则的唯一业务键，脚本会返回 `1`。此时使用独立项目卷导入，并保留原卷。

## 2026-11-28 本机复验

| 核验项 | 结果 |
| --- | --- |
| 清库、启动、导入 | 在独立 Compose 项目实跑 `down -v`、`up -d --wait` 和正式灌数，镜像已缓存，全程 26.9 秒。 |
| 输入与落库 | A-2 校验 10/10 通过。5 品类、10 商品、3 规则、3 窗口、9 标准、3 订单，共 33 节点、28 关系。重复执行计数相同。 |
| 完整性 | 3 个唯一约束、2 个检索索引，孤立节点 0。3/3 条规则均关联窗口和标准。 |
| 真实订单 | `O20261125001 → P001 → C_MOBILE → R1`，窗口 7 天。由 R1 的 `HasStandard` 分支查到裂痕阈值 `长度≥5mm 或影响显示`。 |
| 重置与故障 | 输入 `NO` 取消，退出 1。确认 `RESET` 后退出 0，仍为 33 节点、28 关系，额外创建的外部 Product 保留 1 个。缺文件退出 1，无法连接数据库退出 2。 |

**重置范围回归复测。** 同订单号的外部订单和外部商品在导入、重复导入及确认重置后均保留，项目仍为 33 节点、28 关系。外部关系阻止删除并触发事务回滚。无标签历史商品占用唯一键时返回 `1`，保留原节点。连接失败仍返回 `2`。

可用 `docker compose exec api python /app/graph/init_graph.py --verify-only` 刷新[完整性报告](graph_report.md)。E-4 导入日志写在 `deploy/logs/init_data.log`。在 Neo4j Browser 中复核订单的两条规则分支可执行以下查询。

```cypher
MATCH (o:Order {order_id:'O20261125001'})-[:RefersTo]->(p:Product)
      -[:BelongsTo]->(c:Category)-[:AppliesTo]->(r:Rule)-[:HasWindow]->(w:Window)
MATCH (r)-[:HasStandard]->(s:Standard {damage_type:'裂痕'})
RETURN o.order_id, p.product_id, c.category_id, r.rule_id, w.days, s.threshold
```
