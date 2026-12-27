#!/usr/bin/env python3
"""Dev server: the REAL FastAPI app (routes, auth, history, logs, stats, dashboard) without a GPU.

Only the two GPU engines are replaced by fakes, everything else is production code. Data lives in
backend/.devdata/ (gitignored) and is seeded once with sample history and log lines, so the dashboard has something to show.
  .venv/bin/python dev_server.py            # http://127.0.0.1:8780 (PORT=, MEDIA_API_KEY= to change)
Needs frontend/dist (`pnpm build`) to serve the UI; with `pnpm dev` the Vite proxy points here by default."""
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "src"))

from media_server.app import create_app                       # noqa: E402
from media_server.config import Settings                      # noqa: E402
from media_server.core.events import IMAGE, TRANSCRIPTION, RequestFinished   # noqa: E402
from media_server.whisper.engine import Segment, Transcript   # noqa: E402

PNG = bytes.fromhex("89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c4890000000d49444154789c6300010000050001"
                    "0d0a2db40000000049454e44ae426082")


def dev_settings() -> Settings:
    root = HERE / ".devdata"
    root.mkdir(exist_ok=True)
    os.environ.setdefault("FRONTEND_DIR", str(HERE.parent / "frontend" / "dist"))
    s = Settings(root=root, host="127.0.0.1", port=int(os.environ.get("PORT", "8780")),
                 api_key=os.environ.get("MEDIA_API_KEY", ""), whisper_idle_unload=600, comfy_idle_stop=900)
    s.ensure_dirs()
    return s


def fake_engines(c) -> None:
    def transcribe(path, language, prompt, temperature):
        time.sleep(0.3)
        return Transcript("This is a fake transcription from the dev server.", language or "en", 4.2,
                          [Segment(0.0, 4.2, "This is a fake transcription from the dev server.")])

    class FakeComfyClient:
        def last_model(self): return "flux"
        async def generate(self, workflow): return PNG
        async def free(self): pass
        async def upload(self, data, filename): return f"llms/{filename}"

    async def ensure_started(): pass

    c.whisper.transcribe = transcribe
    c.whisper._model = object()                  # shows up as loaded in the dashboard
    c.comfy.client = FakeComfyClient()
    c.comfy.ensure_started = ensure_started


def seed(c) -> None:
    """Sample history through the real event bus (so the real log lines and codecs are used) plus a few log lines."""
    s = c.settings
    if len(c.whisper_history) or len(c.image_history):
        return
    for i in range(40):
        ok = i % 9 != 4
        entry = {"client": "192.168.1.20", "file": f"meeting_{i}.wav", "ok": ok}
        if ok:
            entry |= {"language": "en", "audio_s": 30.0 + i, "took_s": 2.5, "queued_s": 0.0, "format": "json", "chars": 120,
                      "text": f"Sample transcription number {i}. " * 4}
        else:
            entry["error"] = "transcription failed: unsupported audio format"
        c.bus.publish(RequestFinished(TRANSCRIPTION, entry))
    for i in range(40):
        c.bus.publish(RequestFinished(IMAGE, {"client": "192.168.1.20", "model": "flux" if i % 2 else "sdxl",
                                              "prompt": f"a watercolor fox, variation {i}", "size": "1024x1024", "n": 1,
                                              "seed": 1000 + i, "ok": True, "took_s": 12.5, "files": []}))
    c.bus.publish(RequestFinished(IMAGE, {"client": "192.168.1.20", "model": "qwen-edit", "prompt": "the same person in Paris",
                                          "size": "auto", "n": 1, "refs": 2, "seed": 2000, "ok": True, "took_s": 90.0, "files": []}))
    for name, text in (("server.log", "INFO: server log line {i}"), ("comfyui.log", "[ComfyUI] log line {i}")):
        with open(s.log_dir / name, "a", encoding="utf-8") as f:
            f.writelines(text.format(i=i) + "\n" for i in range(150))


def build_app():
    app = create_app(dev_settings())
    c = app.state.container
    fake_engines(c)
    seed(c)
    return app


if __name__ == "__main__":
    import uvicorn
    app = build_app()
    s = app.state.container.settings
    print(f"dev server (real app, fake GPU engines) on http://{s.host}:{s.port}  data: {s.root}")
    uvicorn.run(app, host=s.host, port=s.port)
