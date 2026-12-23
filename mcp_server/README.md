# LLMS MCP server

Lets an MCP client such as the Hermes agent use the LLMS server (Whisper transcription, FLUX/SDXL images, status).
It is a thin HTTP client of the LLMS API: it runs on the agent's machine, needs no GPU, and can reach the server over the network.

| Tool | What it does |
|---|---|
| `transcribe_audio(path, language?, prompt?, response_format="text")` | transcribes a local audio file |
| `generate_image(prompt, model="flux", size, n, seed, steps, cfg, negative_prompt)` | saves PNGs to `LLMS_OUT_DIR` and returns only a JSON with each image's download `url` and saved `path`, not the image data (keeps the agent context small) |
| `list_models()` | model ids offered by the server |
| `server_status()` | busy, queue, what is loaded, GPU memory |
| `unload_models(target="all")` | frees VRAM (`all`, `whisper`, `comfyui`, `comfyui_stop`) |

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
