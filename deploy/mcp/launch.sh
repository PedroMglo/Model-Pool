#!/bin/sh
set -eu
umask 077
release=$(dirname -- "$(readlink -f -- "$0")")
export MODEL_POOL_HOME="${MODEL_POOL_HOME:-$HOME/.local/share/model-pool-mcp}"
export PYTHONNOUSERSITE=1
unset PYTHONHOME PYTHONPATH MODEL_POOL_OLLAMA_PORT
if [ "$#" -eq 0 ]; then
    exec "$release/.venv/bin/model-pool-mcp"
fi
case $1 in
    grant|revoke|status|verify)
        exec "$release/.venv/bin/model-pool" "$@"
        ;;
    *)
        echo 'Usage: model-pool-mcp [grant PATH | revoke REF | status | verify MODEL]' >&2
        exit 2
        ;;
esac
