"""Reference images uploaded by clients, so that a later edit request can name them by url.

They live next to the generated images (served by /v1/images/files/) but are private photos, so they expire."""
import time
import uuid
from pathlib import Path

from media_server.comfy.images import image_suffix

PREFIX = "upload_"
TTL_S = 24 * 3600
MAX_KEPT = 100          # the oldest go first, so uploads cannot fill the disk


def prune(out_dir: Path, keep: int = MAX_KEPT) -> None:
    files = sorted(out_dir.glob(f"{PREFIX}*"), key=lambda p: p.stat().st_mtime, reverse=True)
    for i, path in enumerate(files):
        if i >= keep or time.time() - path.stat().st_mtime > TTL_S:
            path.unlink(missing_ok=True)


def store(out_dir: Path, data: bytes) -> str:
    """Saves an image and returns its file name; rejects anything that is not PNG, JPEG or WEBP."""
    name = f"{PREFIX}{uuid.uuid4().hex}{image_suffix(data)}"
    prune(out_dir, keep=MAX_KEPT - 1)
    (out_dir / name).write_bytes(data)
    return name
