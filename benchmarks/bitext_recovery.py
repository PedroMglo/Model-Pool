"""Only replay batches that failed before scoring. Preserve the full original report."""

import asyncio
import json
import time
from pathlib import Path

import bitext as prior
from bitext_score import summary
from check import HERE, call, digest, require, server, verify

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

BASELINE = HERE / "results/bitext.json"
WORK = prior.BASE / "overflow"


def freeze():
    verify()
    baseline = json.loads(BASELINE.read_text())
    seal = prior.WORK / "seal.json"
    hashes = json.loads(seal.read_text())
    require(
        digest(seal) == baseline["sealed"]
        and all(digest(prior.WORK / k) == h for k, h in hashes.items()),
        "Original",
    )
    with prior.store(prior.ENCODERS):
        for k in prior.ENCODERS:
            info = verify_artifacts(k)
            require(
                info["status"] == "ok"
                and info["revision"] == baseline["receipt"]["models"][k],
                "Weights",
            )
    return {
        "engine": fingerprint(),
        "source": digest(BASELINE),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k) for k in ("bitext.py", "bitext_score.py", "check.py")
        },
        "policy": prior.POLICY,
        "scope": "Post hoc. Only original token_limit blocks. Compare with corresponding original E5 links on the same rows. No adjustment of thresholds or original metrics.",
    }


def cases():
    for name in prior.SOURCES:
        for track in prior.TRACKS:
            for tag, left, right in prior.groups(name, track):
                for arm in prior.ARMS:
                    path = prior.WORK / f"{arm}-{tag}.json"
                    if json.loads(path.read_text()).get("error") == "token_limit":
                        yield name, tag, left, right, arm, path.name


async def run():
    pin = freeze()
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    hashes = {}
    for name, tag, src, dst, arm, filename in cases():
        a, b = prior.read(name)
        left, right = [a[i] for i in src], [b[i] for i in dst]
        names = [arm] if arm in prior.ENCODERS else prior.ENCODERS
        mode = "reciprocal" if len(names) == 1 else arm
        with prior.store(names) as home:
            async with server() as (client, _):
                caps = await call(client, "capabilities", {})
                require("alignment_overflow" in caps["contracts"]["align"], "Discovery")
                refs = []
                try:
                    for i, col in enumerate((left, right)):
                        path = home / f"{i}.txt"
                        path.write_text("\n".join(col))
                        refs.append(grant(path, ttl=360)["file_ref"])
                    req = {
                        "capabilities": ["align"],
                        "inputs": {
                            "alignment_overflow": "pool",
                            "alignment_mode": mode,
                        },
                        "policy": prior.POLICY,
                        "file_refs": refs,
                    }
                    plan = await call(client, "preview", {"request": req})
                    require(
                        plan["status"] == "preview"
                        and not plan["execution"]["steps"]
                        and plan["planning"]["alignment_overflow"] == "pool",
                        "Admission",
                    )
                    start = time.monotonic()
                    out = await call(client, "analyze", {"request": req})
                    row = prior.check(out, left, right, names, mode)
                    row["seconds"] = time.monotonic() - start
                    if not row.get("error"):
                        chunks = [
                            n["location"]["fragment_counts"]
                            for n in out["evidence"]
                            if n["capability"] == "embed"
                        ]
                        require(
                            len(chunks) == 2 * len(names)
                            and all(1 <= n <= 16 for c in chunks for n in c),
                            "Fragment count",
                        )
                        row["splits"] = sum(n > 1 for c in chunks for n in c)
                        row["extra"] = sum(n - 1 for c in chunks for n in c)
                        require(
                            all(
                                op["provenance"]["representation_id"].endswith(
                                    ":bisect-masked-mean-v1"
                                )
                                for op in out["operations"]
                                if op["capability"] == "embed"
                            ),
                            "Pooling ID",
                        )
                    path = WORK / filename
                    with path.open("x") as f:
                        json.dump(row, f, allow_nan=False)
                    hashes[filename] = digest(path)
                finally:
                    for token in refs:
                        revoke(token)
    require(freeze() == pin, "Drift")
    seal = WORK / "seal.json"
    seal.write_text(json.dumps(hashes, sort_keys=True))
    report = {}
    for _, tag, src, dst, arm, filename in cases():
        path = WORK / filename
        require(digest(path) == hashes[filename], "Prediction")
        row = json.loads(path.read_text())
        baseline = json.loads((prior.WORK / f"e5-small-{tag}.json").read_text())
        pair = {}
        for key, data in [("control", baseline), ("recovery", row)]:
            data["elapsed"] = data["seconds"]
            pair[key] = summary([(src, dst, data)], False)[0]
        report.setdefault(tag, {})[arm] = {
            **pair,
            "splits": row.get("splits"),
            "extra": row.get("extra"),
        }
    return {"receipt": pin, "sealed": digest(seal), "cases": report}


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
