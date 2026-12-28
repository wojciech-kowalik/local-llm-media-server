"""Configuration: one immutable Settings object read from the environment (Singleton via get_settings)."""
import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]      # backend/ (holds .env, logs/, output/)
WORKFLOWS_DIR = ROOT.parent / "comfyui" / "workflows"     # versioned pipelines


def _env(name: str, default: str) -> str:
    return os.environ.get(name, default)


@dataclass(frozen=True)
class Settings:
    root: Path = ROOT
    host: str = "0.0.0.0"
    port: int = 8780
    api_key: str = ""

    whisper_model: str = "large-v3"
    whisper_device: str = "auto"           # auto | cuda | cpu
    whisper_device_index: int = 0          # which GPU when there are several
    whisper_compute: str = "auto"          # auto = float16 on GPU, int8 on CPU (or any ctranslate2 type)
    whisper_idle_unload: int = 600
    whisper_log_text: bool = True          # False = do not write transcription text to the logs

    comfy_dir: Path = Path.home() / "ComfyUI"
    comfy_port: int = 8189
    comfy_idle_stop: int = 600
    comfy_args: str = ""                   # extra ComfyUI command line arguments
    image_timeout: int = 600
    flux_steps: int = 20                   # FLUX sampler steps when a request sends none
    flux_guidance: float = 3.5             # FLUX guidance when a request sends none
    image_retention_days: int = 0          # generated images older than this are deleted (0 = keep forever)

    max_upload_mb: int = 50                # audio upload size limit, bigger files get 413 (0 = unlimited)
    max_queue: int = 5                     # requests allowed to wait for the GPU; more get 503 (0 = unlimited)

    log_max_bytes: int = 2_000_000         # a log file is reset when it reaches this size
    log_backups: int = 0                   # 0 = reset (truncate) at the limit, N = keep N rotated copies

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            host=_env("MEDIA_HOST", cls.host), port=int(_env("MEDIA_PORT", str(cls.port))),
            api_key=_env("MEDIA_API_KEY", ""),
            whisper_model=_env("WHISPER_MODEL", cls.whisper_model),
            whisper_device=_env("WHISPER_DEVICE", cls.whisper_device),
            whisper_device_index=int(_env("WHISPER_DEVICE_INDEX", "0")),
            whisper_compute=_env("WHISPER_COMPUTE", cls.whisper_compute),
            whisper_idle_unload=int(_env("WHISPER_IDLE_UNLOAD", str(cls.whisper_idle_unload))),
            whisper_log_text=_env("WHISPER_LOG_TEXT", "1") != "0",
            comfy_dir=Path(_env("COMFY_DIR", str(cls.comfy_dir))),
            comfy_port=int(_env("COMFY_PORT", str(cls.comfy_port))),
            comfy_idle_stop=int(_env("COMFY_IDLE_STOP", str(cls.comfy_idle_stop))),
            comfy_args=_env("COMFY_ARGS", ""),
            image_timeout=int(_env("IMAGE_TIMEOUT", str(cls.image_timeout))),
            flux_steps=int(_env("FLUX_STEPS", str(cls.flux_steps))),
            flux_guidance=float(_env("FLUX_GUIDANCE", str(cls.flux_guidance))),
            image_retention_days=int(_env("IMAGE_RETENTION_DAYS", str(cls.image_retention_days))),
            max_upload_mb=int(_env("MEDIA_MAX_UPLOAD_MB", str(cls.max_upload_mb))),
            max_queue=int(_env("MEDIA_MAX_QUEUE", str(cls.max_queue))),
            log_max_bytes=int(_env("LOG_MAX_BYTES", str(cls.log_max_bytes))),
            log_backups=int(_env("LOG_BACKUPS", str(cls.log_backups))),
        )

    @property
    def comfy_url(self) -> str:
        return f"http://127.0.0.1:{self.comfy_port}"

    @property
    def log_dir(self) -> Path:
        return self.root / "logs"

    @property
    def out_dir(self) -> Path:
        return self.root / "output"

    @property
    def loras_dir(self) -> Path:
        return self.comfy_dir / "models" / "loras"

    @property
    def frontend_dir(self) -> Path:
        """Static build of the web UI (frontend/dist); the server serves it at / when present."""
        return Path(os.environ.get("FRONTEND_DIR", self.root.parent / "frontend" / "dist"))

    @property
    def workflows_dir(self) -> Path:
        return WORKFLOWS_DIR

    def ensure_dirs(self) -> None:
        self.log_dir.mkdir(exist_ok=True)
        self.out_dir.mkdir(exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Singleton accessor."""
    s = Settings.from_env()
    s.ensure_dirs()
    return s
