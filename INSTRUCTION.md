# local-llm-media-server: user guide

Short name: **LLMS** (local-llm-media-server). The dashboard header shows `LLMS`.

One server, OpenAI-compatible API: speech recognition (Whisper large-v3) and image generation (ComfyUI: FLUX, Juggernaut XL, RealVisXL) and editing from reference photos that keeps faces and objects (Qwen-Image-Edit).
API reference and all settings: `README.md`. Hermes configuration: the Hermes agent section below.

- Address: `http://192.168.5.73:8780/v1` (from this machine also `http://localhost:8780/v1`)
- Authentication: off by default. To require a key set `MEDIA_API_KEY` in `~/local-llm-media-server/backend/.env`, restart, and send `Authorization: Bearer <key>` (add it to the `curl` examples below).
- One GPU (auto-detected), so GPU tasks run one at a time.

## Start and stop

Runs as a systemd user service, started with the system.

```bash
systemctl --user status|start|stop|restart local-llm-media-server     # restart also stops ComfyUI
curl -s localhost:8780/health                                # {"status":"ok"} when running
```

Without systemd: `cd ~/local-llm-media-server/backend && ./run.sh`. After any `.env` change: restart the service.
Whisper loads on the first recording (unloads after 10 min idle); ComfyUI starts on the first image (stops after 10 min idle; the Free VRAM bar counts down to it),
so the first request after a pause is a dozen or so seconds slower.

## Image models

| `model` | Model | Time | Use |
|---|---|---|---|
| `flux` (default) | FLUX.1-dev Q8_0 | ~60 s | best quality, good with text |
| `juggernaut` | Juggernaut XL v9 | ~20 s | fast, general purpose |
| `realvis` | RealVisXL V5.0 | ~20 s | photorealism, portraits |
| `qwen-edit` | Qwen-Image-Edit 2511 | ~60 s | new image from 1-3 reference photos (`/v1/images/edits`) |

Unknown names (e.g. `dall-e-3`) give `flux`. Size `WxH`, each side 256-2048.

### Editing with reference photos (`qwen-edit`)

Send 1-3 photos and say what should happen; the face, character and objects are kept:

```bash
curl -s http://192.168.5.73:8780/v1/images/edits -F image=@me.jpg -F response_format=url \
  -F prompt="The same person as an astronaut on the Moon, keep the face unchanged"
```

Best results: a sharp, well lit, front-facing photo, and a prompt that names what must stay the same. With several photos call them "image 1", "image 2". The first run after a pause is slower (the model is large).

## Dashboard

Open `http://192.168.5.73:8780/`. It shows GPU memory and temperature, Whisper/ComfyUI state, CPU and RAM, transcription and image
history, and a log viewer. On a phone the System / GPU / Models cards and the VRAM buttons are the **Status** tab, next to History and Logs. You can also install it as an app named LLMS: Android Chrome > menu > *Install app* (needs HTTPS, otherwise it only adds a shortcut), iOS Safari > Share > *Add to Home Screen*.
The buttons free VRAM (refused while a request is running; everything reloads on the next request):

| Button | Effect |
|---|---|
| Unload Whisper | drops the Whisper model |
| Free ComfyUI models | ComfyUI releases its models, the process keeps running |
| Stop ComfyUI | stops the process; frees the most VRAM |
| Unload everything | both of the above for Whisper and ComfyUI |

## Usage

```bash
# transcription (formats: json, text, srt, vtt, verbose_json)
curl -s http://localhost:8780/v1/audio/transcriptions -F file=@recording.wav -F language=pl

# image (base64 saved to a file; "response_format":"url" returns a link instead)
curl -s http://localhost:8780/v1/images/generations -H "Content-Type: application/json" \
  -d '{"prompt":"red fox in snow","model":"juggernaut","size":"1216x832"}' \
  | python3 -c "import sys,json,base64; open('image.png','wb').write(base64.b64decode(json.load(sys.stdin)['data'][0]['b64_json']))"
```

Extra image fields: `seed`, `steps`, `cfg`, `negative_prompt` (SDXL only), `n` (1-4).

```python
from openai import OpenAI
c = OpenAI(base_url="http://192.168.5.73:8780/v1", api_key="none")      # any non-empty text while auth is off
c.audio.transcriptions.create(model="whisper-1", file=open("recording.wav", "rb"), language="pl")
c.images.generate(model="flux", prompt="red fox in snow", extra_body={"seed": 42})
```

## Hermes agent (not tested with Hermes itself; check after deployment)

`~/.hermes/.env`:

```bash
STT_OPENAI_BASE_URL=http://192.168.5.73:8780/v1
VOICE_TOOLS_OPENAI_KEY=none      # the real MEDIA_API_KEY if auth is on
MEDIA_API_KEY=none
```

`~/.hermes/config.yaml`:

```yaml
stt:
  enabled: true
  provider: "openai"             # not "local"
  language: "pl"
  openai: {model: "whisper-1", timeout: 120, max_retries: 1}
image_gen:
  provider: "openai"
  openai:
    base_url: "http://192.168.5.73:8780/v1"
    key_env: "MEDIA_API_KEY"
    model: "flux"                # flux | juggernaut | realvis
```

Notes: prefer `flux` (Hermes asks for 1536x1024; SDXL models suit about 1024x1024). Hermes cannot pass `seed`/`steps`/`cfg`/`negative_prompt`. A FLUX image takes 60-80 s, so allow for that in tool timeouts; the first recording after a pause is slower because Whisper reloads.

## Logs

In `~/local-llm-media-server/backend/logs/`, capped at 2 MB each (a file is emptied when full): `whisper.log` (every transcription, chmod 600), `images.log` (every image request),
`server.log` (HTTP requests, errors), `comfyui.log`. Recent requests: `GET /logs/whisper?n=50`, `GET /logs/images?n=50`; state: `GET /status`.
Keep recording text out of the logs with `WHISPER_LOG_TEXT=0`. With no key and `MEDIA_HOST=0.0.0.0`, anyone on the network can use the server
and read the logs; `MEDIA_HOST=127.0.0.1` limits it to this machine.

## Troubleshooting

| Symptom | What to check |
|---|---|
| `401 invalid or missing API key` | `MEDIA_API_KEY` is set: send the `Authorization: Bearer <key>` header (the `Bearer ` scheme is required) |
| `429 too many failed attempts` | 10 wrong keys within a minute from your IP: wait for `Retry-After` seconds, then use the correct key |
| Connection refused | `systemctl --user status local-llm-media-server`, `logs/server.log` |
| `502` on an image | `logs/comfyui.log` (ComfyUI did not start or crashed) |
| `504` on an image | generation over `IMAGE_TIMEOUT` (600 s) or slow ComfyUI start |
| `503 server is busy` | the GPU queue is full (`MEDIA_MAX_QUEUE`, default 5): wait and retry |
| `413 audio file is larger than ...` | recording over `MEDIA_MAX_UPLOAD_MB` (default 50 MB): shorten or split it |
| `400 transcription failed` | damaged or unsupported audio file |
| First request very slow | normal after a pause (model loading); also check `nvidia-smi` for other GPU users |
| Out of VRAM | a ComfyUI started by hand (port 8188) holds VRAM, close it |

## Tests

```bash
cd ~/local-llm-media-server/backend && .venv/bin/python -m unittest discover tests -p test_units.py    # offline
python backend/tests/test_openai_client.py [--skip-flux]       # end to end; needs a running server and `pip install openai` (separate venv)
```

Requires ComfyUI in `~/ComfyUI` with the models (guide: `~/ComfyUI/INSTRUCTION.md`).
