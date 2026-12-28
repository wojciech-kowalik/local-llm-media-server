"""LoRA adapters installed in ComfyUI/models/loras: listing and validation of the names a request asks for."""
import json
from pathlib import Path
from typing import Optional

from media_server.core.errors import ServiceError

MAX_LORAS = 3
MAX_WEIGHT = 2.0
DEFAULT_WEIGHT = 0.8
SUFFIX = ".safetensors"


def base_model(path: Path) -> Optional[str]:
    """Base model a LoRA was trained for, from the `ss_base_model_version` entry of the safetensors header
    (kohya-style files); None when the file does not say."""
    try:
        with path.open("rb") as f:
            size = int.from_bytes(f.read(8), "little")
            if not 0 < size <= 100 * 1024 * 1024:
                return None
            meta = json.loads(f.read(size)).get("__metadata__") or {}
    except (OSError, ValueError, AttributeError):
        return None
    version = meta.get("ss_base_model_version")
    return str(version).lower() if version else None


class LoraCatalog:
    def __init__(self, folder: Path):
        self._folder = folder

    def _files(self) -> list[Path]:
        if not self._folder.is_dir():
            return []
        return sorted(p for p in self._folder.iterdir() if p.suffix == SUFFIX and p.is_file())

    def list(self) -> list[dict]:
        return [{"id": p.name, "base_model": base_model(p), "size_mb": round(p.stat().st_size / 2**20, 1)}
                for p in self._files()]

    def resolve(self, requested: list) -> tuple[tuple[str, float], ...]:
        """[{name, weight}] -> ((file name, weight), ...); anything invalid is a 422."""
        if len(requested) > MAX_LORAS:
            raise ServiceError(422, f"at most {MAX_LORAS} loras per request")
        installed = {p.name: p for p in self._files()}
        out = []
        for item in requested:
            name = item.get("name")
            weight = item.get("weight", DEFAULT_WEIGHT)
            weight = DEFAULT_WEIGHT if weight is None else weight
            if not isinstance(name, str) or name not in installed:       # exact match with a listed file: no paths
                raise ServiceError(422, f"unknown lora {name!r}, see GET /v1/loras")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 0 <= weight <= MAX_WEIGHT:
                raise ServiceError(422, f"lora weight must be between 0 and {MAX_WEIGHT}")
            base = base_model(installed[name])
            if base and not base.startswith("sdxl"):
                raise ServiceError(422, f"lora {name!r} is trained for {base}, not for SDXL")
            out.append((name, float(weight)))
        return tuple(out)
