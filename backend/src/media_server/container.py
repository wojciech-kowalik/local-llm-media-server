"""Composition root: builds and wires all services (Facade over the object graph)."""
from dataclasses import dataclass

from media_server.comfy.images import ImageService
from media_server.comfy.service import ComfyService
from media_server.comfy.workflows import WorkflowFactory
from media_server.config import Settings
from media_server.core.auth import ApiKeyAuth
from media_server.core.events import EventBus
from media_server.core.gpu import GpuCoordinator, GpuMonitor, IdleReaper
from media_server.core.system import SystemMonitor
from media_server.core.history import HistoryStore, image_history, whisper_history
from media_server.core.logs import LogViewer
from media_server.core.stats import StatsCollector
from media_server.whisper.engine import WhisperEngine
from media_server.whisper.service import TranscriptionService


@dataclass
class Container:
    settings: Settings
    auth: ApiKeyAuth
    bus: EventBus
    stats: StatsCollector
    whisper: WhisperEngine
    comfy: ComfyService
    gpu: GpuCoordinator
    reaper: IdleReaper
    monitor: GpuMonitor
    system: SystemMonitor
    workflows: WorkflowFactory
    transcriptions: TranscriptionService
    images: ImageService
    whisper_history: HistoryStore
    image_history: HistoryStore
    logs: LogViewer

    @classmethod
    def build(cls, s: Settings) -> "Container":
        bus = EventBus()
        whisper, comfy = WhisperEngine(s), ComfyService(s)
        gpu = GpuCoordinator([whisper, comfy], max_queue=s.max_queue)
        workflows = WorkflowFactory(s.workflows_dir, s.flux_steps, s.flux_guidance)
        return cls(
            settings=s, auth=ApiKeyAuth(s.api_key), bus=bus, stats=StatsCollector(bus),
            whisper=whisper, comfy=comfy, gpu=gpu, reaper=IdleReaper(gpu), monitor=GpuMonitor(s.whisper_device_index), system=SystemMonitor(),
            workflows=workflows,
            transcriptions=TranscriptionService(s, whisper, gpu, bus),
            images=ImageService(s, comfy, workflows, gpu, bus),
            whisper_history=whisper_history(s, bus), image_history=image_history(s, bus),
            logs=LogViewer(s.log_dir))
