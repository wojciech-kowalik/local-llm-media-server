# LLMS MCP server

Lets an MCP client such as the Hermes agent use the LLMS server (Whisper transcription, FLUX/SDXL images, editing from reference photos, status).
It is a thin HTTP client of the LLMS API: it runs on the agent's machine, needs no GPU, and can reach the server over the network.

| Tool | What it does |
|---|---|
| `transcribe_audio(path, language?, prompt?, response_format="text")` | transcribes a local audio file |
| `generate_image(prompt, model="flux", size, n, seed, steps, cfg, negative_prompt, loras)` | saves PNGs to `LLMS_OUT_DIR` and returns only a JSON with each image's download `url` and saved `path`, not the image data (keeps the agent context small); sends a progress notification every second while it works |
| `edit_image(images, prompt, size="auto", n, seed, loras)` | new image from 1-3 reference images (keeps face / objects); each image is an http(s) url, a `data:` URI / base64, or a file path on the MCP machine; same result and progress as `generate_image` |
| `upload_image(image?)` | without arguments returns a `curl` command that uploads a file from the agent's machine; with a url / base64 / server path uploads it. Gives a url for `edit_image`, valid 24 h |
| `list_loras()` | LoRA files installed on the server (names for `generate_image(loras=[{"name", "weight"}])`, family `sdxl` or `flux` to match the model, `qwen` for `edit_image`; max 3) |
| `delete_images(names)` | deletes generated or uploaded images by file name (last part of the image url); reports what was deleted and what failed |
| `purge_images(kind="generated", older_than_s?, confirm=false)` | bulk delete (`generated`, `uploads`, `all`); refused by the server unless `confirm=true`, so the agent asks the user first |
| `list_models()` | model ids offered by the server |
| `server_status()` | busy, queue, what is loaded, GPU memory |
| `unload_models(target="all")` | frees VRAM (`all`, `whisper`, `comfyui`, `comfyui_stop`) |

## How the agent talks to the server

```mermaid
sequenceDiagram
    participant A as Agent (Hermes)
    participant M as MCP server (:8790)
    participant L as LLMS server (:8780)
    participant G as GPU (Whisper / ComfyUI)

    A->>M: initialize
    M-->>A: session id + capabilities
    A->>M: tools/list
    M-->>A: transcribe_audio, generate_image, edit_image, upload_image, list_models, server_status, unload_models
    A->>M: tools/call generate_image {prompt, model, size, ...}
    M->>L: POST /v1/images/generations (Bearer key)
    L->>G: queue job, load model if needed
    G-->>L: PNG
    L-->>M: image url on the LLMS server
    M->>L: GET /v1/images/files/name.png
    L-->>M: PNG (saved to LLMS_OUT_DIR)
    M-->>A: JSON with url, path and seed (no image data)
    A->>L: GET url (optional, to download the image)
    L-->>A: PNG
```

- The agent speaks MCP (JSON-RPC over HTTP, transport `streamable-http`) to the MCP server on port 8790, or over stdio when it starts the server as a child process.
- On connect the agent runs `initialize` and `tools/list`, so it learns the seven tools and their parameters from the server itself.
- When the model decides to use a tool, the agent sends `tools/call`; the MCP server turns it into a plain HTTP request to the LLMS API and adds the API key if one is set.
- The LLMS server queues the request on its single GPU (a full queue gives `503` with a retry time), loads the model if it is not in VRAM and runs the job. It cannot tell the MCP server from any other HTTP client.
- Errors from the LLMS server (`400`, `409`, `503`, `504`, ...) come back to the agent as a tool error with the server's message.
- While `generate_image` runs it sends MCP `notifications/progress` every second (0-100 and a message such as `generating, about 12 s left`), if the agent asked for progress by sending a `progressToken`. The percentage is an estimate from the median time of earlier requests with the same model, size and `n` (plus about 15 s when ComfyUI must start), never 100 before the server answers; the LLMS API has no real step progress.
- `generate_image` returns only text: a JSON with each image's download `url` and the `path` of the copy saved on the MCP machine. The PNG itself is not sent, so it does not fill the agent's context. The agent downloads the `url` only if it needs the file (the url needs the Bearer key when auth is on).
- The MCP endpoint has no auth of its own, so bind it to `127.0.0.1` or a trusted network.

## Setup

```bash
uv venv --python 3.12 mcp_server/.venv && uv pip install --python mcp_server/.venv/bin/python -r mcp_server/requirements.txt
```

| Variable | Default | |
|---|---|---|
| `LLMS_URL` | `http://localhost:8780` | address of the LLMS server |
| `LLMS_API_KEY` | empty | the server's `MEDIA_API_KEY`, if auth is on |
| `LLMS_TIMEOUT` | 600 | seconds to wait for a response (FLUX takes about 60 s) |
| `LLMS_PUBLIC_URL` | address the server reports | address used in image download urls; set it if agents reach the server under another name |
| `LLMS_OUT_DIR` | `~/llms-images` | where generated images are saved |

## Connect Hermes

Add to `~/.hermes/config.yaml` (adjust the paths and URL), then restart Hermes:

```yaml
mcp_servers:
  llms:
    command: /path/to/local-llm-media-server/mcp_server/.venv/bin/python
    args: [/path/to/local-llm-media-server/mcp_server/llms_mcp.py]
    env:
      LLMS_URL: http://<server-ip>:8780
      LLMS_API_KEY: <key, if auth is on>
```

For a client that wants a URL instead of a subprocess, run `python llms_mcp.py --transport streamable-http --port 8790`
and point it at `http://<host>:8790/mcp`. That endpoint has no auth of its own, so keep it on `127.0.0.1` (the default) or a trusted network.

To reach it from another machine, for example by running it on the GPU server next to LLMS, bind it to the network:

```bash
LLMS_URL=http://localhost:8780 mcp_server/.venv/bin/python mcp_server/llms_mcp.py --transport streamable-http --host 0.0.0.0 --port 8790
```

and give Hermes the URL instead of a command:

```yaml
mcp_servers:
  llms:
    url: http://<server-ip>:8790/mcp
```

Then `generate_image` saves its PNGs, and `transcribe_audio` reads its audio, on the machine where the MCP server runs, not on the agent's.

## Start with the server

`backend/run.sh` starts the MCP server (HTTP, port 8790) next to the backend; `MEDIA_MCP=0` in `.env` turns that off.
Under systemd install the unit, it follows the main service (start, stop, restart):

```bash
cp mcp_server/llms-mcp.service ~/.config/systemd/user/ && systemctl --user daemon-reload && systemctl --user enable --now llms-mcp
```

It reads `backend/.env`: `MEDIA_MCP_HOST` (default `127.0.0.1`; `0.0.0.0` lets another machine connect), `MEDIA_MCP_PORT` (8790),
and it reuses `MEDIA_PORT` and `MEDIA_API_KEY` for `LLMS_URL` and `LLMS_API_KEY`. With `0.0.0.0` anyone on the network can use the tools
without a key, even when `MEDIA_API_KEY` is set, so only do that on a trusted network.

## Tests

```bash
mcp_server/.venv/bin/python -m unittest discover -s mcp_server/tests
```
