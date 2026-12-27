# ComfyUI configuration

Everything needed to rebuild the ComfyUI installation the server uses, kept under version control.

| Path | What |
|---|---|
| `workflows/*.json` | the pipelines the server runs (ComfyUI API format); the backend reads them on every request |
| `versions.env` | ComfyUI and custom node commits, Python and torch versions |
| `models.txt` | model files and where to download them (about 55 GB) |
| `config/` | ComfyUI settings, laid out as in `COMFY_DIR` |
| `setup.sh` | builds or updates `COMFY_DIR` from the above |

```bash
./comfyui/setup.sh                  # COMFY_DIR=... to install elsewhere, SKIP_MODELS=1 for code and config only
```

Stop the server before running it on a live installation: it switches ComfyUI to the pinned commits.
`setup.sh` does not overwrite an existing config file or model.

## Changing a pipeline

Edit the JSON (or load it in the ComfyUI UI by drag and drop, change it, and use *Export (API)*). Request values are
filled into fixed node ids (`backend/src/media_server/comfy/workflows.py`), so keep those ids:

| File | Nodes the server writes |
|---|---|
| `flux.json` | 4 prompt, 5 guidance, 7 size, 8 seed and steps, 10 file prefix |
| `sdxl.json` | 1 checkpoint, 2 prompt, 3 negative prompt, 4 size, 5 sampler, 7 file prefix |
| `qwen-edit.json` | 11-13 reference images (unused ones are removed), 30 prompt, 31 negative, 40 latent size, 50 sampler |

Model file names are part of the pipelines: change a name there and in `models.txt` together
(SDXL checkpoint names are in `workflows.py`).

## Updating versions

Change the commit in `versions.env`, run `setup.sh`, check that each model still generates, then commit.
