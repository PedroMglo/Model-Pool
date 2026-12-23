#!/usr/bin/env bash
set -Eeuo pipefail
umask 077

commit=$1
digest=$2
archive=$3
app="$HOME/.local/opt/hpc-mcp"
data="$HOME/.local/share/hpc-mcp"
unit=hpc-dashboard.service
unit_dir="$HOME/.config/systemd/user"
release="$app/releases/$commit"
receipt="$(dirname -- "$archive")"

install -d -m 700 "$app/bin" "$app/releases" "$data" "$data/private"
mkdir -p "$unit_dir"
exec 9>"$app/deploy.lock"
flock -x 9
systemctl --user show-environment >/dev/null

if [[ -f $release/.source-sha256 ]]; then
    [[ $(<"$release/.source-sha256") == "$digest" ]]
else
    if [[ -d $release ]]; then
        mv -T -- "$release" "$receipt/failed-release"
    fi
    mkdir -m 700 "$release"
    tar --no-same-owner -xzf "$archive" -C "$release"
    python3 -m venv "$release/.venv"
    "$release/.venv/bin/python" -m pip --disable-pip-version-check install \
        --no-cache-dir --no-deps -r "$release/deploy/hpc/requirements-vps.lock" \
        > "$receipt/pip.log" 2>&1 || { tail -n 15 "$receipt/pip.log" >&2; exit 1; }
    "$release/.venv/bin/python" -m pip check
    printf '%s\n' "$digest" > "$release/.source-sha256"
fi

previous=$(readlink -- "$app/current" || true)
for path in "$app/bin/hpc-mcp" "$unit_dir/$unit"; do
    if [[ -f $path ]]; then
        cp -p -- "$path" "$receipt/$(basename -- "$path").previous"
    fi
done

activate() {
    ln -s -- "$1" "$app/.current.$$"
    mv -Tf -- "$app/.current.$$" "$app/current"
}

rollback() {
    local result=$?
    trap - ERR
    set +e
    if [[ -n $previous ]]; then
        activate "$previous"
    else
        rm -f -- "$app/current"
    fi
    if [[ -f $receipt/hpc-mcp.previous ]]; then
        install -m 0700 "$receipt/hpc-mcp.previous" "$app/bin/hpc-mcp"
    else
        rm -f -- "$app/bin/hpc-mcp"
    fi
    if [[ -f $receipt/$unit.previous ]]; then
        install -m 0644 "$receipt/$unit.previous" "$unit_dir/$unit"
        systemctl --user daemon-reload
        systemctl --user restart "$unit"
    else
        systemctl --user disable --now "$unit"
        rm -f -- "$unit_dir/$unit"
        systemctl --user daemon-reload
    fi
    printf 'Deployment failed for %s. Previous activation restored.\n' "$commit" >&2
    exit "$result"
}

trap rollback ERR
install -m 0700 "$release/deploy/hpc/launch.sh" "$app/bin/.hpc-mcp.$$"
mv -Tf -- "$app/bin/.hpc-mcp.$$" "$app/bin/hpc-mcp"
activate "$release"
install -m 0644 "$release/deploy/hpc/$unit" "$unit_dir/$unit"
systemctl --user daemon-reload
systemctl --user enable "$unit"
systemctl --user restart "$unit"
"$release/.venv/bin/python" "$release/deploy/hpc/smoke.py" "$app/bin/hpc-mcp"
systemctl --user is-active --quiet "$unit"
printf '%s\n' "$commit" > "$receipt/activated-commit"
printf 'HPC MCP deployed at %s\n' "$commit"
