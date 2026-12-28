"""MCP server that lets an agent (e.g. Hermes) use the LLMS media server.

A thin client of the OpenAI-compatible HTTP API: it runs next to the agent (stdio by default) and talks to the
LLMS server over the network, so it needs no GPU and none of the backend dependencies.

Settings (environment): LLMS_URL (default http://localhost:$MEDIA_PORT), LLMS_API_KEY (default $MEDIA_API_KEY, empty = no auth),
MEDIA_MCP_HOST / MEDIA_MCP_PORT (defaults of --host / --port, 127.0.0.1 / 8790),
LLMS_PUBLIC_URL (address put in image download urls, default the address the server reports),
LLMS_TIMEOUT seconds (default 600, FLUX is slow), LLMS_OUT_DIR (where generated images are saved, default ~/llms-images).
"""
import argparse
import asyncio
import base64
import binascii
import json
import os
import statistics
import time
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import httpx
from mcp.server.fastmcp import Context, FastMCP
from mcp.server.transport_security import TransportSecuritySettings

mcp = FastMCP("llms", instructions="Local speech-to-text (Whisper), image generation (FLUX/SDXL) and image editing from reference photos "
                                   "(keeps faces, characters and objects) on a GPU server. "
                                   "Requests are queued on one GPU, so image generation can take 20-90 s.")


def _settings() -> tuple[str, dict, float, Path]:
    url = os.environ.get("LLMS_URL") or f"http://localhost:{os.environ.get('MEDIA_PORT', '8780')}"
    key = os.environ.get("LLMS_API_KEY") or os.environ.get("MEDIA_API_KEY", "")
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    timeout = float(os.environ.get("LLMS_TIMEOUT", "600"))
    out = Path(os.environ.get("LLMS_OUT_DIR", "~/llms-images")).expanduser()
    return url.rstrip("/"), headers, timeout, out


# Replaced in tests with an httpx.MockTransport.
_transport: Optional[httpx.BaseTransport] = None


def _public_url() -> str:
    """Address of the LLMS server as other machines reach it (LLMS_PUBLIC_URL, else the address the server reports)."""
    url = os.environ.get("LLMS_PUBLIC_URL")
    if url:
        return url.rstrip("/")
    try:
        return _call("GET", "/status").json()["address"].rstrip("/")
    except (RuntimeError, KeyError, ValueError):
        return _settings()[0]


def _client() -> httpx.Client:
    url, headers, timeout, _ = _settings()
    return httpx.Client(base_url=url, headers=headers, timeout=timeout, transport=_transport)


def _call(method: str, path: str, **kwargs) -> httpx.Response:
    try:
        with _client() as c:
            r = c.request(method, path, **kwargs)
    except httpx.ConnectError:
        raise RuntimeError(f"cannot reach the LLMS server at {_settings()[0]}")
    except httpx.TimeoutException:
        raise RuntimeError("the LLMS server did not answer in time (raise LLMS_TIMEOUT)")
    if r.is_error:
        try:
            detail = r.json().get("detail", r.text)
        except ValueError:
            detail = r.text
        hint = f" (retry in {r.headers['Retry-After']} s)" if "Retry-After" in r.headers else ""
        raise RuntimeError(f"LLMS server error {r.status_code}: {detail}{hint}")
    return r


@mcp.tool()
def transcribe_audio(path: str, language: Optional[str] = None, prompt: Optional[str] = None,
                     response_format: str = "text") -> str:
    """Transcribe an audio file (wav, mp3, m4a, ogg, ...) to text with Whisper.

    path: audio file on the machine where this MCP server runs.
    language: ISO code such as "en" or "pl"; auto-detected when omitted.
    prompt: optional context or vocabulary hint for the model.
    response_format: text (default) | json | srt | vtt | verbose_json.
    """
    file = Path(path).expanduser()
    if not file.is_file():
        raise RuntimeError(f"audio file not found: {file}")
    data = {"response_format": response_format}
    if language:
        data["language"] = language
    if prompt:
        data["prompt"] = prompt
    with file.open("rb") as f:
        return _call("POST", "/v1/audio/transcriptions", data=data, files={"file": (file.name, f)}).text


DEFAULT_SECONDS = {"flux": 60, "qwen-edit": 60}          # per image when there is no history yet, SDXL models take about 20 s
COMFY_START_SECONDS = 15


def _plan(model: str, n: int, size: str) -> tuple[float, str]:
    """Expected duration of a request and the stage it starts in, from /status and the server's image history."""
    status = _call("GET", "/status").json()
    entries = _call("GET", "/logs/images", params={"n": 50}).json().get("entries", [])
    took = [e["took_s"] for e in entries if e.get("ok") and e.get("model") == model and e.get("n") == n
            and e.get("size") == size and e.get("took_s")]
    expected = statistics.median(took) if took else DEFAULT_SECONDS.get(model, 20) * n
    stage = "waiting for the GPU" if status["busy"] else "generating"
    if not status["busy"] and not status["comfyui"]["running"]:
        expected += COMFY_START_SECONDS
        stage = "starting ComfyUI and generating"
    return expected, stage


def _generate(body: dict) -> str:
    return _save(_call("POST", "/v1/images/generations", json=body).json(), body["model"])


def _edit(data: dict, files: list) -> str:
    return _save(_call("POST", "/v1/images/edits", data=data, files=files).json(), data["model"])


def _save(result: dict, model: str) -> str:
    out = _settings()[3]
    out.mkdir(parents=True, exist_ok=True)
    public = _public_url()
    images = []
    for item in result["data"]:
        name = item["url"].rsplit("/", 1)[-1]
        file = out / name
        file.write_bytes(_call("GET", f"/v1/images/files/{name}").content)
        images.append({"url": f"{public}/v1/images/files/{name}", "path": str(file), "seed": item.get("seed")})
    return json.dumps({"model": result.get("model", model), "images": images})


@mcp.tool()
async def generate_image(prompt: str, ctx: Context, model: str = "flux", size: str = "1024x1024", n: int = 1, seed: Optional[int] = None,
                         steps: Optional[int] = None, cfg: Optional[float] = None, negative_prompt: Optional[str] = None,
                         loras: Optional[list[dict]] = None) -> str:
    """Generate images; returns JSON with a download url (from the LLMS server) and the saved file path of each image, not the image data.

    Sends progress notifications (0-100 with a stage message) while it works; the percentage is an estimate from earlier requests.

    To keep a face, character or object from an existing picture use edit_image instead.

    model: flux (default, best quality, ~60 s) | juggernaut | realvis (SDXL, ~20 s). See list_models.
    size: WxH, 256-2048 each. n: 1-4 images. seed: for reproducible output.
    steps / cfg: sampler steps and guidance (defaults depend on the model).
    negative_prompt: what to avoid (SDXL models only).
    loras: up to 3 LoRA adapters, e.g. [{"name": "x.safetensors", "weight": 0.8}]; weight 0-2, default 0.8. Names come from
        list_loras and must match the model: family sdxl for juggernaut / realvis, family flux for flux.
    """
    body = {"prompt": prompt, "model": model, "size": size, "n": n, "response_format": "url"}
    for k, v in (("seed", seed), ("steps", steps), ("cfg", cfg), ("negative_prompt", negative_prompt), ("loras", loras)):
        if v is not None:
            body[k] = v
    return await _with_progress(ctx, model, n, size, _generate, body)


MAX_IMAGE_BYTES = 50 * 1024 * 1024      # same as the server's default upload limit


def _download(url: str) -> bytes:
    """A reference image from a url. The API key is only sent to the LLMS server itself."""
    for base in (_settings()[0], _public_url()):
        if url.startswith(f"{base}/v1/images/files/"):
            return _call("GET", url[len(base):]).content
    data = bytearray()
    try:
        with httpx.Client(timeout=60, follow_redirects=True, transport=_transport) as c, c.stream("GET", url) as r:
            r.raise_for_status()
            for chunk in r.iter_bytes():
                data += chunk
                if len(data) > MAX_IMAGE_BYTES:
                    raise RuntimeError(f"image at {url} is larger than 50 MB")
    except httpx.HTTPError as e:
        raise RuntimeError(f"cannot download the image from {url}: {e}")
    return bytes(data)


def _load_image(ref: str) -> tuple[str, bytes]:
    """(file name, content) of a reference given as url, data: URI, path on this machine or plain base64."""
    if ref.startswith(("http://", "https://")):
        return "image", _download(ref)
    if ref.startswith("data:"):
        ref = ref.partition(",")[2]
    elif len(ref) < 1024 and Path(ref).expanduser().is_file():
        file = Path(ref).expanduser()
        return file.name, file.read_bytes()
    try:
        data = base64.b64decode("".join(ref.split()), validate=True)
    except (binascii.Error, ValueError):
        data = b""
    if not data.startswith((b"\x89PNG", b"\xff\xd8\xff", b"RIFF")):
        raise RuntimeError(f"image not found: {ref[:80]!r} is not a url, base64 image or a file on the MCP server's machine")
    return "image", data


@mcp.tool()
def upload_image(image: Optional[str] = None) -> str:
    """Put a reference picture on the LLMS server and get a url to pass to edit_image (kept 24 h).

    If the picture is a file on YOUR machine, call this without arguments: it returns a curl command that uploads the
    file directly, without putting its content in the conversation. Run it, then use the "url" from its output.
    image: otherwise an http(s) url, data: URI / base64, or a file path on the MCP server's machine.
    """
    if not image:
        auth = ' -H "Authorization: Bearer $LLMS_API_KEY"' if _settings()[1] else ""
        return json.dumps({"upload_command": f'curl -sf{auth} -F file=@/path/to/picture.jpg {_public_url()}/v1/images/uploads'})
    name, data = _load_image(image)
    result = _call("POST", "/v1/images/uploads", files={"file": (name, data)}).json()
    result["url"] = f"{_public_url()}/v1/images/files/{result['url'].rsplit('/', 1)[-1]}"
    return json.dumps(result)


@mcp.tool()
async def edit_image(images: list[str], prompt: str, ctx: Context, size: str = "auto", n: int = 1,
                     seed: Optional[int] = None, loras: Optional[list[dict]] = None) -> str:
    """Make a new image from 1-3 reference images, keeping the face, character or objects shown in them.

    Returns JSON like generate_image (download url and saved path of each image) and sends progress notifications.

    images: 1-3 reference pictures (PNG/JPEG/WEBP), each one of:
        - an http(s) url, e.g. the url returned by generate_image or edit_image,
        - a "data:image/...;base64,..." URI or plain base64, for a picture you hold on your own machine,
        - a file path on the machine where this MCP server runs (not on yours).
        For a file on your machine prefer upload_image and pass the url it gives.
    prompt: what to change or what scene to make, e.g. "the same woman sitting in a Paris cafe, keep her face unchanged".
        With several references call them "image 1", "image 2", "image 3".
    size: "auto" (default, aspect ratio of the first reference) or WxH, 256-2048 each. n: 1-4 images.
    loras: up to 3 LoRA adapters of family qwen from list_loras, e.g. [{"name": "x.safetensors", "weight": 0.8}].
    """
    if not 1 <= len(images) <= 3:
        raise RuntimeError("send 1 to 3 images")
    files = [("image", await asyncio.to_thread(_load_image, ref)) for ref in images]
    data = {"prompt": prompt, "model": "qwen-edit", "size": size, "n": str(n), "response_format": "url"}
    if seed is not None:
        data["seed"] = str(seed)
    if loras:
        data["loras"] = json.dumps(loras)
    return await _with_progress(ctx, "qwen-edit", n, size, _edit, data, files)


async def _with_progress(ctx: Context, model: str, n: int, size: str, work, *args) -> str:
    """Runs work(*args) in a thread and reports estimated progress until it finishes."""
    try:
        expected, stage = await asyncio.to_thread(_plan, model, n, size)
    except RuntimeError:
        expected, stage = DEFAULT_SECONDS.get(model, 20) * n, "generating"
    await ctx.report_progress(0, 100, f"queued: {stage}")
    task = asyncio.ensure_future(asyncio.to_thread(work, *args))
    start = time.monotonic()
    while not task.done():
        await asyncio.wait({task}, timeout=1.0)
        elapsed = time.monotonic() - start
        if not task.done():       # never reaches 100 before the server answers
            left = max(0, round(expected - elapsed))
            note = f"{stage}, about {left} s left" if left else f"{stage}, taking longer than usual"
            await ctx.report_progress(min(95.0, round(elapsed / expected * 95, 1)), 100, note)
    result = task.result()
    await ctx.report_progress(100, 100, "done")
    return result


@mcp.tool()
def list_loras() -> str:
    """List the LoRA files installed on the server (family sdxl: generate_image with juggernaut or realvis; flux: generate_image with flux; qwen: edit_image).

    Each entry has id (file name), family, base_model (when the file says which model it was trained for) and size_mb.
    """
    body = _call("GET", "/v1/loras").json()
    return json.dumps({"loras": body["data"], "max_per_request": body["max_per_request"], "max_weight": body["max_weight"]})


@mcp.tool()
def delete_images(names: list[str]) -> str:
    """Delete generated or uploaded images from the server by file name (the last part of an image url, e.g. 1700_ab12.png).

    Cannot be undone. Returns which names were deleted and which were not found or invalid.
    """
    deleted, failed = [], {}
    for name in names:
        try:
            _call("DELETE", f"/v1/images/files/{quote(name, safe='')}")
            deleted.append(name)
        except RuntimeError as e:
            failed[name] = str(e)
    return json.dumps({"deleted": deleted, "failed": failed})


@mcp.tool()
def purge_images(kind: str = "generated", older_than_s: Optional[int] = None, confirm: bool = False) -> str:
    """Delete many images on the server at once. Cannot be undone, so ask the user first and then pass confirm=true.

    kind: generated (default) | uploads (reference photos sent for editing) | all.
    older_than_s: only files older than this many seconds (omit = every file of that kind).
    """
    body = {"kind": kind, "confirm": confirm}
    if older_than_s is not None:
        body["older_than_s"] = older_than_s
    return json.dumps(_call("POST", "/v1/images/purge", json=body).json())


@mcp.tool()
def list_models() -> str:
    """List the model ids the server offers (speech-to-text, image generation and qwen-edit for reference images)."""
    return json.dumps([m["id"] for m in _call("GET", "/v1/models").json()["data"]])


@mcp.tool()
def server_status() -> str:
    """Show whether the server is busy, how many requests wait for the GPU, what is loaded and the GPU memory use."""
    s = _call("GET", "/status").json()
    gpu = s.get("gpu") or {}
    return json.dumps({"busy": s["busy"], "queued": s["queued"], "max_queue": s["max_queue"], "uptime_s": s["uptime_s"],
                       "whisper_loaded": s["whisper"]["loaded"], "comfyui": s["comfyui"], "image_models": s["image_models"], "gpu": gpu})


@mcp.tool()
def unload_models(target: str = "all") -> str:
    """Free GPU memory. target: all | whisper | comfyui | comfyui_stop. Fails with 409 while a request is running."""
    return json.dumps(_call("POST", "/unload", json={"target": target}).json())


def main() -> None:
    p = argparse.ArgumentParser(description="MCP server for the LLMS media server")
    p.add_argument("--transport", choices=["stdio", "streamable-http"], default="stdio")
    p.add_argument("--host", default=os.environ.get("MEDIA_MCP_HOST", "127.0.0.1"))
    p.add_argument("--port", type=int, default=int(os.environ.get("MEDIA_MCP_PORT", "8790")))
    a = p.parse_args()
    configure_http(a.host, a.port)
    mcp.run(transport=a.transport)


def configure_http(host: str, port: int) -> None:
    """Set where the streamable-http transport listens.

    FastMCP turns on DNS-rebinding protection for localhost when it is created, so a later change of host alone
    still answers 421 to every request that names the machine by its LAN address. Bound to a non-loopback address,
    the server is meant to be reached by that address, so the localhost-only Host check is turned off.
    """
    mcp.settings.host, mcp.settings.port = host, port
    if host not in ("127.0.0.1", "localhost", "::1"):
        mcp.settings.transport_security = TransportSecuritySettings(enable_dns_rebinding_protection=False)


if __name__ == "__main__":
    main()
