"""Private catalogue alignment supplement. Never execute entries or expose installed names."""

import asyncio
import os
import subprocess
import sys
from pathlib import Path

import record_probe as r
from check import HERE, LOCK, digest, require, verify

b = r.b
ROOT = HERE.parent / "artifacts/benchmarks/v1/directory"
PLAN = HERE / "directory-plan.json"
FIELDS = ("Name", "Comment", "Keywords")
RULE = {"size": 3, "minimum": 2}
ARMS = [*b.bitext.ENCODERS, "consensus"]
MODES = ["joined", "grouped"]
VIEWS = ("partial", "disjoint", "complete")


def extract(raw):
    _, header, section = raw.partition("[Desktop Entry]\n")
    if not header:
        return
    data = {}
    wanted = {k + lang for k in FIELDS for lang in ("", "[pt]")}
    for line in section.splitlines():
        if line.startswith("["):
            break
        k, sep, s = line.partition("=")
        if sep and k in wanted:
            value = " ".join(s.replace(";", " ").split())
            if k in data or not 0 < len(value) <= 900:
                return
            data[k] = value
    if data.keys() == wanted:
        return [[data[k + lang] for k in FIELDS] for lang in ("", "[pt]")]


def snapshot():
    entries = {}
    seen = (set(), set())
    for path in sorted(Path("/usr/share/applications").glob("*.desktop")):
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1000000:
            continue
        values = extract(path.read_text(encoding="utf-8"))
        if not values:
            continue
        meta = subprocess.run(
            [
                "rpm",
                "-qf",
                "--qf",
                "%{NAME} %{VERSION}-%{RELEASE} %{LICENSE}",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=10,
        )
        if meta.returncode or not meta.stdout.strip():
            continue
        hashes = [b.seal(sorted(x.casefold() for x in side)) for side in values]
        if any(h in s for h, s in zip(hashes, seen, strict=True)):
            continue
        for h, s in zip(hashes, seen, strict=True):
            s.add(h)
        entries[b.seal(path.name)] = {
            "package": meta.stdout,
            "file": digest(path),
            "values": values,
        }
    require(len(entries) >= 40, "Too few translations")
    return entries


def views(entries):
    ids = sorted(entries)
    size = min(len(ids) // 2, 42)
    a, d = ids[:size], ids[size : 2 * size]
    targets = {
        "complete": a,
        "disjoint": d,
        "partial": [d[i] if i % 5 == 0 else x for i, x in enumerate(a)],
    }
    return {
        name: [
            sorted(a, key=lambda x: b.seal(["left", x])),
            sorted(target, key=lambda x: b.seal(["right", x])),
        ]
        for name, target in targets.items()
    }


def columns(entries, sides, mode):
    data = []
    for i, ids in enumerate(sides):
        col = []
        for key in ids:
            fields = entries[key]["values"][i]
            if mode == "names":
                col.append(fields[0].casefold())
            else:
                ordered = sorted(fields, key=lambda x: (x.casefold(), x))
                col.extend(ordered if mode == "grouped" else [" | ".join(ordered)])
        data.append(col)
    return data


def freeze():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "directory", "Consumer")
    entries = b.read(ROOT / "inputs.json")
    with b.bitext.store(b.bitext.ENCODERS):
        for k in b.bitext.ENCODERS:
            info = b.verify_artifacts(k)
            require(
                info["status"] == "ok" and info["revision"] == b.bitext.PINS[k], "Model"
            )
        engine = b.fingerprint()
    return {
        "protocol": LOCK,
        "network": b.network(),
        "engine": engine,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "directory_trial.py",
                "directory_score.py",
                "record_probe.py",
                "belebele.py",
                "belebele_score.py",
                "bitext.py",
                "check.py",
                "overlap_trial.py",
                "cascade_trial.py",
            )
        },
        "snapshot": digest(ROOT / "inputs.json"),
        "count": len(entries),
        "split": b.seal(views(entries)),
        "policy": {k: b.config(k) for k in ARMS},
        "models": {k: b.bitext.PINS[k] for k in b.bitext.ENCODERS},
        "rule": RULE,
        "scope": "Private offline supplement on RPM-owned system desktop entry display labels. Default text to [pt]. Name, Comment, Keywords only. No user entries. No publication of strings or software inventory. Same entries may share publishers, libraries or translations. No promotion.",
        "design": "Sort by hash of filename, take halves up to 42 each. Replace every fifth target starting at zero on partial, all on disjoint. Sort each side independently. No ids or order labels sent. Rotate arms. Check preview and denials, PT/EN ask and CLI on partial grouped E5. Seal predictions before scoring. No retries.",
        "primary": "Compare grouped consensus majority with grouped single encoders, joined lines, unique exact name, reciprocal Jaccard and defer-all. Require strictly lower partial loss at 10 per wrong and one per omitted available source, >=98% precision with decisions on complete and partial, zero disjoint acceptances and controls passed. Strict 3 of 3 secondary from field evidence. Views dependent. Report each independently.",
    }


async def joined(client, home, cols, arm):
    refs = []
    try:
        for i, col in enumerate(cols):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(b.grant(path, ttl=600)["file_ref"])
        return await b.measure(client, refs, arm, *cols, False, str(home))
    finally:
        for ref in refs:
            b.revoke(ref)


async def run():
    pin = b.read(PLAN)
    require(freeze() == pin, "Drift")
    entries = b.read(ROOT / "inputs.json")
    tasks = [(m, k) for m in MODES for k in ARMS]
    with b.bitext.store(b.bitext.ENCODERS) as home:
        async with b.server() as (client, protocol):
            for i, v in enumerate(VIEWS):
                sides = views(entries)[v]
                results = {}
                for m, k in tasks[i:] + tasks[:i]:
                    cols = columns(entries, sides, m)
                    if m == "joined":
                        row = await joined(client, home, cols, k)
                    else:
                        row = await r.request(
                            client, home, *cols, k, RULE, v == "partial" and k == r.ARM
                        )
                    results[m + "/" + k] = row
                    print(
                        v, m, k, round(row["seconds"], 2), file=sys.stderr, flush=True
                    )
                r.f.save(ROOT / v, {"protocol": protocol, "results": results})
    require(freeze() == pin, "Drift")
    r.f.save(ROOT / "seal", receipt())


def receipt():
    return {"plan": digest(PLAN), "runs": {k: digest(ROOT / k) for k in VIEWS}}


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        ROOT.mkdir(mode=0o700)
        r.f.save(ROOT / "inputs.json", snapshot())
        r.f.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise ValueError("Action")
