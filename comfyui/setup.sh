#!/usr/bin/env bash
# Installs ComfyUI as this server expects it: pinned versions, custom nodes, config and models.
#   ./comfyui/setup.sh                    # into $COMFY_DIR (default ~/ComfyUI), about 55 GB of models
#   SKIP_MODELS=1 ./comfyui/setup.sh      # code and config only
# Safe to run again: existing models and config files are kept. Code is checked out at the pinned commits.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
COMFY_DIR="${COMFY_DIR:-$HOME/ComfyUI}"
source "$HERE/versions.env"

checkout() {   # repo dir ref
    [ -d "$2/.git" ] || git clone "$1" "$2"
    git -C "$2" cat-file -e "$3^{commit}" 2>/dev/null || git -C "$2" fetch origin
    [ "$(git -C "$2" rev-parse HEAD)" = "$3" ] || git -C "$2" checkout -q "$3"
}

checkout "$COMFYUI_REPO" "$COMFY_DIR" "$COMFYUI_REF"
while read -r repo ref; do
    [ -n "$repo" ] && checkout "$repo" "$COMFY_DIR/custom_nodes/$(basename "$repo" .git)" "$ref"
done <<< "$CUSTOM_NODES"

PY="$COMFY_DIR/.venv/bin/python"
[ -x "$PY" ] || uv venv --python "$PYTHON_VERSION" "$COMFY_DIR/.venv"
uv pip install --python "$PY" $TORCH_PACKAGES --index-url "$TORCH_INDEX"
uv pip install --python "$PY" -r "$COMFY_DIR/requirements.txt"
for req in "$COMFY_DIR"/custom_nodes/*/requirements.txt; do
    uv pip install --python "$PY" -r "$req"
done

(cd "$HERE/config" && find . -type f) | while read -r f; do
    [ -e "$COMFY_DIR/$f" ] || install -D -m 644 "$HERE/config/$f" "$COMFY_DIR/$f"
done

[ "${SKIP_MODELS:-0}" = 1 ] && exit 0
grep -v -e '^#' -e '^$' "$HERE/models.txt" | while read -r path url; do
    file="$COMFY_DIR/models/$path"
    [ -s "$file" ] && continue
    mkdir -p "$(dirname "$file")"
    echo "downloading $path"
    curl -fL --retry 5 -C - -o "$file.part" "$url"
    mv "$file.part" "$file"
done
