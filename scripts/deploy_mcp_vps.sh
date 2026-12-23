#!/usr/bin/env bash
set -euo pipefail

if (( $# < 4 || $# > 5 )); then
    echo "Usage: $0 RUN_ID REVISION SSH_CONFIG SSH_HOST [SSH_CONTROL_SOCKET]" >&2
    exit 2
fi
run=$1
[[ $run =~ ^[0-9]+$ ]]
repo=PedroMglo/Model-Pool
checkout=$(git -C "$(dirname -- "$0")" rev-parse --show-toplevel)
revision=$(git -C "$checkout" rev-parse --verify --end-of-options "$2^{commit}")
artifact=$(gh api "repos/$repo/actions/runs/$run" --jq "
  select(.path == \".github/workflows/mcp-vps.yml\"
    and .event == \"workflow_dispatch\"
    and .head_branch == \"main\"
    and .head_repository.full_name == \"$repo\"
    and .head_sha == \"$revision\"
    and .conclusion == \"success\")
  | \"mcp-vps-\(.head_sha)-\(.run_attempt)\"")
[[ $artifact =~ ^mcp-vps-$revision-[0-9]+$ ]] || {
    echo 'Expected a successful MCP VPS package run on main for the specified revision.' >&2
    exit 1
}

stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
gh run download "$run" --repo "$repo" --name "$artifact" --dir "$stage"
read -r digest name < "$stage/mcp-vps.tar.sha256"
[[ $digest =~ ^[0-9a-f]{64}$ && $name == mcp-vps.tar ]]
(cd "$stage" && printf '%s  %s\n' "$digest" "$name" | sha256sum --check --status)

receive=$(cat <<'REMOTE'
set -eu
umask 077
root="$HOME/.local/opt/model-pool-mcp"
mkdir -p "$root/incoming"
incoming=$(mktemp -d "$root/incoming/package.XXXXXXXX")
trap 'rm -f -- "$incoming/mcp-vps.tar" "$incoming/install.sh"; rmdir -- "$incoming"' EXIT
cat > "$incoming/mcp-vps.tar"
printf '%s  %s\n' "$digest" "$incoming/mcp-vps.tar" | sha256sum --check --status
tar -xOf "$incoming/mcp-vps.tar" install.sh > "$incoming/install.sh"
bash "$incoming/install.sh" install "$revision" "$digest" "$incoming/mcp-vps.tar"
REMOTE
)

ssh_args=(-F "$3" -T -o StrictHostKeyChecking=yes)
if (( $# == 5 )); then
    ssh_args+=(-S "$5" -o ControlMaster=no -o ProxyCommand=false)
fi
printf 'GitHub run %s, revision %s, bundle %s\n' "$run" "$revision" "$digest"
deployment=$(gh api --method POST "repos/$repo/deployments" \
    -f "ref=$revision" -f environment=mcp-vps -f task=deploy:mcp \
    -F auto_merge=false -F production_environment=true \
    -f "description=MCP Pool package from Actions run $run" --jq .id)
[[ $deployment =~ ^[0-9]+$ ]]
printf 'GitHub production deployment %s\n' "$deployment"

status() {
    gh api --method POST "repos/$repo/deployments/$deployment/statuses" \
        -f "state=$1" -f "description=$2" \
        -f "log_url=https://github.com/$repo/actions/runs/$run" --silent
}

status in_progress 'Transferring the verified MCP package to the VPS'
if ssh "${ssh_args[@]}" -- "$4" "revision=$revision; digest=$digest; $receive" < "$stage/mcp-vps.tar"; then
    status success 'MCP stdio preflight passed and the release is active'
else
    result=$?
    status failure 'SSH transfer or MCP installation failed' || true
    exit "$result"
fi
