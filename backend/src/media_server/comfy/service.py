import asyncio

from media_server.comfy.client import ComfyClient
from media_server.comfy.process import ComfyProcess
from media_server.config import Settings
from media_server.core.gpu import GpuResource


class ComfyService(GpuResource):
    """Facade over the ComfyUI process and its HTTP client; also a GPU resource."""
    name = "comfyui"

    def __init__(self, s: Settings):
        super().__init__(s.comfy_idle_stop)
        self.port = s.comfy_port
        self.process = ComfyProcess(s)
        self.client = ComfyClient(s, lambda: self.process.running)

    @property
    def active(self) -> bool:
        return self.process.running

    async def ensure_started(self) -> None:
        if self.process.running:
            return
        self.process.start()
        await self.client.wait_ready(died=lambda: not self.process.running)

    async def release_vram(self) -> None:
        """Unloads models, the process keeps running."""
        if self.process.running:
            await self.client.free()

    async def evict(self) -> None:
        await asyncio.to_thread(self.process.stop)

    def info(self) -> dict:
        running = self.process.running
        model, loras = self.client.last_used() if running else (None, [])
        return {"running": running, "port": self.port, "last_model": model, "last_loras": loras}
