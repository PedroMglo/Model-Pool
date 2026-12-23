#!/usr/bin/env bash
set -euo pipefail

if (( $# < 3 || $# > 4 )); then
    echo "Usage: $0 SSH_CONFIG SSH_HOST GIT_REVISION [SSH_CONTROL_SOCKET]" >&2
    exit 2
fi

repo=$(git -C "$(dirname -- "$0")" rev-parse --show-toplevel)
commit=$(git -C "$repo" rev-parse --verify --end-of-options "$3^{commit}")
archive=$(mktemp)
trap 'rm -f -- "$archive"' EXIT
git -C "$repo" archive --format=tar.gz --output="$archive" "$commit" \
    README.md pyproject.toml docs/hpc-mcp.md deploy/hpc scripts src
read -r digest _ < <(sha256sum "$archive")

ssh_args=(-F "$1" -T)
if (( $# == 4 )); then
    ssh_args+=(-S "$4" -o ProxyCommand=false)
fi

receive=$(cat <<'REMOTE'
set -eu
umask 077
root="$HOME/.local/opt/hpc-mcp"
install -d -m 700 "$root/incoming"
incoming=$(mktemp -d "$root/incoming/$commit.XXXXXXXX")
cat > "$incoming/source.tar.gz"
printf "%s  %s\n" "$digest" "$incoming/source.tar.gz" | sha256sum --check --status
tar -xOzf "$incoming/source.tar.gz" deploy/hpc/install.sh > "$incoming/install.sh"
exec bash "$incoming/install.sh" "$commit" "$digest" "$incoming/source.tar.gz"
REMOTE
)

ssh "${ssh_args[@]}" -- "$2" "commit=$commit; digest=$digest; $receive" < "$archive"
