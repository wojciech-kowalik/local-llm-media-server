from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, TypeAdapter, ValidationError

from media_server.comfy import files, uploads
from media_server.comfy.images import ImageJob
from media_server.comfy.loras import DEFAULT_WEIGHT, MAX_LORAS, MAX_WEIGHT
from media_server.comfy.workflows import DEFAULT_MODEL, EDIT_MODEL, MAX_REFERENCES
from media_server.container import Container
from media_server.core.errors import ServiceError


MEDIA_TYPES = {".jpg": "image/jpeg", ".webp": "image/webp"}


class LoraSpec(BaseModel):
    name: str                              # file name from GET /v1/loras
    weight: float = DEFAULT_WEIGHT         # 0..2, checked by the service (422)


def parse_loras(value: Optional[str]) -> Optional[list[dict]]:
    """The multipart `loras` field of an edit: the same list as in generations, as a JSON string."""
    if not value:
        return None
    try:
        return [spec.model_dump() for spec in TypeAdapter(list[LoraSpec]).validate_json(value)]
    except ValidationError:
        raise ServiceError(422, 'loras must be a JSON list like [{"name": "x.safetensors", "weight": 0.8}]')


class PurgeRequest(BaseModel):
    kind: str = "generated"                # generated | uploads | all
    older_than_s: Optional[int] = None
    confirm: bool = False                  # must be true, a purge cannot be undone


class ImageRequest(BaseModel):
    prompt: str
    model: str = DEFAULT_MODEL
    n: int = 1
    size: str = "1024x1024"
    response_format: str = "b64_json"      # b64_json | url
    # extensions (beyond the OpenAI standard)
    seed: Optional[int] = None
    steps: Optional[int] = None
    cfg: Optional[float] = None            # guidance for FLUX, CFG for SDXL
    negative_prompt: Optional[str] = None  # SDXL only
    loras: Optional[list[LoraSpec]] = None  # up to MAX_LORAS, names from GET /v1/loras of the model's family


def create_router(c: Container) -> APIRouter:
    router = APIRouter(dependencies=[Depends(c.auth)])

    @router.post("/v1/images/generations")
    async def image_generations(req: ImageRequest, request: Request):
        """Text to image: `flux` (default), `juggernaut` or `realvis`."""
        files.prune_generated(c.settings.out_dir, c.settings.image_retention_days)
        job = ImageJob(**req.model_dump())
        return await c.images.generate(job, request.client.host if request.client else "?", str(request.base_url))

    async def read_limited(upload: UploadFile) -> bytes:
        limit = c.settings.max_upload_mb * 1024 * 1024
        data = await upload.read(limit + 1 if limit else -1)
        if limit and len(data) > limit:
            raise ServiceError(413, f"image is larger than the {c.settings.max_upload_mb} MB limit")
        return data

    @router.post("/v1/images/edits")
    async def image_edits(
        request: Request,
        prompt: str = Form(...),
        image: list[UploadFile] = File([]),
        image_list: list[UploadFile] = File([], alias="image[]"),   # what the openai library sends for a list
        mask: Optional[UploadFile] = File(None),
        model: str = Form(EDIT_MODEL),
        n: int = Form(1),
        size: str = Form("auto"),
        response_format: str = Form("b64_json"),
        seed: Optional[int] = Form(None),
        steps: Optional[int] = Form(None),
        cfg: Optional[float] = Form(None),
        loras: Optional[str] = Form(None),       # JSON list, names from GET /v1/loras with family qwen
    ):
        """New image from 1-3 reference images (`qwen-edit`): keeps the face, character or objects while the prompt
        changes the scene. Send `image` (repeatable) or `image[]`; `size` is `auto` (shape of the first image) or WxH."""
        if mask is not None:
            raise ServiceError(400, "mask is not supported, describe the change in the prompt")
        uploads = image + image_list
        if not 1 <= len(uploads) <= MAX_REFERENCES:
            raise ServiceError(400, f"send 1 to {MAX_REFERENCES} reference images")
        job = ImageJob(prompt=prompt, model=model, n=n, size=size, response_format=response_format, seed=seed,
                       steps=steps, cfg=cfg, loras=parse_loras(loras), images=[await read_limited(u) for u in uploads])
        return await c.images.generate(job, request.client.host if request.client else "?", str(request.base_url))

    @router.post("/v1/images/uploads")
    async def image_upload(request: Request, file: UploadFile = File(...)):
        """Stores a reference image for 24 h and returns its url, for clients (agents) that cannot send it inline."""
        name = uploads.store(c.settings.out_dir, await read_limited(file))
        return {"url": f"{request.base_url}v1/images/files/{name}", "expires_in_s": uploads.TTL_S}

    @router.get("/v1/images/files/{name}")
    def image_file(name: str):
        out = c.settings.out_dir
        uploads.prune(out)
        files.prune_generated(out, c.settings.image_retention_days)
        path = (out / name).resolve()
        if path.parent != out.resolve() or not path.is_file():
            raise HTTPException(status_code=404, detail="not found")
        return FileResponse(path, media_type=MEDIA_TYPES.get(path.suffix, "image/png"))

    @router.delete("/v1/images/files/{name}", status_code=204)
    def delete_image(name: str):
        """Deletes one generated or uploaded image (400 invalid name, 404 unknown)."""
        files.delete(c.settings.out_dir, name)
        return Response(status_code=204)

    @router.post("/v1/images/purge")
    def purge_images(req: PurgeRequest):
        """Bulk delete: `kind` generated | uploads | all, optionally only files older than `older_than_s`.
        Needs `confirm: true`."""
        if not req.confirm:
            raise ServiceError(422, "set confirm to true: deleted images cannot be restored")
        names = files.purge(c.settings.out_dir, req.kind, req.older_than_s)
        return {"deleted": len(names), "names": names}

    @router.get("/v1/loras")
    def list_loras():
        """LoRA files (`.safetensors`) in ComfyUI/models/loras/sdxl, /flux and /qwen (`family`); `base_model` is read from the file when it says."""
        return {"object": "list", "data": c.images.loras.list(), "max_per_request": MAX_LORAS, "max_weight": MAX_WEIGHT}

    return router
