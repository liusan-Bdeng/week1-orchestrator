"""电商售后服务及数据库健康探测。"""
import argparse
import asyncio
import os
import sys
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.openapi.docs import get_redoc_html, get_swagger_ui_html, get_swagger_ui_oauth2_redirect_html
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from neo4j import AsyncGraphDatabase
from neo4j.exceptions import DriverError, Neo4jError
from pydantic import BaseModel, Field


# 兼容 python api/main.py 和容器中的包入口。
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api.chat import router as chat_router
from api.c_runtime import TeamRuntime


# ==============================
# 1. 创建 FastAPI 应用
# ==============================

VERSION = "0.1.0"
HEALTH_TIMEZONE = timezone(timedelta(hours=8))


async def monitor_database(app, driver):
    while True:
        try:
            await asyncio.wait_for(driver.verify_connectivity(), timeout=2)
            app.state.connected = True
        except (ValueError, OSError, DriverError, Neo4jError):
            app.state.connected = False
        await asyncio.sleep(0.25)


@asynccontextmanager
async def lifespan(app):
    app.state.connected = False
    app.state.team_runtime = TeamRuntime()
    async with AsyncGraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.getenv("NEO4J_USER", "neo4j"), os.getenv("NEO4J_PASSWORD", "")),
        connection_timeout=2,
        connection_acquisition_timeout=2,
        liveness_check_timeout=0,
    ) as driver:
        task = asyncio.create_task(monitor_database(app, driver))
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task
            await asyncio.to_thread(app.state.team_runtime.close)


app = FastAPI(
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    title="多模态电商售后 GraphRAG 智能体",
    description="电商售后智能体统一服务接口",
    version=VERSION,
    swagger_ui_parameters={"displayRequestDuration": True, "validatorUrl": None},
)
app.mount("/docs-assets", StaticFiles(packages=[("fastapi_offline", "static")]), name="docs-assets")


LIVE_RESPONSES = Path(__file__).with_name("docs_live.html").read_text(encoding="utf-8")


@app.get("/docs", include_in_schema=False)
async def swagger_docs(request: Request) -> HTMLResponse:
    root = request.scope.get("root_path", "").rstrip("/")
    swagger = get_swagger_ui_html(
        openapi_url=f"{root}{app.openapi_url}",
        title=f"{app.title} - Swagger UI",
        swagger_js_url=f"{root}/docs-assets/swagger-ui-bundle.js",
        swagger_css_url=f"{root}/docs-assets/swagger-ui.css",
        swagger_favicon_url=f"{root}/docs-assets/favicon.png",
        oauth2_redirect_url=f"{root}{app.swagger_ui_oauth2_redirect_url}",
        swagger_ui_parameters=app.swagger_ui_parameters,
    )
    html = swagger.body.decode("utf-8").replace("</body>", f"{LIVE_RESPONSES}\n</body>", 1)
    return HTMLResponse(html)


@app.get("/docs/oauth2-redirect", include_in_schema=False)
async def swagger_oauth2_redirect() -> HTMLResponse:
    return get_swagger_ui_oauth2_redirect_html()


@app.get("/redoc", include_in_schema=False)
async def redoc(request: Request) -> HTMLResponse:
    root = request.scope.get("root_path", "").rstrip("/")
    return get_redoc_html(
        openapi_url=f"{root}{app.openapi_url}", title=f"{app.title} - ReDoc",
        redoc_js_url=f"{root}/docs-assets/redoc.standalone.js",
        redoc_favicon_url=f"{root}/docs-assets/favicon.png", with_google_fonts=False,
    )


app.include_router(chat_router)


# ==============================
# 3. 首页接口
# ==============================

@app.get("/")
def home():
    return {
        "message": "GraphRAG 项目 API 已启动",
        "version": VERSION
    }


# ==============================
# 4. 健康检查接口
# ==============================

class VersionResponse(BaseModel):
    version: str = Field(description="API 版本")


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"] = Field(description="服务健康状态")
    neo4j: Literal["connected", "disconnected"] = Field(description="最近一次 Neo4j 探测结果")
    version: str = Field(description="API 版本")
    ts: datetime = Field(description="响应时间，使用 UTC+08:00 的 ISO 8601 格式")


@app.get(
    "/health",
    summary="服务健康检查",
    response_description="Neo4j 正常和断开时均返回 HTTP 200",
)
async def health() -> HealthResponse:
    connected = app.state.connected
    return HealthResponse(
        status="ok" if connected else "degraded",
        neo4j="connected" if connected else "disconnected",
        version=VERSION,
        ts=datetime.now(HEALTH_TIMEZONE),
    )


# ==============================
# 5. 核心售后接口
# ==============================

@app.get("/version", summary="查询 API 版本")
async def version() -> VersionResponse:
    return VersionResponse(version=VERSION)


if __name__ == "__main__":
    import uvicorn

    parser = argparse.ArgumentParser(description="启动售后 API 服务")
    parser.add_argument("--port", type=int, default=8000, help="监听端口")
    uvicorn.run(app, port=parser.parse_args().port)
