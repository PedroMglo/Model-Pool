#!/usr/bin/env bash
set -euo pipefail
umask 077

app="$HOME/.local/opt/model-pool-mcp"
export MODEL_POOL_HOME="${MODEL_POOL_HOME:-$HOME/.local/share/model-pool-mcp}"
[[ $EUID != 0 ]] || { echo 'Install as the SSH deployment user.' >&2; exit 1; }
case "${1:-}" in
    install) [[ $# == 4 && $2 =~ ^[0-9a-f]{40}$ && $3 =~ ^[0-9a-f]{64}$ ]] ;;
    rollback) [[ $# == 2 && $2 =~ ^[0-9a-f]{40}\.[0-9a-f]{64}$ ]] ;;
    *) echo "Usage: $0 install REVISION SHA256 ARCHIVE | rollback RELEASE" >&2; exit 2 ;;
esac

install -d -m 700 "$app"/{bin,releases,incoming}
if [[ $MODEL_POOL_HOME == "$HOME/.local/share/model-pool-mcp" ]]; then
    mkdir -p -- "$MODEL_POOL_HOME"
fi
[[ -d $MODEL_POOL_HOME ]]
exec 9>"$app/deploy.lock"
flock -x 9

entry="$app/bin/model-pool-mcp"
link=../current/launch.sh
if [[ -L $entry ]]; then
    [[ $(readlink -- "$entry") == "$link" ]]
elif [[ -e $entry ]]; then
    echo "The launch path belongs to an existing installation." >&2
    exit 1
fi
if [[ -e $app/current && ! -L $app/current ]]; then
    echo "Current release path is not a symbolic link." >&2
    exit 1
fi

if [[ $1 == install ]]; then
    python3 -c 'import platform, sys; sys.exit(not (platform.system() == "Linux" and platform.machine() == "x86_64" and sys.version_info[:2] == (3, 13)))'
    revision=$2
    digest=$3
    archive=$4
    printf '%s  %s\n' "$digest" "$archive" | sha256sum --check --status
    [[ $(tar -xOf "$archive" revision) == "$revision" ]]
    id="$revision.$digest"
    release="$app/releases/$id"
    if [[ ! -f $release/.ready ]]; then
        if [[ -e $release ]]; then
            failed=$(mktemp -d "$app/incoming/failed.XXXXXXXX")
            mv -T -- "$release" "$failed/release"
        fi
        mkdir "$release"
        tar --no-same-owner -xf "$archive" -C "$release"
        chmod 0700 "$release/launch.sh" "$release/install.sh"
        python3 -m venv "$release/.venv"
        wheels=("$release"/wheels/model_pool_mcp-*.whl)
        [[ ${#wheels[@]} == 1 && -f ${wheels[0]} ]]
        "$release/.venv/bin/python" -m pip --isolated --disable-pip-version-check install \
            --quiet --no-index --no-deps --only-binary=:all: --find-links "$release/wheels" \
            -r "$release/requirements-linux-cp313.lock" "${wheels[0]}"
        "$release/.venv/bin/python" -m pip --isolated check
    fi
else
    id=$2
    release="$app/releases/$id"
    [[ -f $release/.ready ]]
fi

# Check the candidate directly. Existing sessions keep their own executable path.
# The MCP settings loader probes its working directory for a dotenv file.
(cd -- "$release" && "$release/.venv/bin/python" "$release/smoke.py" "$release/launch.sh")
printf '%s\n' "$id" > "$release/.ready"
previous=$(readlink -- "$app/current" || true)
pending=$(mktemp -d "$app/incoming/activate.XXXXXXXX")
trap 'rm -f -- "$pending/current"; rmdir -- "$pending"' EXIT
ln -s -- "releases/$id" "$pending/current"
if [[ ! -L $entry ]]; then
    ln -s -- "$link" "$entry"
fi
mv -Tf -- "$pending/current" "$app/current"
printf 'release=%s\nprevious=%s\ncommand=%s\n' "$id" "$previous" "$entry"
