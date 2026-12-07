> **版本提示：** 本文件保留早期 E 对接说明。1.3 实际操作、A 路径与本机配置以 [LOCAL_DEBUG.md](LOCAL_DEBUG.md) 为准。

# E /chat 对接说明（C2-5）

依据接口契约 v1.1 与第二周 E2-1～E2-5。保留 E 现有 FastAPI 和生命周期管理，不在 C 层重复定义 API。以下为接入片段，需 E 合入现有 `api/main.py`，未在附件环境实际跑 HTTP。

```python
from contextlib import asynccontextmanager
from fastapi import FastAPI
from orchestrator.service import open_runtime, chat

@asynccontextmanager
async def lifespan(app: FastAPI):
    # 合并进 E 原 lifespan，不要覆盖原健康探测。
    with open_runtime(log_path="logs/trace.jsonl") as workflow:
        app.state.c_workflow = workflow
        yield

# E /chat：接收并校验 base64，将图存为临时路径（建议与 task_id 隔离）。
# 在同步 def 路由或线程池中调用（视觉是阻塞 I/O）。
def call_c(app, task_id: str, query: str, image_path: str):
    return chat(app.state.c_workflow, task_id=task_id, query=query,
                image_path=image_path)
```

`chat` 返回 `task_id, decision, reason, rule_ids, hops, rule_evidence, model, error, reasoning, run_id, duration_ms, trace`。`reasoning` 含 `path_nodes/path_rels/rule_evidence/reason`。`trace` 5 行对应对象数组，原始 JSONL 同步落盘。`duration_ms` 整数毫秒；`status` ok/error；错误码 `error` 与用户裁决分离。若 E 要兼容 `/health` 停库仍 200 degraded，应保留 E 的健康逻辑；数据库启动失败时由 E 捕获 C runtime 初始化异常，不使用 mock 掩盖真实依赖故障。运行中 A/B 工具异常由节点降级，不抛给 E。

E 批跑应读取 B `vision/cache/labels.json` 的真实模型缓存：文件名（含扩展名）→ 七字段结果（兼容 B 传输 error）；使用 `open_runtime(vision_cache='vision/cache/labels.json',...)` 或 `orchestrator.evaluate`。缓存缺失或明确 missing 返回 E01，mock 模型名、非法 model 格式拒绝，真实图谱仍需 Neo4j。正式任务不得使用 c_smoke_tasks.json、诊断订单 CSV 或 --a-demo-policy。`rule_evidence` 缺省 null 时，C 裁决必为需人工；若窗口可取得则 reason 给出规则编号、窗口天数。

轨迹日志含查询与订单 ID 等演示事实，真实业务应在 E 层做好访问控制与留存策略。`raw_json`、`buyer_id` 从摘要中移除；日志不记录密钥。E 可通过 `run_id` 区分同 task_id 多次运行。线程内写入锁将每次 5 行一次追加；多进程 worker 请由 E 按进程分日志或集中写入，避免跨进程交错。
