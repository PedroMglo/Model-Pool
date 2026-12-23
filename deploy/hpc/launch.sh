#!/bin/sh
set -eu
umask 077

app="$HOME/.local/opt/hpc-mcp"
export HPC_HOME="$HOME/.local/share/hpc-mcp"
if [ -f "$HPC_HOME/private/providers.env" ]; then
    set -a
    # shellcheck source=/dev/null
    . "$HPC_HOME/private/providers.env"
    set +a
fi

cd "$app/current"
export PYTHONPATH="$PWD/src"
exec "$PWD/.venv/bin/python" -m scripts.hpc_mcp "$@"
