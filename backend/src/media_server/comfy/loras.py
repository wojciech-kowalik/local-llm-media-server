"""LoRA adapters in ComfyUI/models/loras/<family>/ (sdxl, flux, qwen): listing and validation of the names a request asks for.
The folder says which models a file is for, as many files do not say it themselves."""
import json
from pathlib import Path
from typing import Optional

from media_server.comfy.workflows import LIGHTNING_LORA
from media_server.core.errors import ServiceError

MAX_LORAS = 3
MAX_WEIGHT = 2.0
DEFAULT_WEIGHT = 0.8
SUFFIX = ".safetensors"
SDXL, FLUX, QWEN = "sdxl", "flux", "qwen"
FAMILIES = (SDXL, FLUX, QWEN)
# `ss_base_model_version` prefixes that prove a file was trained for another family
OTHER_BASES = {FLUX: ("sd_", "sdxl", "qwen"), QWEN: ("sd_", "sdxl", "flux")}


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

    def _files(self, family: str) -> list[Path]:
        folder = self._folder / family
        if not folder.is_dir():
            return []
        return sorted(p for p in folder.iterdir() if p.suffix == SUFFIX and p.is_file() and p.name != LIGHTNING_LORA)

    def list(self) -> list[dict]:
        return [{"id": p.name, "family": family, "base_model": base_model(p), "size_mb": round(p.stat().st_size / 2**20, 1)}
                for family in FAMILIES for p in self._files(family)]

    def resolve(self, requested: list, family: str = SDXL) -> tuple[tuple[str, float], ...]:
        """[{name, weight}] -> ((family/file name, weight), ...); anything invalid is a 422."""
        if len(requested) > MAX_LORAS:
            raise ServiceError(422, f"at most {MAX_LORAS} loras per request")
        installed = {p.name: p for p in self._files(family)}
        out = []
        for item in requested:
            name = item.get("name")
            weight = item.get("weight", DEFAULT_WEIGHT)
            weight = DEFAULT_WEIGHT if weight is None else weight
            if not isinstance(name, str) or name not in installed:       # exact match with a listed file: no paths
                raise ServiceError(422, f"unknown {family} lora {name!r}, see GET /v1/loras")
            if isinstance(weight, bool) or not isinstance(weight, (int, float)) or not 0 <= weight <= MAX_WEIGHT:
                raise ServiceError(422, f"lora weight must be between 0 and {MAX_WEIGHT}")
            base = base_model(installed[name])
            wrong = base and (not base.startswith("sdxl") if family == SDXL else base.startswith(OTHER_BASES[family]))
            if wrong:
                raise ServiceError(422, f"lora {name!r} is trained for {base}, not for {family}")
            out.append((f"{family}/{name}", float(weight)))
        return tuple(out)
