# A2-5 容器内初始化说明（给 E 对接）

## 1. 交付内容

| 文件 | 作用 |
| --- | --- |
| `graph/init_graph.py` | 适配版：默认 `bolt://neo4j:7687`、`--wait` 轮询、`--reset` 幂等、口令只读 `.env`/环境变量 |
| `graph/requirements.txt` | 锁定 `neo4j==5.28.8`、`python-dotenv==1.2.4` |
| `graph/docker-entrypoint.sh` | 容器 entrypoint：等库 → 建 schema → 灌数 → 校验 → 报告 |
| `deploy/init_data.py` | E 的 compose 直接调用的入口（转交 `graph/init_graph.py`，退出码一致） |
| `deploy/docker-compose.a2.yml` | 最小可跑示例：neo4j healthcheck + init-data 一次性服务 |

## 2. 三条命令

```bash
cd deploy
cp ../.env .env               # 用仓库根的 .env（含演示口令）
docker compose -f docker-compose.a2.yml up -d
docker compose -f docker-compose.a2.yml logs -f init-data
```

`init-data` 的日志应出现：

```
灌入 categories.csv  5 行
灌入 products.csv   10 行
灌入 rules.csv       3 行
灌入 windows.csv     3 行
灌入 standards.csv   7 行
灌入 orders.csv     10 行（含时区 pay_time）
节点计数：{'Product': 10, 'Category': 5, 'Rule': 3, 'Window': 3, 'Standard': 7, 'Order': 10}  # 合计 38
关系计数：{'BelongsTo': 10, 'AppliesTo': 3, 'HasWindow': 3, 'HasStandard': 7, 'RefersTo': 10}  # 合计 33
孤立节点：0（要求 0）
==== init_graph 完成 ====
```

## 3. 幂等与重置

```bash
# 第一次
docker compose -f docker-compose.a2.yml run --rm init-data python deploy/init_data.py --wait 60 --reset
# 第二次（计数必须一致）
docker compose -f docker-compose.a2.yml run --rm init-data python deploy/init_data.py --wait 60 --reset
```

`--reset` 只删本项目 6 类标签（Order / Standard / Window / Rule / Category / Product），并逐类打印删除数量；不碰同库其他数据。
两次 `--reset` 的计数必须都是 38 节点 / 33 关系（10 笔订单 + 7 条标准）。

## 4. 口令与日志

- 口令：只从环境变量或 `.env` 读；代码、日志、报告都不打印。
- **注意**：`docker compose` 的变量插值只读 **compose 文件所在目录** 的 `.env`；compose 在 `deploy/` 时，
  要么在 `deploy/` 放一份 `.env`，要么在仓库根执行 `docker compose --env-file .env -f deploy/docker-compose.a2.yml up`。
  第 2 周实测踩过：放错位置会报 `NEO4J_PASSWORD is missing a value`。
- 日志：默认 `graph/logs/init_YYYYMMDD.log`，compose 示例里通过 `LOG_DIR=deploy/logs` 落到 `deploy/logs/`。
- 失败定位：退出码 `1` 数据错误（csv 行数/外键/枚举），`2` 连接失败（等待超时/口令错）。

## 5. 与 E 的边界

- A 提供灌数脚本与入口；`neo4j` 服务的端口、volume、healthcheck、主 compose 由 E 维护。
- E 合并时只需把 `init-data` 服务（或等价的 `docker compose exec`）接到自己的 `neo4j` healthy 之后，镜像固定 `python:3.11.9-slim`。
- 容器内不要在 entrypoint 里 `--reset` 之外的场景清库；`down -v` 后重新 `up` 即可恢复。
