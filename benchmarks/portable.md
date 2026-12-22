# Rehearse installation outside the checkout

The [local receipt](results/portable-workeruid.json) describes a Linux trial with two Python packages labelled 0.5.1. Identify them by digest. The runner builds a fresh environment in a private filesystem namespace. It mounts the kit, the Python runtime, uv, the offline package bundle and the selected weight files read-only. The process sees a fresh home, no local account database and only a loopback interface. The machine still supplies its kernel, CPU, system tools, libraries and fonts. Independent host validation remains open.

## Inputs and trust

Use the matching source revision and a trusted copy of the receipt obtained independently of the kit. This local check assumes trusted tools and an unchanged workspace. A digest supplied by an unknown kit cannot establish its origin. Keep the two wheels, tests, logs, manifests, models and dependency bundle within the project. This procedure grants no distribution rights.

The builder needs the [clean installation outputs](../docs/operations.md#rehearsing-the-worker-identity-package), including the candidate in `artifacts/benchmarks/v1/clean-workeruid/wheels`, the original in `artifacts/daily-dist`, 130 pinned wheels and 12 local model directories. Use the existing Linux CPython 3.12 environment with a dedicated runtime prefix, uv, Bubblewrap, user namespaces and the system dependencies used by the full suite. Check internal storage and the project's retention rules first. The runner requires at least 8 GiB free and uses a temporary installation for each run. Run the two trials sequentially.

## Stage and verify

From the checkout, use an unused project directory. Verify the runner and manifest against the trusted receipt **before executing the kit**. Staging copies 80 files plus the manifest. The model store and dependency bundle are reused in place.

```bash
set -euo pipefail
umask 077
base="$PWD/artifacts/benchmarks"
work=$(mktemp -d "$base/v1/relocated-XXXXXXXX")
kit="$work/kit"
python="$PWD/.venv/bin/python"
"$python" -B benchmarks/portable_kit.py "$kit" > "$work/digest"
"$python" -IB - "$kit" benchmarks/results/portable-workeruid.json <<'PY'
import hashlib, json, pathlib, sys
kit = pathlib.Path(sys.argv[1])
trusted = json.loads(pathlib.Path(sys.argv[2]).read_bytes())
for name, key in [("runner.py", "runner"), ("manifest.json", "manifest")]:
    f = kit / name
    if f.is_symlink() or hashlib.sha256(f.read_bytes()).hexdigest() != trusted[key]:
        raise SystemExit("Unexpected " + name)
PY
```

## Run and compare

Keep the same shell and trusted inputs. The outer runner uses absolute paths. Only the inner installation and test process runs in the restricted namespace.

```bash
args=(--packages "$base/verified-full-7fdVps/bundle"
      --models "$PWD/artifacts/store/models" --digest "$(cat "$work/digest")")
"$python" -IB "$kit/runner.py" "${args[@]}" --output "$work/full"
"$python" -IB "$kit/runner.py" "${args[@]}" --output "$work/drill" --drill
"$python" -B benchmarks/portable_review.py "$kit" "$work/full" "$work/drill"
```

The runner compares installed files to each wheel, checks the dependency set, exercises MCP over stdio and runs a CLI forecast. The candidate must also verify a contradictory system of equations. The full run then executes the engine suite with real weights. Three test inputs are extracted from the candidate wheel. The drill rejects the candidate after its probes and runs zero live tests. Both paths reinstall the baseline and compare it with its original receipt. This covers a controlled exception within the runner. A power cut or a killed process could prevent cleanup.

Keep the private trial logs with the kit for review. A failed stage can leave rollback evidence in `logs/rollback.json` without a successful `result.json`. The [reviewer](portable_review.py) checks both output directories against the original installation, compares the live test count and runs negative controls on copies. Exact replay expects the same Python and uv builds. Rerunning on the same host checks reproducibility only.
