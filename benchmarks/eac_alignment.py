"""Transfer to EU education and culture texts. No tuning. Sealed predictions."""

import asyncio
import hashlib
import json
import math
import sys
import time
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import bitext as prior
from bitext_score import summary
from check import HERE, LOCK, call, digest, require, server, verify
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

ARCHIVE = prior.BASE / "EAC-TM-all.zip"
WORK = prior.BASE / "eac"
URL = "https://wt-public.emm4u.eu/Resources/EAC-TM/EAC-TM-all.zip"
SHA = "d0c6399ad8782d5bccd309e330b9637bdeeb38aa0f8f7e39832377cf5afc9acd"
FILES = {
    "EAC_FORMS.tmx": "46db40327f16b6c844a40dc6f6ccbf762723cec0151767a268d752116bb1e9b7",
    "EAC_REFRENCE_DATA.tmx": "e290e58a46b9f9ce5c1e317a94bc0ef0acbbd66db6c6215eb2de4dc9cd2bf390",
}
DATASETS = ["forms", "reference"]
ARMS = ["lexical", *prior.ARMS]


def normalized(s):
    return " ".join(s.casefold().split())


def inventory():
    from defusedxml.ElementTree import fromstring

    require(digest(ARCHIVE) == SHA, "EAC archive")
    rows = {}
    frequencies = [Counter(), Counter()]
    seen = [set(), set()]
    for corpus in prior.SOURCES:
        for i, col in enumerate(reversed(prior.read(corpus))):
            seen[i].update(map(normalized, col))
    with ZipFile(ARCHIVE) as archive:
        for dataset, filename in zip(DATASETS, FILES, strict=True):
            raw = archive.read(filename)
            require(hashlib.sha256(raw).hexdigest() == FILES[filename], "XML")
            rows[dataset] = []
            for unit in fromstring(raw).findall("body/tu"):
                pair = []
                for i, lang in enumerate(("en", "pt")):
                    phrases = [
                        " ".join("".join(n.find("seg").itertext()).split())
                        for n in unit.findall("tuv")
                        if n.get("{http://www.w3.org/XML/1998/namespace}lang") == lang
                    ]
                    frequencies[i].update(map(normalized, phrases))
                    pair.append(phrases)
                rows[dataset].append(pair)
    audit = {}
    eligible = {}
    for dataset, units in rows.items():
        counts = Counter()
        keep = {}
        for idx, (left, right) in enumerate(units):
            if len(left) != 1 or len(right) > 1:
                reason = "multiple"
            elif any(not s or len(s) > 900 for s in left + right):
                reason = "length"
            elif any(
                frequencies[i][normalized(s)] > 1 for i, s in enumerate(left + right)
            ):
                reason = "repeated"
            elif any(normalized(s) in seen[i] for i, s in enumerate(left + right)):
                reason = "prior"
            else:
                keep[idx] = (left[0], right[0] if right else None)
                reason = "paired" if right else "missing"
            counts[reason] += 1
        audit[dataset] = {"total": len(units), "counts": dict(counts)}
        eligible[dataset] = keep
    return audit, eligible


def groups(dataset, items):
    sequence = sorted(items, key=lambda i: seal(["EAC", dataset, i]))
    n = len(sequence)
    blocks = math.ceil(n / 128)
    for i in range(blocks):
        left = sequence[n * i // blocks : n * (i + 1) // blocks]
        right = sorted(
            [j for j in left if items[j][1]], key=lambda j: seal(["pt", dataset, j])
        )
        require(2 <= len(right) <= len(left) <= 128, "Batch")
        yield f"{dataset}-{i:03}", left, right


def freeze():
    verify()
    audit, items = inventory()
    with prior.store(prior.ENCODERS):
        for name in prior.ENCODERS:
            info = verify_artifacts(name)
            require(
                info["status"] == "ok" and info["revision"] == prior.PINS[name],
                "Weights",
            )
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "bitext.py",
                "bitext_score.py",
                "olm_review.py",
                "retrieval_diagnostic.py",
            )
        },
        "source": URL,
        "sha256": SHA,
        "files": FILES,
        "inventory": audit,
        "license": "European Commission reuse notice, CC BY 4.0",
        "models": {k: prior.PINS[k] for k in prior.ENCODERS},
        "policy": prior.POLICY,
        "case_seconds": prior.CASE_SECONDS,
        "prompts": prior.PROMPTS,
        "partitions": {
            k: seal([a, b])
            for key, rows in items.items()
            for k, a, b in groups(key, rows)
        },
        "scope": "One additional source, two related sets. English to Portuguese. Exclude multiple translations, lengths over 900, casefolded repetitions and exact prior Tatoeba or FLORES sentences. English units without a supplied translation remain as negatives. Missing links can have valid paraphrases.",
        "method": "Shuffle by hash, up to 128 English items and their permuted Portuguese targets. Prior Jaccard, E5, MiniLM, mean and agreement. Pool overlong passages. All previews and analyze, PT and EN ask and CLI first batch per set. No tuning. Micro link F1, precision and coverage per set.",
    }


async def measure(client, home, arm, left, right, audit):
    if arm == "lexical":
        start = time.monotonic()
        links = prior.lexical(left, right)
        return {"links": links, "seconds": time.monotonic() - start}
    names = [arm] if arm in prior.ENCODERS else prior.ENCODERS
    mode = "reciprocal" if len(names) == 1 else arm
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=prior.CASE_SECONDS)["file_ref"])
        args = {
            "file_refs": refs,
            "inputs": {"alignment_overflow": "pool", "alignment_mode": mode},
            "policy": prior.POLICY,
        }
        req = {"capabilities": ["align"], **args}
        plan = await call(client, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["alignment_overflow"] == "pool"
            and [
                n["provider"]["id"]
                for n in plan["planning"]["graph"]
                if n["capability"] == "embed"
            ]
            == [n for n in names for _ in range(2)],
            "Preview",
        )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        row = prior.check(out, left, right, names, mode)
        row["seconds"] = elapsed
        if not row.get("error"):
            counts = [
                n["location"]["fragment_counts"]
                for n in out["evidence"]
                if n["capability"] == "embed"
            ]
            require(
                len(counts) == 2 * len(names)
                and all(1 <= n <= 16 for c in counts for n in c),
                "Fragments",
            )
            row["split"] = sum(n > 1 for c in counts for n in c)
        if audit:
            others = [
                await call(
                    client, "ask", dict(args, instruction=q, presentation="diagnostic")
                )
                for q in prior.PROMPTS
            ]
            others.append(await asyncio.to_thread(cli, req))
            row["parity"] = [
                o["status"] == out["status"] == "ok"
                and prior.check(o, left, right, names, mode)["links"] == row["links"]
                for o in others
            ]
        return row
    finally:
        for ref in refs:
            revoke(ref)


async def run():
    pin = freeze()
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(pin, sort_keys=True))
    hashes = {}
    _, items = inventory()
    for arm in ARMS:
        with prior.store([arm] if arm in prior.ENCODERS else prior.ENCODERS) as home:
            async with server() as (client, _):
                caps = await call(client, "capabilities", {})
                require("alignment_overflow" in caps["contracts"]["align"], "Discovery")
                for name, rows in items.items():
                    for tag, a, b in groups(name, rows):
                        left, right = [rows[i][0] for i in a], [rows[i][1] for i in b]
                        before = time.monotonic()
                        row = await measure(
                            client, home, arm, left, right, tag.endswith("-000")
                        )
                        row["elapsed"] = time.monotonic() - before
                        require(row["elapsed"] < prior.CASE_SECONDS, "Deadline")
                        path = WORK / f"{arm}-{tag}.json"
                        with path.open("x") as f:
                            json.dump(row, f, allow_nan=False)
                        hashes[path.name] = digest(path)
                        print(path.name, file=sys.stderr, flush=True)
    require(freeze() == pin, "Drift")
    (WORK / "sealed.json").write_text(json.dumps(hashes, sort_keys=True))


def score():
    sealed = WORK / "sealed.json"
    hashes = json.loads(sealed.read_text())
    pin = json.loads((WORK / "receipt.json").read_text())
    require(
        pin == freeze() and all(digest(WORK / k) == h for k, h in hashes.items()),
        "Seal",
    )
    trials = {}
    expected = set()
    _, items = inventory()
    for dataset, rows in items.items():
        methods, hits, errors = {}, {}, {}
        for arm in ARMS:
            records = []
            for tag, a, b in groups(dataset, rows):
                file = f"{arm}-{tag}.json"
                expected.add(file)
                records.append((a, b, json.loads((WORK / file).read_text())))
            result, hits[arm], errors[arm] = summary(records, arm != "lexical")
            result["splits"] = sum(r.get("split", 0) for _, _, r in records)
            methods[arm] = result
        delta = {}
        for team in ("dual_cosine", "consensus"):
            delta[team] = {}
            for control in ("lexical", *prior.ENCODERS):
                delta[team][control] = {
                    "gained": len(hits[team] - hits[control]),
                    "lost": len(hits[control] - hits[team]),
                    "new_errors": len(errors[team] - errors[control]),
                    "common_errors": len(errors[team] & errors[control]),
                    "avoided_errors": len(errors[control] - errors[team]),
                }
        trials[dataset] = {"methods": methods, "versus": delta}
    require(expected == set(hashes), "Scope")
    return {"receipt": pin, "sealed": digest(sealed), "trials": trials}


if __name__ == "__main__":
    require(sys.argv[1:] in (["predict"], ["score"], ["inventory"]), "Mode")
    if sys.argv[1] == "predict":
        asyncio.run(run())
    elif sys.argv[1] == "score":
        print(json.dumps(score(), indent=2, allow_nan=False))
    else:
        pin = freeze()
        print(pin["inventory"], len(pin["partitions"]))
