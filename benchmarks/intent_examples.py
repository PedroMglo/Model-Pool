"""Pre-registered transfer to new scenarios using retrieval from caller examples."""

import asyncio
import json
import re
import sys
import tarfile
import time
from collections import Counter, defaultdict

import massive as m
from check import HERE, LOCK, call, digest, require, server, verify
from massive_score import best, costs, summarize
from paired import paired

from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

PLAN = HERE / "intent-examples-plan.json"
ROOT = m.BASE / "examples"
LABELS = {
    "email_query": ["consultar mensagens de email", "check email"],
    "email_sendemail": ["enviar um email", "send email"],
    "email_querycontact": ["consultar um contacto", "look up a contact"],
    "email_addcontact": ["adicionar um contacto", "add a contact"],
    "social_query": ["consultar redes sociais", "check social media"],
    "social_post": ["publicar nas redes sociais", "post to social media"],
    "transport_query": ["consultar transportes", "check transport options"],
    "transport_ticket": ["comprar um bilhete de transporte", "buy a transport ticket"],
    "transport_traffic": ["consultar o trânsito", "check traffic"],
    "transport_taxi": ["pedir um táxi", "book a taxi"],
    "takeaway_query": ["consultar entregas de comida", "check food delivery"],
    "takeaway_order": ["encomendar comida", "order food"],
}


def normalize(text):
    return " ".join(re.findall(r"[^\W_]+", text.casefold()))


def inventory(lang):
    path = m.BASE / "original.tar.gz"
    require(digest(path) == m.SHA, "Archive")
    with tarfile.open(path) as archive:
        rows = list(
            map(json.loads, archive.extractfile(f"1.0/data/{m.LOCALES[lang]}.jsonl"))
        )
    active = [
        r for r in rows if r["scenario"] in {"email", "transport", "social", "takeaway"}
    ]
    require({r["intent"] for r in active} == LABELS.keys(), "Options")
    train = [r for r in active if r["partition"] == "train"]
    support = []
    for name in LABELS:
        by_text = {}
        for r in sorted(train, key=lambda r: seal(["examples", r["id"]])):
            if r["intent"] == name and normalize(r["utt"]):
                by_text.setdefault(normalize(r["utt"]), r)
        support.extend(list(by_text.values())[:16])
    test = sorted(
        [
            r
            for r in rows
            if r["partition"] == "test"
            and (r["intent"] in LABELS or r["scenario"] == "news")
        ],
        key=lambda r: seal(["queries", r["id"]]),
    )
    require(
        len(support) == 16 * len(LABELS)
        and len({r["id"] for r in support + test}) == len(support) + len(test),
        "Support",
    )
    return support, test


def freeze():
    verify()
    groups = {}
    ids = None
    for lang in m.LOCALES:
        support, test = inventory(lang)
        keys = [q["id"] for q in test]
        require(ids is None or ids == keys, "Pairs")
        ids = keys
        groups[lang] = {
            "support": seal([r["id"] for r in support]),
            "test": seal(keys),
            "cases": len(test),
            "intents": dict(Counter(r["intent"] for r in test)),
        }
    parent = json.loads(m.PLAN.read_text())
    return {
        "protocol": LOCK,
        "dataset": m.SHA,
        "reference": digest(m.PLAN),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                *parent["helpers"],
                "intent_examples.py",
                "archive/intent_examples_initial.py.txt",
                "archive/intent-examples-initial.json",
            )
        },
        "groups": groups,
        "labels": LABELS,
        "engines": {k: m.fingerprint_for(k) for k in m.ENCODERS},
        "hardware": parent["hardware"],
        "policy": m.POLICY,
        "case_seconds": 1200,
        "scope": "Test email, transport, social, takeaway. Unseen news is outside, never an option. Train only, first 16 distinct normalized examples per label by SHA. Exclude test normalized matches to support from primary results. No actions, fitting or threshold selection.",
        "retrieval": "Labels and examples as passages, requests as queries. MCP preview and analyze in groups of at most 16. CLI on first batch per role and encoder. Reuse fixed support across test batches, charge all setup to every case. Joint scoring after both languages sealed.",
        "methods": "Rank descriptions, nearest example or mean of three best per label. BM25 and two dense cosines. Mean per example across encoders. Require both top-three leaders, optional BM25 agreement or margins of 0.03 on both. Ties abstain. No credit for rejecting unknowns. Diagnostic only.",
    }


async def generate(lang, pin):
    directory = ROOT / lang
    directory.mkdir()
    support, test = inventory(lang)
    batches = {
        "labels": [pair[int(lang == "en")] for pair in LABELS.values()],
        "examples": [r["utt"] for r in support],
        "queries": [r["utt"] for r in test],
    }
    for encoder in m.ENCODERS:
        with m.model_store(encoder):
            async with server() as (client, _):
                require(
                    "embed" in (await call(client, "capabilities", {}))["contracts"],
                    "Discovery",
                )
                for role, strings in batches.items():
                    for offset in range(0, len(strings), 16):
                        start = time.monotonic()
                        chunk = strings[offset : offset + 16]
                        inputs = {
                            "embedding_role": "query"
                            if role == "queries"
                            else "passage",
                            "texts": chunk,
                        }
                        result, meta = await m.request(client, "embed", lang, inputs)
                        if offset == 0:
                            req = {
                                "inputs": inputs,
                                "language": lang,
                                "capabilities": ["embed"],
                                "policy": m.POLICY,
                            }
                            other = await asyncio.to_thread(m.cli, req)
                            meta["cli_equal"] = bool(
                                result
                                and other["status"] == "ok"
                                and other.get("result_evidence")
                                and other["result"] == result
                            )
                        vectors = result["vectors"] if result else []
                        require(
                            len(vectors) == len(chunk)
                            and meta["selected"]
                            and meta["traced"],
                            "Vector coverage",
                        )
                        record = {
                            "vectors": vectors,
                            "meta": meta,
                            "elapsed": time.monotonic() - start,
                        }
                        with (directory / f"{encoder}-{role}-{offset}.json").open(
                            "x"
                        ) as stream:
                            json.dump(record, stream, allow_nan=False)
        require(m.fingerprint_for(encoder) == pin["engines"][encoder], "Drift")
    (directory / "seal").write_text(
        json.dumps(
            {
                "plan": digest(PLAN),
                "hashes": {p.name: digest(p) for p in directory.glob("*.json")},
            }
        )
    )


def top(scores, k):
    values = [
        sum(sorted(scores[i : i + 16], reverse=True)[:k]) / k
        for i in range(0, len(scores), 16)
    ]
    leader = best(values)
    ranked = sorted(values, reverse=True)
    return leader, ranked[0] - ranked[1]


def choose(lex, a, b):
    e5, em = top(a, 3)
    mini, mm = top(b, 3)
    bm, _ = top(lex, 3)
    mean = [(x + y) / 2 for x, y in zip(a, b, strict=True)]
    both = e5 if e5 == mini else None
    return {
        "bm25": bm,
        "e5_one": top(a, 1)[0],
        "mini_one": top(b, 1)[0],
        "mean_one": top(mean, 1)[0],
        "e5": e5,
        "mini": mini,
        "mean": top(mean, 3)[0],
        "both": both,
        "three": both if both == bm else None,
        "margin": both if min(em, mm) >= 0.03 else None,
    }


def score(lang, pin):
    import numpy as np

    start = time.monotonic()
    directory = ROOT / lang
    receipt = json.loads((directory / "seal").read_text())
    require(receipt["plan"] == digest(PLAN), "Plan")
    support, test = inventory(lang)
    examples = [r["utt"] for r in support]
    known = {normalize(s) for s in examples}
    reports = {}
    setup = 0
    elapsed = Counter()
    dense = []
    consumed = set()
    for encoder in m.ENCODERS:
        matrices = {}
        for role, n in [
            ("labels", len(LABELS)),
            ("examples", len(support)),
            ("queries", len(test)),
        ]:
            rows = []
            calls = []
            for offset in range(0, n, 16):
                path = directory / f"{encoder}-{role}-{offset}.json"
                require(digest(path) == receipt["hashes"][path.name], "Seal")
                consumed.add(path.name)
                block = json.loads(path.read_text())
                calls.append(block["meta"])
                rows.extend(block["vectors"])
                if role == "queries":
                    elapsed[offset] += block["elapsed"]
                else:
                    setup += block["elapsed"]
            require(len(rows) == n, "Length")
            summary = costs(calls)
            summary.update(audits=1, cli=int(calls[0]["cli_equal"]), ask=None)
            reports[encoder + "." + role] = summary
            matrices[role] = np.array(rows, dtype="float64")
        dense.append(
            [matrices["queries"] @ matrices[k].T for k in ("labels", "examples")]
        )
    require(consumed == receipt["hashes"].keys(), "Extra predictions")
    methods = defaultdict(list)
    for i, r in enumerate(test):
        if normalize(r["utt"]) in known:
            continue
        target = list(LABELS).index(r["intent"]) if r["intent"] in LABELS else None
        picks = choose(lexical(r["utt"], examples), dense[0][1][i], dense[1][1][i])
        for j, name in enumerate(("e5_label", "mini_label")):
            picks[name] = best(dense[j][0][i].tolist())
        for key, pred in picks.items():
            methods[key].append((r["worker_id"], target, pred))
    delta = {}
    for control, team in [
        ("mini_label", "mini"),
        ("e5_label", "e5"),
        ("mini", "mean"),
        ("e5", "mean"),
        ("mini", "both"),
        ("both", "three"),
    ]:
        delta[team + "-" + control] = paired(
            [
                (k, int(a is not None and a == y), int(b is not None and b == y))
                for (k, y, a), (_, _, b) in zip(
                    methods[control], methods[team], strict=True
                )
            ]
        )
    longest = setup + max(elapsed.values()) + time.monotonic() - start
    require(longest < pin["case_seconds"], "Deadline")
    return {
        "seal": digest(directory / "seal"),
        "costs": reports,
        "max_case": longest,
        "excluded": len(test) - len(methods["mean"]),
        "outside": sum(y is None for _, y, _ in methods["mean"]),
        "delta": delta,
        "methods": {k: summarize(v) for k, v in methods.items()},
    }


if __name__ == "__main__":
    pin = freeze()
    if sys.argv[1] == "plan":
        print(json.dumps(pin, indent=2))
    else:
        require(pin == json.loads(PLAN.read_text()), "Plan")
        if sys.argv[1] == "score":
            require(
                all((ROOT / lang / "seal").exists() for lang in m.LOCALES),
                "Pending language",
            )
            print(
                json.dumps(
                    {
                        "receipt": pin,
                        "results": {lang: score(lang, pin) for lang in m.LOCALES},
                    },
                    indent=2,
                    allow_nan=False,
                )
            )
        else:
            asyncio.run(generate(sys.argv[1], pin))
