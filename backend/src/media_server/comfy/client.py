import asyncio
import json
import time
from typing import Callable, Optional

import httpx

from media_server.config import Settings
from media_server.core.errors import ServiceError

UPLOAD_SUBFOLDER = "llms"


class ComfyClient:
    """HTTP API of a running ComfyUI."""

    def __init__(self, s: Settings, is_running: Callable[[], bool]):
        self._url = s.comfy_url
        self._timeout = s.image_timeout
        self._is_running = is_running

    async def wait_ready(self, died: Callable[[], bool], attempts: int = 120) -> None:
        async with httpx.AsyncClient() as c:
            for _ in range(attempts):
                if died():
                    raise ServiceError(502, "ComfyUI exited during startup, see logs/comfyui.log")
                try:
                    if (await c.get(f"{self._url}/system_stats", timeout=2)).status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                await asyncio.sleep(1)
        raise ServiceError(504, f"ComfyUI did not start within {attempts} s")

    async def free(self) -> None:
        async with httpx.AsyncClient() as c:
            try:
                await c.post(f"{self._url}/free", json={"unload_models": True, "free_memory": True}, timeout=10)
            except httpx.HTTPError:
                pass

    async def upload(self, data: bytes, filename: str) -> str:
        """Puts a reference image into ComfyUI's input folder; returns the name LoadImage expects."""
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{self._url}/upload/image", files={"image": (filename, data)},
                             data={"subfolder": UPLOAD_SUBFOLDER, "type": "input"})
            if r.status_code != 200:
                raise ServiceError(502, f"ComfyUI rejected the reference image ({r.status_code})")
            body = r.json()
            return f"{body['subfolder']}/{body['name']}"

    def last_used(self) -> tuple[Optional[str], list[dict]]:
        """(model, loras) of the last workflow, from ComfyUI's history; (None, []) if unknown."""
        try:
            hist = httpx.get(f"{self._url}/history", params={"max_items": 1}, timeout=2).json()
            model, loras = None, []
            for entry in hist.values():
                for node in entry["prompt"][2].values():
                    inputs = node.get("inputs", {})
                    if node["class_type"] in ("CheckpointLoaderSimple", "UnetLoaderGGUF"):
                        model = inputs.get("ckpt_name") or inputs.get("unet_name")
                    elif node["class_type"] in ("LoraLoader", "LoraLoaderModelOnly"):
                        loras.append({"name": inputs["lora_name"].rsplit("/", 1)[-1], "weight": inputs["strength_model"]})
            return model, loras
        except (httpx.HTTPError, KeyError, IndexError, ValueError):
            return None, []

    async def generate(self, workflow: dict) -> bytes:
        """Queues a workflow, waits for it and returns the first PNG."""
        async with httpx.AsyncClient(timeout=30) as c:
            r = await c.post(f"{self._url}/prompt", json={"prompt": workflow})
            if r.status_code != 200:
                raise ServiceError(400, f"ComfyUI rejected the workflow: {r.text[:500]}")
            pid = r.json()["prompt_id"]
            deadline = time.time() + self._timeout
            while time.time() < deadline:
                if not self._is_running():
                    raise ServiceError(502, "ComfyUI stopped running during generation")
                hist = (await c.get(f"{self._url}/history/{pid}")).json()
                if pid in hist:
                    st = hist[pid]["status"]
                    if st["status_str"] != "success":
                        raise ServiceError(502, "generation failed: " + json.dumps(st["messages"][-1])[:500])
                    img = next(i for o in hist[pid]["outputs"].values() for i in o.get("images", []))
                    v = await c.get(f"{self._url}/view", params={"filename": img["filename"],
                                    "subfolder": img["subfolder"], "type": img["type"]})
                    return v.content
                await asyncio.sleep(1)
        raise ServiceError(504, f"generation exceeded {self._timeout} s")
