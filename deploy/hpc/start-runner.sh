#!/usr/bin/env bash
set -euo pipefail
umask 077

tag=$1
url=$2
checksum=$3
[[ $tag =~ ^hpc-vps-[a-f0-9]{16}$ ]]
[[ $url =~ ^https://github.com/actions/runner/releases/download/v[0-9.]+/actions-runner-linux-x64-[0-9.]+\.tar\.gz$ ]]
[[ $checksum =~ ^[a-f0-9]{64}$ ]]

root="$HOME/.local/opt/hpc-mcp/actions"
install -d -m 700 "$root"
runner=$(mktemp -d "$root/$tag.XXXXXXXX")
curl --silent --show-error --fail --location --proto '=https' "$url" -o "$runner/runner.tar.gz"
printf '%s  %s\n' "$checksum" "$runner/runner.tar.gz" | sha256sum --check --status
tar --no-same-owner -xzf "$runner/runner.tar.gz" -C "$runner"

cd "$runner"
./config.sh --url https://github.com/PedroMglo/Model-Pool --token "$HPC_RUNNER_TOKEN" \
    --name "$tag" --labels "hpc-$tag" --no-default-labels --ephemeral --unattended
unset HPC_RUNNER_TOKEN

systemd-run --user --collect --unit="$tag" --property=RuntimeMaxSec=15min \
    --working-directory="$runner" "$runner/run.sh"
