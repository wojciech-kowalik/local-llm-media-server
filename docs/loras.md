# LoRAs

[Back to README](../README.md)

A LoRA is a small add-on file that changes how a model draws: a style, lighting, a camera angle. You choose them per request.

| Model | LoRAs | Folder in `COMFY_DIR/models` | Endpoint |
|---|---|---|---|
| `juggernaut`, `realvis` | SDXL 1.0 | `loras/sdxl/` | `POST /v1/images/generations` |
| `qwen-edit` | Qwen-Image-Edit (2511 preferred) | `loras/qwen/` | `POST /v1/images/edits` |
| `flux` (default) | FLUX.1-dev | `loras/flux/` | `POST /v1/images/generations` |

## Installing

1. Download a `.safetensors` file made for that model. SD 1.5, SD3 and FLUX.2 LoRAs do not work.
2. Put it in `loras/sdxl/`, `loras/flux/` or `loras/qwen/`. Files directly in `loras/` and in deeper subfolders are ignored.
3. No restart is needed. Check the list:

```bash
curl -s http://localhost:8780/v1/loras -H "Authorization: Bearer $KEY"
```

`id` is the name to send, `family` says which folder it came from, and `base_model` is filled only when the file says it.
The Lightning LoRA in `loras/qwen/` is part of `qwen-edit`: it is always applied and is not listed.

## Using

At most 3 per request, weight 0-2 (default 0.8). Negative weights are refused. Many LoRAs need trigger words in the prompt; read the model page.

Generation (`juggernaut` or `realvis`):

```bash
curl -s http://localhost:8780/v1/images/generations -H "Authorization: Bearer $KEY" -H "Content-Type: application/json" -d '{
  "model": "juggernaut", "prompt": "a blacksmith in a dark workshop, photograph", "seed": 12345, "response_format": "url",
  "loras": [{"name": "sd_xl_offset_example-lora_1.0.safetensors", "weight": 1.2}]
}'
```

Edit (`loras` is a JSON string in the multipart form):

```bash
curl -s http://localhost:8780/v1/images/edits -H "Authorization: Bearer $KEY" \
  -F image=@scooter.png -F response_format=url \
  --form-string 'prompt=<sks> back view elevated shot medium shot' \
  --form-string 'loras=[{"name": "qwen-image-edit-2511-multiple-angles-lora.safetensors", "weight": 0.9}]'
```

Use `--form-string` for the prompt: with `-F` curl reads a value starting with `<` as a file.

Python (`openai` library):

```python
import json
from openai import OpenAI
c = OpenAI(base_url="http://localhost:8780/v1", api_key="none")   # any non-empty text while auth is off

c.images.generate(model="realvis", prompt="portrait, photograph",
                  extra_body={"loras": [{"name": "add-detail-xl.safetensors", "weight": 0.8}]})
c.images.edit(model="qwen-edit", image=[open("drawing.png", "rb")],
              prompt="change the picture 1 to realistic photograph, a woman in a cafe",
              extra_body={"loras": json.dumps([{"name": "anything2real_2601_A_final_patched.safetensors"}])})
```

Agents use the MCP tools: `list_loras()`, then `generate_image(..., loras=[...])` or `edit_image(..., loras=[...])`.

The dashboard shows the LoRAs of the last ComfyUI job in the **ComfyUI** section of the Models card, and `/logs/images` records them per request.

## Examples that were tried

These files are not part of this repo. Check the license on each page before using the results.

| File | Family | Effect | Prompt | Seen in a test |
|---|---|---|---|---|
| [add-detail-xl](https://huggingface.co/PvDeep/Add-Detail-XL) | sdxl | more detail | | little visible gain with Juggernaut |
| [sd_xl_offset_example-lora_1.0](https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0) | sdxl | contrast, light | | deeper blacks in dark scenes; changes the mood of bright ones |
| [Multiple-Angles](https://huggingface.co/fal/Qwen-Image-Edit-2511-Multiple-Angles-LoRA) | qwen | camera angle | `<sks> [azimuth] [elevation] [distance]` | follows "elevated" more closely; plain `qwen-edit` also does it |
| [Anything2Real](https://huggingface.co/lrzjason/Anything2Real) | qwen | drawing or render to photo | `change the picture 1 to realistic photograph, [description]` | a bit more contrast than plain `qwen-edit` |
| [realism (ComfyUI version)](https://huggingface.co/XLabs-AI/flux-lora-collection), `realism_lora_comfy_converted.safetensors` | flux | more natural, muted photo look | | visible at 0.8 and 1.2; also changes the composition |

To judge a LoRA, send the same request with and without it, with the same `seed`.

## Errors

`422`: unknown name for that model (check `family` in `/v1/loras`), weight out of range, more than 3, or a LoRA trained for another base model.
A file that does not say its base model cannot be checked: in the wrong folder it may do nothing or fail the generation.

A file in a format ComfyUI does not read is **not** an error: the image is generated without it. Look for `lora key not loaded` in
`backend/logs/comfyui.log`. This happens with the original XLabs FLUX files; use their `_comfy_converted` versions.
