from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text

from app.api.routes import router
from app.config import get_settings
from app.database import SessionLocal, init_db


settings = get_settings()
logger = logging.getLogger("merchlab")


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        docs_url=None if settings.public_demo_mode else "/docs",
        redoc_url=None if settings.public_demo_mode else "/redoc",
        openapi_url=None if settings.public_demo_mode else "/openapi.json",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[origin.strip() for origin in settings.cors_origins.split(",") if origin.strip()],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    if settings.public_demo_mode:
        @app.exception_handler(Exception)
        async def public_error_handler(_request: Request, exc: Exception):
            logger.exception("Unhandled MerchLab error")
            return JSONResponse(status_code=500, content={"detail": "服务暂时不可用，请稍后重试或重置演示数据。"})

    @app.on_event("startup")
    def on_startup() -> None:
        init_db()

    @app.get("/health")
    def health():
        database = "disconnected"
        try:
            with SessionLocal() as db:
                db.execute(text("SELECT 1"))
            database = "connected"
        except Exception:
            logger.exception("Health database check failed")
        return {
            "status": "ok" if database == "connected" else "degraded",
            "database": database,
            "version": settings.app_version,
            "environment": "public-demo" if settings.public_demo_mode else "local-dev",
        }

    return app


app = create_app()
