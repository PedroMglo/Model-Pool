#!/usr/bin/env bash
# Explicit local admin setup; never run from MCP.
set -euo pipefail
cd "$(dirname "$0")/.."
DEPS_ONLY=0
if [[ "${1:-}" == --dependencies-only ]]; then DEPS_ONLY=1; shift; fi
HOME_DIR="${1:-${MODEL_POOL_HOME:-$HOME/.local/share/model-pool-mcp}}"
PROFILE="${2:-full}"
if [[ "$PROFILE" != full && "$PROFILE" != core && "$PROFILE" != documents && "$PROFILE" != code && "$PROFILE" != vision && "$PROFILE" != audio ]]; then
  echo "Profile must be full, core, documents, code, vision or audio" >&2; exit 2
fi
# Explicit external directories must already exist, to avoid creating files on
# an unmounted volume. The normal default can be created safely.
if [[ "$HOME_DIR" == "$HOME/.local/share/model-pool-mcp" ]]; then mkdir -p "$HOME_DIR"; fi
[[ -d "$HOME_DIR" ]] || { echo "Mount the SSD and create the chosen model directory first." >&2; exit 1; }
HOME_DIR="$(realpath "$HOME_DIR")"
case "$HOME_DIR" in
  /mnt/*|/media/*|/run/media/*)
    mount="$(findmnt -n -o TARGET -T "$HOME_DIR")"
    [[ "$mount" != / && "$mount" != /mnt && "$mount" != /run && "$mount" != /media && "$mount" != /run/media ]] || {
      echo "Missing external filesystem" >&2; exit 1;
    };;
esac
export MODEL_POOL_HOME="$HOME_DIR"
echo "Selected model filesystem:"
df -h "$HOME_DIR"
if [[ "$PROFILE" == full || "$PROFILE" == documents ]]; then
  if ! command -v tesseract >/dev/null; then
    echo "Missing system Tesseract. On Fedora run: sudo dnf install tesseract" >&2
    echo "Then rerun this script. No model downloads started." >&2
    exit 1
  fi
fi
command -v uv >/dev/null || { echo "Install uv first." >&2; exit 1; }
# Keep Python cache with local development tools when weights are external.
export UV_CACHE_DIR="${UV_CACHE_DIR:-$HOME/.local/share/model-pool-mcp/cache/uv}"
export UV_LINK_MODE=copy
mkdir -p "$UV_CACHE_DIR"
VENV="${MODEL_POOL_VENV:-.venv}"
PARENT="$(dirname "$VENV")"
[[ -d "$PARENT" ]] || { echo "Create the venv parent directory first" >&2; exit 1; }
# Conservative package allowance, separate from exact model-weight admission.
python3 - "$UV_CACHE_DIR" "$PARENT" "$PROFILE" <<'PY'
import os, shutil,sys
home, parent, profile = sys.argv[1:]
gib=1024**3
budget=(8 if profile in ("full","documents") else 2)*gib
if os.stat(home).st_dev == os.stat(parent).st_dev:
    if shutil.disk_usage(home).free < budget: raise SystemExit("Insufficient SSD space for dependency installation reserve.")
else:
    for path in (home,parent):
        if shutil.disk_usage(path).free < budget: raise SystemExit(f"Insufficient dependency space at {path}")
PY
[[ -x "$VENV/bin/python" ]] || uv venv --python 3.12 "$VENV"
if [[ "$DEPS_ONLY" == 0 ]]; then
  uv pip install --python "$VENV/bin/python" '.[onnx,install]'
  # Check entire weight profile BEFORE installing optional large dependencies.
  "$VENV/bin/model-pool" plan "$PROFILE"
fi
case "$PROFILE" in
  full) EXTRA=full ;;
  core) EXTRA=onnx,install ;;
  documents) EXTRA=onnx,install,documents,entities ;;
  code) EXTRA=onnx,install,code ;;
  vision) EXTRA=onnx,install,vision ;;
  audio) EXTRA=onnx,install,audio ;;
esac
uv pip install --torch-backend cpu --python "$VENV/bin/python" ".[$EXTRA]"
uv pip check --python "$VENV/bin/python"
if [[ "$DEPS_ONLY" == 0 ]]; then
  # Check again after dependencies; do not download if free space changed.
  "$VENV/bin/model-pool" install "$PROFILE"
else
  echo "Dependencies updated; existing model artifacts unchanged. No model downloads."
fi
"$VENV/bin/model-pool" status
echo "Use: MODEL_POOL_HOME=$HOME_DIR $VENV/bin/model-pool status (or --home before each command)."
