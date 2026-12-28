# Configuration (`backend/.env`)

[Back to README](../README.md)

| Variable | Default | Meaning |
|---|---|---|
| `MEDIA_HOST`, `MEDIA_PORT` | 0.0.0.0, 8780 | bind address |
| `MEDIA_API_KEY` | empty | empty = no auth; otherwise `Authorization: Bearer <key>` is required (except `/health` and the UI page) |
| `WHISPER_MODEL` | large-v3 | Whisper model |
| `WHISPER_DEVICE`, `WHISPER_DEVICE_INDEX`, `WHISPER_COMPUTE` | auto, 0, auto | auto = CUDA GPU + float16 if present, else CPU + int8 |
| `WHISPER_IDLE_UNLOAD`, `COMFY_IDLE_STOP` | 600, 600 | idle seconds before freeing |
| `COMFY_DIR`, `COMFY_PORT`, `COMFY_ARGS` | ~/ComfyUI, 8189, empty | ComfyUI location, port, extra args (e.g. `--cpu`) |
| `IMAGE_TIMEOUT` | 600 | max seconds per image |
| `FLUX_STEPS`, `FLUX_GUIDANCE` | 20, 3.5 | FLUX steps and guidance used when a request sends no `steps` / `cfg` |
| `IMAGE_RETENTION_DAYS` | 0 | generated images older than this many days are deleted (checked at start and on image requests); 0 = keep, uploads always expire after 24 h |
| `MEDIA_MAX_UPLOAD_MB` | 50 | audio upload size limit; larger files get `413` (0 = unlimited) |
| `MEDIA_MAX_QUEUE` | 5 | requests allowed to wait for the GPU; more get `503` with `Retry-After: 30` (0 = unlimited) |
| `WHISPER_LOG_TEXT` | 1 | 0 = keep recording text out of the logs |
| `LOG_MAX_BYTES`, `LOG_BACKUPS` | 2000000, 0 | a log file is emptied at 2 MB (0 copies); set `LOG_BACKUPS=N` to keep N rotated copies instead |
