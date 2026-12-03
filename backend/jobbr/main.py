"""Jobbr API application."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import __version__, queue
from .config import get_settings
from .db import run_migrations

log = logging.getLogger("jobbr")


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    if s.run_migrations:
        run_migrations()
    inline = s.inline_worker and not s.redis_url
    if inline:  # single-process install: the API also runs the worker and scheduler
        queue.start_background(workers=1, scheduler=True)
    yield
    if inline:
        queue.stop_background()


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(title="Jobbr", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json", redoc_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=[s.public_url.rstrip("/")], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if not request.url.path.startswith("/mock-portal"):
            resp.headers.setdefault("X-Frame-Options", "DENY")
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s", request.url.path)
        return JSONResponse({"detail": "Something went wrong on the server. The error was logged."}, status_code=500)

    from .api import core, ops

    app.include_router(core.router)
    app.include_router(ops.router)
    if s.enable_mock_portal:
        from . import mockportal

        app.include_router(mockportal.router)
    return app


app = create_app()


def main():
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    s = get_settings()
    uvicorn.run("jobbr.main:app", host=s.host, port=s.port)


if __name__ == "__main__":
    main()
