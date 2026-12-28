"""Application factory."""
from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from media_server.api import admin, audio, images
from media_server.comfy import files
from media_server.comfy.workflows import MAX_REFERENCES
from media_server.config import Settings, get_settings
from media_server.container import Container
from media_server.core.errors import ServiceError


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    c = Container.build(settings or get_settings())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c.reaper.start()
        files.prune_generated(c.settings.out_dir, c.settings.image_retention_days)
        yield
        c.reaper.stop()
        await c.comfy.evict()

    app = FastAPI(title="local-llm-media-server", lifespan=lifespan,
                  description="OpenAI-compatible API on one GPU: speech to text (Whisper), text to image (FLUX, SDXL) and "
                              "image editing from reference photos (Qwen-Image-Edit). `GET /v1/models` lists capabilities.")
    app.state.container = c

    @app.exception_handler(ServiceError)
    async def service_error(_: Request, e: ServiceError):
        return JSONResponse(status_code=e.status, content={"detail": e.detail}, headers=e.headers)

    limit = c.settings.max_upload_mb * 1024 * 1024

    uploads = {"/v1/audio/transcriptions": ("audio file", 1),          # path -> (what, max files per request)
               "/v1/images/edits": ("image", MAX_REFERENCES),
               "/v1/images/uploads": ("image", 1)}

    @app.middleware("http")
    async def upload_limit(request: Request, call_next):
        """Rejects an oversized upload from its Content-Length before the body is read and spooled to disk."""
        kind, files = uploads.get(request.url.path, (None, 0))
        if limit and request.method == "POST" and kind:
            declared = request.headers.get("content-length")
            if declared and declared.isdigit() and int(declared) > files * limit + (1 << 20):     # + multipart overhead
                return JSONResponse(status_code=413, content={
                    "detail": f"{kind} is larger than the {c.settings.max_upload_mb} MB limit"})
        return await call_next(request)

    @app.middleware("http")
    async def no_stale_ui(request: Request, call_next):
        """The UI shell must be revalidated on every load, so a new build is picked up (assets are content-hashed)."""
        response = await call_next(request)
        if request.method == "GET" and not request.url.path.startswith(("/assets/", "/v1/", "/logs/", "/status")):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    for module in (audio, images, admin):
        app.include_router(module.create_router(c))
    # the web UI (static Next.js export) goes last so it never shadows an API route
    if c.settings.frontend_dir.is_dir():
        app.mount("/", StaticFiles(directory=c.settings.frontend_dir, html=True), name="ui")
    return app
