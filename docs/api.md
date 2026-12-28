# API

[Back to README](../README.md)

| Method | Path | Description |
|---|---|---|
| POST | `/v1/audio/transcriptions` | transcription (multipart) |
| POST | `/v1/images/generations` | image generation (JSON) |
| POST | `/v1/images/edits` | new image from 1-3 reference images (multipart) |
| POST | `/v1/images/uploads` | store a reference image (multipart `file`) for 24 h, returns `{"url", "expires_in_s"}`; at most 100 are kept |
| GET | `/v1/images/files/{name}` | download an image made with `response_format=url` |
| DELETE | `/v1/images/files/{name}` | delete one generated or uploaded image: `204`, `400` invalid name, `404` unknown |
| POST | `/v1/images/purge` | bulk delete, JSON `{"kind": "generated\|uploads\|all", "older_than_s": 3600, "confirm": true}`; `422` without `confirm: true`; returns `{"deleted", "names"}` |
| GET | `/v1/loras` | LoRA files (`.safetensors`) in `ComfyUI/models/loras/sdxl/` and `loras/qwen/` (`family`), with `base_model` when the file says it |
| GET | `/v1/models` | `whisper-1`, `large-v3`, `flux`, `juggernaut`, `realvis`, `qwen-edit`, each with `description` and `capabilities` |
| GET | `/status` | uptime, busy, counters, Whisper/ComfyUI state (ComfyUI: `last_model` and `last_loras` of the last workflow), `gpu` and `gpus`, `system` (CPU name, threads, load; RAM; read from `/proc`) |
| GET | `/logs/whisper?n=50`, `/logs/images?n=50` | recent requests (newest first, max 200 and 20 KB per response, restored from the log files after a restart) |
| GET | `/logs/{whisper,server,comfyui}/tail?n=200` | log tail |
| POST | `/unload` | `{"target": "all\|whisper\|comfyui\|comfyui_stop"}`; `409` while busy |
| GET | `/health` | `{"status":"ok"}`, no key needed |

With auth on, a missing or wrong key gives `401 {"detail": "invalid or missing API key"}`.

**Transcriptions** fields: `file` (required), `language` (auto by default), `prompt`, `temperature` (0),
`response_format` = `json` (default) | `text` | `srt` | `vtt` | `verbose_json`; `model` is ignored. Bad audio gives `400`, a file over the upload limit `413`.

```bash
curl -s http://localhost:8780/v1/audio/transcriptions -H "Authorization: Bearer $KEY" -F file=@recording.wav -F language=pl
```

**Images** fields: `prompt` (required), `model` (`flux` default | `juggernaut` | `realvis`; unknown names fall back to `flux`), `n` 1-4,
`size` `WxH` (256-2048, default 1024x1024), `response_format` `b64_json` (default) | `url`. Extensions (pass via `extra_body` in the `openai` library):
`seed`, `steps` (1-150; 20 flux / 28 SDXL), `cfg` (above 0, max 30; 3.5 / 5.0), `negative_prompt` (SDXL only), `loras` (SDXL here: `[{"name": "x.safetensors", "weight": 0.8}]`, max 3, weight 0-2, names from `GET /v1/loras`; an unknown name, bad weight, a LoRA trained for another base model, or `loras` with flux is `422`). Response: `{"created", "model", "data": [{"b64_json" | "url", "seed"}]}`.
The history (`/logs/images`) records the `steps` and `cfg` that really ran and the `loras` used; entries whose files were deleted list them in `deleted`. How to install and use them: [loras.md](loras.md). LoRA files go to `ComfyUI/models/loras/sdxl/` (for `juggernaut`, `realvis`) or `loras/qwen/` (for edits); files directly in `loras/` are ignored. They are not part of this repo.
Errors: `400` bad parameters, `422` missing prompt or bad `loras`, `502` ComfyUI crashed, `503` queue full, `504` timeout. On an RTX 3060 SDXL takes about 20 s and FLUX and `qwen-edit` about 60 s per image (+15 s if ComfyUI must start).

**Edits** (keep a face, character or object from reference photos) use Qwen-Image-Edit 2511 (`qwen-edit`; any other `model` name maps to it). Multipart fields: `image` (1-3 files, PNG/JPEG/WEBP, repeat the field or send `image[]`), `prompt` (what to change; with several images call them "image 1", "image 2"), `size` (`auto` default = aspect ratio of the first image at about 1 MP, or `WxH`), `n`, `response_format`, `seed`, `steps` (4), `cfg` (1.0). `loras` (optional, max 3) is a JSON string such as `[{"name": "x.safetensors", "weight": 0.8}]` with `qwen` family names; they are applied after the built-in Lightning LoRA. `mask` is not supported. Uploaded images are deleted from ComfyUI after the request; results are kept like other generated images.

```bash
curl -s http://localhost:8780/v1/images/edits -H "Authorization: Bearer $KEY" \
  -F image=@me.jpg -F image=@jacket.jpg -F response_format=url \
  -F prompt="The person from image 1 wearing the jacket from image 2, walking in Paris. Keep the face unchanged."
```

It needs the ComfyUI-GGUF custom node and these files in `COMFY_DIR/models` (about 23 GB):

| Folder | File | From (huggingface.co) |
|---|---|---|
| `unet/` | `qwen-image-edit-2511-Q4_K_M.gguf` | `unsloth/Qwen-Image-Edit-2511-GGUF` |
| `text_encoders/` | `qwen_2.5_vl_7b_fp8_scaled.safetensors` | `Comfy-Org/Qwen-Image_ComfyUI`, `split_files/text_encoders/` |
| `vae/` | `qwen_image_vae.safetensors` | `Comfy-Org/Qwen-Image_ComfyUI`, `split_files/vae/` |
| `loras/qwen/` | `Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors` | `lightx2v/Qwen-Image-Edit-2511-Lightning` |

```python
from openai import OpenAI
c = OpenAI(base_url="http://localhost:8780/v1", api_key="none")   # any non-empty text while auth is off
c.audio.transcriptions.create(model="whisper-1", file=open("recording.wav", "rb"), language="pl")
c.images.generate(model="flux", prompt="red fox in snow", extra_body={"seed": 42, "steps": 25})
c.images.edit(model="qwen-edit", image=[open("me.jpg", "rb")], prompt="same person as an astronaut")
```
