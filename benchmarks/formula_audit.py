"""Locate failures before rendering on sealed documents. No new OCR or scoring."""

import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, LOCK, digest, require
from olm_inventory import INDEX, RAW
from olm_score import read, verified


def delimiters(text, dollars):
    """Count candidate spans in upstream order. Contents need not be equations."""
    brackets = [r"\\\((.+?)\\\)", r"\\\[(.+?)\\\]"]
    currency = [r"\$\$(.+?)\$\$", r"\$(.+?)\$"]
    counts = []
    for group in (brackets, currency if dollars else []):
        found = 0
        for pattern in group:
            text, n = re.subn(pattern, "", text, flags=re.DOTALL)
            found += n
        counts.append(found)
    return tuple(counts)


def stage(page, tests):
    text = page["text"]
    counts = Counter(documents=1, checks=len(tests))
    if not text.strip():
        counts["no_output"] = len(tests)
        return counts
    counts["readable"] = 1
    counts["with_formula_comment"] = int(
        bool(re.search(r"<!--[^>]*formula[^>]*-->", text, re.IGNORECASE))
    )
    brackets, dollars = delimiters(text, True)
    if brackets:
        counts["bracket_candidate"] = len(tests)
    elif dollars:
        ignored = sum(bool(t.get("ignore_dollar_delimited")) for t in tests)
        counts["dollar_only"] = len(tests) - ignored
        counts["no_delimiter"] = ignored
    else:
        counts["no_delimiter"] = len(tests)
    return counts


def audit():
    sources, stages = {}, {}
    properties = {}
    for key, group in read(INDEX)["groups"].items():
        if "math" not in group["properties"]:
            continue
        by_pdf = defaultdict(list)
        for line in (RAW / f"{key}.jsonl").read_text().splitlines():
            if line.strip():
                test = json.loads(line)
                if test["type"] == "math":
                    by_pdf[test["pdf"]].append(test)
        properties[key] = {digest(RAW / "pdfs" / p): rows for p, rows in by_pdf.items()}
    for arm in ("read_page", "ocr", "analyze_document"):
        job, pages = verified(arm)
        path = HERE / "results" / ("d01-" + arm.replace("_", "-") + ".json")
        baseline = read(path)
        require(
            baseline["sealed"] == job["sealed"]
            and baseline["receipt"] == job["receipt"],
            "Source",
        )
        sources[arm] = digest(path)
        groups = {}
        for key, docs in properties.items():
            summary = Counter()
            for h, tests in docs.items():
                summary.update(stage(pages[h], tests))
            actual = baseline["groups"][key][arm]["properties"]["math"]
            require(actual["checks"] == summary["checks"], "Population")
            groups[key] = {**summary, "published_hits": actual["correct"]}
        stages[arm] = groups
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inventory": digest(INDEX),
        "reader": digest(HERE / "olm_score.py"),
        "sources": sources,
        "groups": stages,
        "scope": "Diagnostic only. Count checks by availability of any candidate on its page before rendering. Currency and unrelated text can create delimiters. A candidate does not imply a formula or a match. Formula comments counted per page. Reuse published hits without running or changing the evaluator.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
