"""Cross-check sealed responses using GNU wc, grep and normal diff on the private files."""

import json
import re
import subprocess
import time
from collections import Counter
from pathlib import Path

from check import HERE, digest, require
from revision_trial import PLAN, SOURCES, VERSION, WORK, corpus, pin, save
from zone_replay import apply

from model_pool_mcp.qualification import seal

TOOLS = {k: Path("/usr/bin") / k for k in ("wc", "grep", "diff")}


def command(name, args, elapsed):
    before = time.monotonic()
    proc = subprocess.run(
        [TOOLS[name], *args],
        capture_output=True,
        env={"LC_ALL": "C.UTF-8"},
        check=False,
        timeout=20,
    )
    elapsed[name] += time.monotonic() - before
    require(
        not proc.stderr and proc.returncode in ((0,) if name == "wc" else (0, 1)),
        "Independent tool failure",
    )
    return proc.stdout


def wc(data, path, elapsed):
    lines, words, chars = map(
        int, command("wc", ["-mlw", path], elapsed).split(maxsplit=3)[:3]
    )
    return data == {"lines": lines, "words": words, "characters": chars}


def grep(data, path, term, elapsed):
    body = path.read_bytes()
    hits = command("grep", ["-nboF", "--", term, path], elapsed)
    locations = []
    for row in hits.splitlines():
        line, offset, value = row.split(b":", 2)
        pos = int(offset)
        start = body.rfind(b"\n", 0, pos) + 1
        require(value == term.encode() and body[pos:].startswith(value), "Fixed string")
        locations.append((int(line), len(body[start:pos].decode("utf8")) + 1))
    return (
        not data["truncated"]
        and len(locations) == data["count"]
        and locations == [(r["line"], r["column"]) for r in data["matches"]]
    )


def diff(left, right, changes, elapsed):
    src, dst = left.read_text(), right.read_text()
    a, b = src.splitlines(), dst.splitlines()
    raw = command("diff", ["--normal", left, right], elapsed)
    # GNU normal format may describe different but equally valid edits.
    rebuilt = a.copy()
    commands = [line for line in raw.splitlines() if line[:1].isdigit()]
    for row in reversed(commands):
        m = re.fullmatch(rb"(\d+)(?:,(\d+))?([acd])(\d+)(?:,(\d+))?", row)
        require(m is not None, "GNU diff header")
        i, j = int(m[1]), int(m[4])
        rebuilt[i - int(m[3] != b"a") : int(m[2] or i)] = b[
            j - int(m[3] != b"d") : int(m[5] or j)
        ]
    require(rebuilt == b, "Independent reconstruction")
    return (
        apply(src, changes, "before", "after") == b
        and apply(dst, changes, "after", "before") == a
    )


def check(group):
    folder = WORK / group / VERSION
    src = HERE / "results" / ("revision-" + group + ".json")
    data = json.loads(src.read_bytes())
    require(
        data["seal"] == digest(folder.parent / "sealed.json")
        and data["run"] == json.loads((folder.parent / "sealed.json").read_bytes()),
        "Sealed report",
    )
    totals = Counter()
    elapsed = Counter()
    _, jobs = corpus(group)
    for i, ((key, a, b, q), r) in enumerate(
        zip(jobs, data["run"]["cases"], strict=True)
    ):
        paths = [folder / f"private-{i}-{j}.txt" for j in range(3)]
        require(
            key == r["case"]
            and [p.read_bytes().decode("utf8") for p in paths] == [a, b, b[:-1]],
            "Input",
        )
        outputs = {
            job: json.loads((folder / f"{i}-{job}.json").read_bytes())
            for job in r["jobs"]
        }
        require(
            all(seal(o) == r["jobs"][job]["response"] for job, o in outputs.items()),
            "Response",
        )
        checks = {
            "count": wc(outputs["count"], paths[1], elapsed),
            "literal": grep(outputs["literal"], paths[1], q, elapsed),
        }
        totals["no_match"] += outputs["literal"]["count"] == 0
        for job, lhs, rhs in (("compare", 0, 1), ("ending", 1, 2)):
            d = outputs[job]
            checks[job] = (
                not d["truncated"]
                and d["count"] == len(d["changes"])
                and diff(paths[lhs], paths[rhs], d["changes"], elapsed)
            )
        require(
            all(
                checks[j] == r["jobs"][j]["correct"]
                for j in ("count", "literal", "compare")
            ),
            "Conflicting verdict",
        )
        require(
            outputs["ending"]["count"] == int(b.endswith("\n\n")) and checks["ending"],
            "Final LF",
        )
        totals.update(checks)
        totals["last_blank"] += b.endswith("\n\n")
    return {
        "report": digest(src),
        "cases": len(jobs),
        "verified": totals,
        "seconds_including_launch": elapsed,
    }


if __name__ == "__main__":
    require(pin() == json.loads(PLAN.read_bytes()), "Environment")
    result = {
        "adapter": digest(Path(__file__)),
        "plan": digest(PLAN),
        "tools": {k: digest(v) for k, v in TOOLS.items()},
        "groups": {g: check(g) for g in SOURCES},
    }
    save(HERE / "results/revision-check.json", result)
    print(result["groups"])
