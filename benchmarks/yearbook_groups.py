"""Post-hoc check of multiple numbered tables on a page. No new MCP calls."""

import json
from collections import Counter
from decimal import Decimal
from pathlib import Path

import yearbook as study
import yearbook_audit as audit
import yearbook_score as score
from check import HERE, LOCK, digest, require
from model_pool_mcp.qualification import seal


def recover(lines, shapes, page, wrap=0):
    """Match complete runs of 1..n to distinct shapes, independent of title order."""
    titles = [m[1].upper() for line in lines if (m := study.HEADER.match(line))]
    if (
        len(titles) < 2
        or len(set(titles)) != len(titles)
        or not set(titles) <= shapes.keys()
    ):
        return {}
    heights = {shapes[t][0]: t for t in titles}
    if len(heights) != len(titles):
        return {}
    runs = []
    for i, line in enumerate(lines):
        match = study.START.match(line)
        if not match:
            continue
        row = int(match[1])
        if row == 1:
            runs.append([])
        if not runs or row != len(runs[-1]) + 1:
            return {}
        runs[-1].append(i)
    if Counter(map(len, runs)) != Counter(heights.keys()):
        return {}
    extra = {}
    for run in runs:
        table = heights[len(run)]
        for row, i in enumerate(run, 1):
            parsed = next(study.parse(lines[i : i + 1 + wrap], shapes[table]), None)
            if not parsed or parsed[:2] != (row, 1):
                return {}
            last = i + parsed[2]
            if lines[last - 1].split()[-1] != str(row):
                return {}
            for j, value in enumerate(parsed[3], 1):
                if value is not None:
                    extra[table, row, j] = [(page, [i + 1, last], value)]
    return extra


def augment(pages, shapes, current, wrap=0):
    groups = []
    for p in pages:
        if p["native"]["status"] != "ok":
            continue
        result = recover(p["native"]["text"].splitlines(), shapes, p["page"], wrap)
        if result:
            groups.append(result)
    counts = Counter(t for g in [current, *groups] for t in {k[0] for k in g})
    return {
        k: v
        for g in groups
        if all(counts[t] == 1 for t, _, _ in g)
        for k, v in g.items()
    }


def report():
    original = json.loads(audit.RESULT.read_text())
    validation = HERE / "results/yearbook-audit.json"
    require(
        json.loads(json.dumps(audit.report())) == json.loads(validation.read_text()),
        "Audit changed",
    )
    result = {}
    for key, spec in study.SOURCES.items():
        _, _, pages, outputs = score.read(key)
        native = outputs["native"]
        strict = augment(pages, spec["tables"], native)
        delta = augment(pages, spec["tables"], native, wrap=2)
        require(all(delta[k] == v for k, v in strict.items()), "Regression")
        require(not delta.keys() & native.keys(), "Overlap")
        new = {**native, **delta}
        labels = score.labels(key)
        held = {k for k in labels if (key, k[0]) != ("gdp", "1")}
        require(delta.keys() <= held, "Scope")
        before = original["results"][key]["evaluation"]["methods"]["native"]
        after = score.evaluate(held, labels, study.methods(new, outputs["raster"]))[
            "methods"
        ]["native"]
        raw = audit.workbook(key)
        mapping = audit.pages(key)
        require(
            after["accepted"] - before["accepted"] == len(delta),
            "Non-numeric references",
        )
        result[key] = {
            "single_line_added": len(strict),
            "single_line_correct": sum(
                Decimal(v[0][2]) == labels[k] for k, v in strict.items()
            ),
            "added": len(delta),
            "by_table": dict(Counter(k[0] for k in delta)),
            "correct": after["correct"] - before["correct"],
            "xml_exact": sum(Decimal(v[0][2]) == raw[k] for k, v in delta.items()),
            "wrong_page": sum(
                mapping[t][i] != v[0][0] for (t, i, _), v in delta.items()
            ),
            "seal": seal(sorted(delta.items())),
            "native_after": {k: v for k, v in after.items() if not k.startswith("vs_")},
        }
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "audit": digest(validation),
        "scope": "Post hoc. Reuse sealed native text and known dimensions. Distinct heights, complete consecutive line numbers repeated at both margins. First one line, then allow up to two continuation lines. Same two documents. No independent replication, no promotion.",
        "results": result,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
