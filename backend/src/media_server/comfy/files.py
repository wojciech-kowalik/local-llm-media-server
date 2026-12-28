"""Generated and uploaded images in the output folder: deleting, purging and retention.

Reference uploads start with uploads.PREFIX, everything else with an image extension is a generated image."""
import time
from pathlib import Path
from typing import Optional

from media_server.comfy.uploads import PREFIX as UPLOAD_PREFIX
from media_server.core.errors import ServiceError

SUFFIXES = {".png", ".jpg", ".webp"}
KINDS = ("generated", "uploads", "all")


def check_name(name: str) -> str:
    """Only a plain file name of an image: no directories, no `..`, no hidden files."""
    if (not name or name != Path(name).name or "\\" in name or "\0" in name or name.startswith(".")
            or Path(name).suffix not in SUFFIXES):
        raise ServiceError(400, "invalid file name")
    return name


def _images(out_dir: Path, kind: str):
    for p in out_dir.iterdir():
        if p.suffix in SUFFIXES and p.is_file() and not p.is_symlink():
            upload = p.name.startswith(UPLOAD_PREFIX)
            if kind == "all" or (kind == "uploads") == upload:
                yield p


def delete(out_dir: Path, name: str) -> None:
    path = out_dir / check_name(name)
    if not path.is_file() or path.is_symlink():
        raise ServiceError(404, "not found")
    path.unlink()


def purge(out_dir: Path, kind: str, older_than_s: Optional[int] = None) -> list[str]:
    """Deletes the images of `kind` (optionally only those older than older_than_s); returns their names."""
    if kind not in KINDS:
        raise ServiceError(422, f"kind must be one of: {', '.join(KINDS)}")
    if older_than_s is not None and older_than_s < 0:
        raise ServiceError(422, "older_than_s must not be negative")
    now, names = time.time(), []
    for p in _images(out_dir, kind):
        if older_than_s is None or now - p.stat().st_mtime >= older_than_s:
            p.unlink(missing_ok=True)
            names.append(p.name)
    return sorted(names)


def prune_generated(out_dir: Path, retention_days: int) -> None:
    """Retention (IMAGE_RETENTION_DAYS): generated images older than that are removed. 0 = keep everything."""
    if retention_days > 0:
        purge(out_dir, "generated", retention_days * 24 * 3600)


def annotate(entries: list[dict], out_dir: Path) -> list[dict]:
    """History entries whose files no longer exist (deleted, retention) lose them from `files` and list
    them in `deleted`, so the History tab does not point to missing images."""
    out = []
    for e in entries:
        files = e.get("files")
        gone = [f for f in files if not (out_dir / f).is_file()] if files else []
        out.append({**e, "files": [f for f in files if f not in gone], "deleted": gone} if gone else e)
    return out
