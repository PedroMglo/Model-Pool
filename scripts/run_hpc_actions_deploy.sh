#!/usr/bin/env bash
set -euo pipefail

if (( $# < 3 || $# > 4 )); then
    echo "Usage: $0 SSH_CONFIG SSH_HOST GIT_REVISION [SSH_CONTROL_SOCKET]" >&2
    exit 2
fi

repo=PedroMglo/Model-Pool
checkout=$(git -C "$(dirname -- "$0")" rev-parse --show-toplevel)
commit=$(git -C "$checkout" rev-parse --verify --end-of-options "$3^{commit}")
git -C "$checkout" verify-commit "$commit"
tag="hpc-vps-$(python3 -c 'import secrets; print(secrets.token_hex(8))')"

if [[ $(gh api "repos/$repo" --jq .private) == false ]]; then
    policy=$(gh api "repos/$repo/actions/permissions/fork-pr-contributor-approval" --jq .approval_policy)
    if [[ $policy != all_external_contributors ]]; then
        echo 'A public deploy requires approval for workflows from all external contributors.' >&2
        exit 1
    fi
fi

package=$(gh api "repos/$repo/actions/runners/downloads" \
    --jq '.[] | select(.os == "linux" and .architecture == "x64") | [.download_url, .sha256_checksum] | @tsv')
read -r url checksum <<< "$package"
[[ $url =~ ^https://github.com/actions/runner/releases/download/v[0-9.]+/actions-runner-linux-x64-[0-9.]+\.tar\.gz$ ]]
[[ $checksum =~ ^[a-f0-9]{64}$ ]]

git -C "$checkout" tag -s -m "Deploy HPC MCP $commit" "$tag" "$commit"
token=$(gh api --method POST "repos/$repo/actions/runners/registration-token" --jq .token)

ssh_args=(-F "$1" -T)
if (( $# == 4 )); then
    ssh_args+=(-S "$4" -o ProxyCommand=false)
fi
{
    printf '%s\n' "$token"
    git -C "$checkout" show "$commit:deploy/hpc/start-runner.sh"
} | ssh "${ssh_args[@]}" -- "$2" \
    "read -r HPC_RUNNER_TOKEN; export HPC_RUNNER_TOKEN; exec bash -s -- $tag $url $checksum"
unset token

git -C "$checkout" -c credential.helper= -c 'credential.helper=!gh auth git-credential' \
    push "https://github.com/$repo.git" "refs/tags/$tag"
printf 'GitHub Actions deploy requested for %s (%s).\n' "$commit" "$tag"
