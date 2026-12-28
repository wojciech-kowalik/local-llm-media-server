import base64
import random
import time
import uuid
from dataclasses import dataclass
from typing import Optional

from media_server.comfy.loras import QWEN, SDXL, LoraCatalog
from media_server.comfy.service import ComfyService
from media_server.comfy.workflows import EDIT_MODEL, MAX_REFERENCES, SDXL_CHECKPOINTS, ImageParams, WorkflowFactory
from media_server.config import Settings
from media_server.core.errors import QueueFull, ServiceError
from media_server.core.events import IMAGE, EventBus, RequestFinished
from media_server.core.gpu import GpuCoordinator


@dataclass
class ImageJob:
    prompt: str
    model: str
    n: int
    size: str
    response_format: str
    seed: Optional[int] = None
    steps: Optional[int] = None
    cfg: Optional[float] = None
    negative_prompt: Optional[str] = None
    images: Optional[list[bytes]] = None    # reference images: set = edit request
    loras: Optional[list[dict]] = None      # [{name, weight}], SDXL models and edits


def image_suffix(data: bytes) -> str:
    """File extension from the content (the client's file name is not trusted)."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png"
    if data.startswith(b"\xff\xd8\xff"):
        return ".jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return ".webp"
    raise ServiceError(400, "reference images must be PNG, JPEG or WEBP")


def parse_size(size: str) -> tuple[int, int]:
    try:
        w, h = (int(x) for x in size.lower().split("x"))
    except ValueError:
        raise ServiceError(400, "size must be in WxH format, e.g. 1024x1024")
    if not (256 <= w <= 2048 and 256 <= h <= 2048):
        raise ServiceError(400, "dimensions must be between 256 and 2048")
    return w, h

MAX_STEPS = 150
MAX_CFG = 30.0


class ImageService:
    def __init__(self, s: Settings, comfy: ComfyService, workflows: WorkflowFactory, gpu: GpuCoordinator, bus: EventBus,
                 loras: Optional[LoraCatalog] = None):
        self._s, self._comfy, self._workflows, self._gpu, self._bus = s, comfy, workflows, gpu, bus
        self.loras = loras or LoraCatalog(s.loras_dir)

    def validate(self, job: ImageJob) -> tuple[int, int]:
        if not 1 <= job.n <= 4:
            raise ServiceError(400, "n must be between 1 and 4")
        if job.steps is not None and not 1 <= job.steps <= MAX_STEPS:
            raise ServiceError(400, f"steps must be between 1 and {MAX_STEPS}")
        if job.cfg is not None and not 0 < job.cfg <= MAX_CFG:
            raise ServiceError(400, f"cfg must be above 0 and at most {MAX_CFG}")
        if job.loras and job.images is None and self._workflows.resolve(job.model) not in SDXL_CHECKPOINTS:
            raise ServiceError(422, "loras are supported by juggernaut, realvis and image edits only")
        if job.response_format not in ("b64_json", "url"):
            raise ServiceError(400, "response_format must be b64_json or url")
        if job.images is None:
            if job.model == EDIT_MODEL:
                raise ServiceError(400, f"{EDIT_MODEL} needs a reference image, use /v1/images/edits")
            return parse_size(job.size)
        if not 1 <= len(job.images) <= MAX_REFERENCES:
            raise ServiceError(400, f"send 1 to {MAX_REFERENCES} reference images")
        for data in job.images:
            image_suffix(data)
        return (0, 0) if job.size == "auto" else parse_size(job.size)

    async def generate(self, job: ImageJob, client: str, base_url: str) -> dict:
        w, h = self.validate(job)
        edit = job.images is not None
        loras = self.loras.resolve(job.loras, QWEN if edit else SDXL) if job.loras else ()
        model = EDIT_MODEL if edit else self._workflows.resolve(job.model)     # edits have one model, e.g. "gpt-image-1" -> it
        builder = self._workflows.editor if edit else self._workflows.create(model)
        seed0 = job.seed if job.seed is not None else random.randrange(2**32)
        data, files = [], []
        t0 = time.time()
        base = {"client": client, "model": model, "prompt": job.prompt, "size": f"{w}x{h}" if w else "auto",
                "n": job.n, "seed": seed0}
        if edit:
            base["refs"] = len(job.images)
        if loras:
            base["loras"] = [{"name": name.split("/", 1)[1], "weight": weight} for name, weight in loras]
        references: list[str] = []
        try:
            async with self._gpu.use(self._comfy):
                await self._comfy.ensure_started()
                for image in job.images or []:
                    name = f"{uuid.uuid4().hex}{image_suffix(image)}"
                    references.append(await self._comfy.client.upload(image, name))
                for i in range(job.n):
                    params = ImageParams(job.prompt, seed0 + i, w, h, job.steps, job.cfg, job.negative_prompt,
                                         tuple(references), loras)
                    png = await self._comfy.client.generate(builder.build(params))
                    if job.response_format == "url":
                        name = f"{int(time.time())}_{uuid.uuid4().hex[:8]}.png"
                        (self._s.out_dir / name).write_bytes(png)
                        files.append(name)
                        data.append({"url": f"{base_url}v1/images/files/{name}", "seed": seed0 + i})
                    else:
                        data.append({"b64_json": base64.b64encode(png).decode(), "seed": seed0 + i})
        except QueueFull:
            raise
        except Exception as e:
            self._bus.publish(RequestFinished(IMAGE, {**base, "ok": False, "took_s": round(time.time() - t0, 1),
                                                      "error": str(getattr(e, "detail", e))[:300]}))
            raise
        finally:
            for ref in references:      # reference photos are private: do not keep them in ComfyUI's input folder
                (self._s.comfy_dir / "input" / ref).unlink(missing_ok=True)
        self._bus.publish(RequestFinished(IMAGE, {**base, "ok": True,
                                                  "steps": job.steps or builder.default_steps,      # what ComfyUI really ran
                                                  "cfg": job.cfg or builder.default_cfg,
                                                  "negative_prompt": job.negative_prompt,
                                                  "took_s": round(time.time() - t0, 1), "files": files}))
        return {"created": int(time.time()), "model": model, "data": data}
