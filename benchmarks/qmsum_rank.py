"""M05 supplied transcript arm. Isolate participants and keep span labels outside retrieval."""

import asyncio
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server
from media_inventory import DATA as BASE
from media_inventory import inventory, meetings, participants
from mmlong_rank import POLICY, choices, decide, read, research, select_window

DATA = BASE / "M05"
INDEX = HERE / "media-files.json"
BLOCK = 8


def exported(truth=False):
    people = participants()
    groups = {}
    # Connected meetings form one bootstrap unit even across multiple sessions.
    for _, key, _ in meetings():
        linked = {key}
        for speaker in people[key]:
            linked.update(groups.get(speaker, ()))
        for other in linked:
            for speaker in people[other]:
                groups[speaker] = linked
    for split, key, row in meetings():
        turns = row["meeting_transcripts"]
        questions = row["specific_query_list"]
        unit = min(groups[next(iter(people[key]))])
        yield {
            "split": split,
            "key": hashlib.sha256(key.encode()).hexdigest(),
            "unit": hashlib.sha256(unit.encode()).hexdigest(),
            "length": len(turns),
            **(
                {"labels": [r["relevant_text_span"] for r in questions]}
                if truth
                else {
                    "questions": [r["query"] for r in questions],
                    "turns": [r["content"] for r in turns],
                }
            ),
        }


def inputs():
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "inputs"],
        capture_output=True,
        text=True,
        check=True,
        timeout=90,
    )
    return json.loads(proc.stdout)


def freeze():
    from retrieval_diagnostic import PINS

    from model_pool_mcp.policy import fingerprint
    from model_pool_mcp.provision import verify_artifacts

    require(
        inventory() == read(INDEX) and not read(INDEX)["M05"]["shared_participants"],
        "Data",
    )
    with research():
        for name, rev in PINS.items():
            status = verify_artifacts(name)
            require(status["status"] == "ok" and status["revision"] == rev, "Model")
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "engine": engine,
        "pins": PINS,
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "media_inventory.py",
                "mmlong_rank.py",
                "retrieval_diagnostic.py",
                "scifact_score.py",
                "scifact.py",
                "olm_review.py",
                "qmsum_score.py",
                "paired.py",
            )
        },
        "policy": POLICY,
        "case_seconds": 600,
        "prompts": ["Ordena as passagens por relevância", "Rank passages by relevance"],
        "language": "en",
        "block": BLOCK,
        "parity": "every hundredth global query, cross-encoder only",
        "scope": "supplied transcripts only. All specific questions. Keep official splits separate, group by shared AMI participants.",
        "strategy": "Joint retrieval within a meeting. Non-overlapping blocks of eight consecutive turns. BM25 over whole blocks, then one window per block as in D03. Return the entire selected block. No inferred text for unheard audio.",
        "primary": "macro per-query turn F1 of consensus_three on test against BM25 first three and rerankers. Report both any and full interval coverage.",
    }


INITIAL = DATA / "rank-_nl_8q5p"


def recover(pin):
    original = INITIAL / "freeze.json"
    previous = dict(pin, adapter=digest(HERE / "archive/qmsum_rank_initial.py.txt"))
    previous["helpers"] = {
        **pin["helpers"],
        "qmsum_score.py": digest(HERE / "archive/qmsum_score_initial.py.txt"),
    }
    require(
        read(original) == previous and not (INITIAL / "predictions.json").exists(),
        "Original",
    )
    calls = (DATA / "rank.log").read_text().count("CallToolRequest")
    size = len(list(INITIAL.glob("query-*.json")))
    accounted = 1 + size * 4 + 2 * ((size + 99) // 100)
    require(size == 302 and calls == accounted + 2, "Interrupted query")
    files = [INITIAL / f"query-{i}.json" for i in range(size)]
    return {
        "original": digest(original),
        "adapter": previous["adapter"],
        "scorer": previous["helpers"]["qmsum_score.py"],
        "prefix": hashlib.sha256("".join(map(digest, files)).encode()).hexdigest(),
        "log": digest(DATA / "rank.log"),
        "calls": calls,
        "accounted": accounted,
        "interrupted": size,
        "reason": "SIGTERM. Preserve saved outputs. Exclude unsaved MCP outputs for the in-flight query, keep the full lexical control. Timing omits prior setup and interruption.",
    }


def interrupted(i, ids):
    return {
        "question": i,
        "shortlist": ids,
        "predictions": choices(ids, [], []),
        "costs": {
            m: {"status": "interrupted", "seconds": None, "peak": None}
            for m in ("rerank", "cooperative")
        },
        "parity": {},
        "seconds": None,
    }


def blocks(turns):
    return {
        start: " ".join(turns[start : start + BLOCK]).strip()
        for start in range(0, len(turns), BLOCK)
        if any(t.strip() for t in turns[start : start + BLOCK])
    }


async def run():
    from scifact_score import bm25
    from tokenizers import Tokenizer

    from model_pool_mcp.policy import fingerprint

    start = time.monotonic()
    pin = freeze()
    recovery = recover(pin)
    pin["recovery"] = recovery
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="rank-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    data = inputs()
    tasks = []
    with research() as models:
        tok = Tokenizer.from_file(
            str(models / "paraphrase-minilm/snapshot/tokenizer.json")
        )
        tok.no_truncation()
        tok.no_padding()
        for meeting in data:
            key = meeting["key"]
            corpus = {f"{key}/{k}": v for k, v in blocks(meeting["turns"]).items()}
            questions = dict(enumerate(meeting["questions"]))
            require(
                corpus and all(q.strip() for q in questions.values()), "Missing input"
            )
            ranks = bm25(corpus, questions)
            for i, q in questions.items():
                ids = ranks[i]
                snippets = [select_window(corpus[j], q, tok) for j in ids]
                tasks.append(
                    (
                        q,
                        ids,
                        snippets,
                        sum(
                            len(corpus[j]) > len(t)
                            for j, t in zip(ids, snippets, strict=True)
                        ),
                    )
                )
        require(len(tasks) == 847, "Population")
        setup = time.monotonic() - start
        require(fingerprint() == pin["engine"], "Store")
        hashes = {}
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require(
                "cooperative" in caps["contracts"]["rerank"]["retrieval_mode"],
                "Discovery",
            )
            for i, (query, ids, windows, shortened) in enumerate(tasks):
                if i < recovery["interrupted"]:
                    prior = INITIAL / f"query-{i}.json"
                    row = read(prior)
                    require(
                        row["question"] == i
                        and row["shortlist"] == ids
                        and row["shortened"] == shortened,
                        "Input drift",
                    )
                    dest = folder / prior.name
                    dest.write_bytes(prior.read_bytes())
                    hashes[prior.name] = digest(dest)
                    continue
                if i == recovery["interrupted"]:
                    row = interrupted(i, ids)
                else:
                    row = await decide(session, pin, i, query, ids, windows)
                row["predictions"]["bm25_three"] = ids[:3]
                row["shortened"] = shortened
                require(
                    row["seconds"] is None
                    or row["seconds"] + setup / len(tasks) < pin["case_seconds"],
                    "Cost",
                )
                path = folder / f"query-{i}.json"
                with path.open("x") as stream:
                    json.dump(row, stream, sort_keys=True, allow_nan=False)
                hashes[path.name] = digest(path)
    current = freeze()
    require(dict(current, recovery=recover(current)) == pin, "Drift")
    seal = folder / "predictions.json"
    seal.write_text(json.dumps(hashes, sort_keys=True))
    return {
        "receipt": pin,
        "sealed": digest(seal),
        "resume_seconds": time.monotonic() - start,
        "setup": setup,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[1:] == ["inputs"], "Selector")
        print(json.dumps(list(exported())))
    else:
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
