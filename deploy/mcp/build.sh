#!/usr/bin/env bash
set -euo pipefail

[[ $# == 1 ]] || { echo "Usage: $0 OUTPUT_DIRECTORY" >&2; exit 2; }
source_dir=$(git -C "$(dirname -- "$0")" rev-parse --show-toplevel)
cd "$source_dir"
revision=$(git rev-parse HEAD)
[[ -z $(git status --porcelain) ]] || { echo "Build a clean checkout." >&2; exit 1; }
python3 -c 'import platform, sys; sys.exit(not (platform.system() == "Linux" and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 13)))'

mkdir -p "$1"
output=$(realpath -- "$1")
[[ ! -e $output/mcp-vps.tar && ! -e $output/mcp-vps.tar.sha256 ]]
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
mkdir "$stage/wheels"
printf '%s\n' "$revision" > "$stage/revision"
cp deploy/mcp/{install.sh,launch.sh,smoke.py,requirements-linux-cp313.lock} "$stage/"
python3 - "$stage/smoke-native.pdf" <<'PY'
import sys
from pathlib import Path

from scripts.make_test_documents import make_native_pdf

make_native_pdf(Path(sys.argv[1]))
PY
python3 -m pip --disable-pip-version-check wheel --only-binary=:all: \
    --wheel-dir "$stage/wheels" --no-deps .
python3 -m pip --disable-pip-version-check download --only-binary=:all: \
    --dest "$stage/wheels" --no-deps -r deploy/mcp/requirements-linux-cp313.lock

# Only the application, offline wheels, deployment files and the synthetic smoke fixture are packaged.
tar -C "$stage" -cf "$output/mcp-vps.tar" \
    revision install.sh launch.sh smoke.py smoke-native.pdf requirements-linux-cp313.lock wheels
(cd "$output" && sha256sum mcp-vps.tar > mcp-vps.tar.sha256)
