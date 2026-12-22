"""Independent coordinate and rounding audit. Display guards are post-hoc."""

import csv
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import bulletin as study
import bulletin_score as score
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import seal

RESULT = HERE / "results/bulletin.json"


def expected_pages(index):
    matches = re.findall(
        r'pdf/sec7_(\d+)\.pdf".*?csv\.php\?tbl=T07\.([0-9A-Za-z]+)"', index
    )
    mapping = {k: int(p) for p, k in matches}
    require(
        len(mapping) == len(matches) and set(mapping) == set(study.COLUMNS),
        "Table locators",
    )
    return mapping


def units(text):
    signed = text.lstrip("+-")
    integer, _, part = signed.partition(".")
    require(integer.isdigit() and (part.isdigit() or not part), "Non decimal")
    return int(integer + part) * (-1 if text.startswith("-") else 1), 10 ** len(part)


def close_enough(value, target):
    # y / u rounds to x / v within half a displayed step of 1 / v.
    x, v = units(value)
    y, u = units(target)
    return 2 * abs(x * u - y * v) <= u


def protect(answers):
    # Each cell votes once, including when both readers agree on it.
    columns = defaultdict(Counter)
    rows = defaultdict(Counter)
    for (table, year, column), refs in answers.items():
        precision = units(refs[0][2])[1]
        columns[table, column][precision] += 1
        rows[table, year][precision] += 1

    def supported(votes, p):
        n = sum(votes.values()) - 1
        return n >= 3 and (votes[p] - 1) * 2 > n

    methods = {"row": {}, "column": {}, "both": {}}
    for key, refs in answers.items():
        table, year, column = key
        p = units(refs[0][2])[1]
        same_row = supported(rows[table, year], p)
        same_col = supported(columns[table, column], p)
        if same_row:
            methods["row"][key] = refs
        if same_col:
            methods["column"][key] = refs
        if same_row and same_col:
            methods["both"][key] = refs
    return methods


def labels():
    data = {}
    for k in study.COLUMNS:
        with (study.DATA / f"{k}.csv").open(encoding="latin1") as source:
            reader = csv.reader(source)
            require(
                next(reader)[:4] == ["MSN", "YYYYMM", "Value", "Column_Order"],
                "Columns",
            )
            for _, period, value, position, _, unit in reader:
                year, month = divmod(int(period), 100)
                if month != 13 or year not in study.YEARS:
                    continue
                key = k, year, int(position)
                require(key not in data and unit, "Coordinate")
                if value.lstrip("+-").replace(".", "", 1).isdigit():
                    data[key] = value
    return data


def report():
    original = json.loads(RESULT.read_text())
    plan = original["receipt"]
    require(
        plan == json.loads(study.PLAN.read_text()) and plan["protocol"] == LOCK, "Plan"
    )
    require(
        all(digest(study.DATA / k) == v for k, v in plan["files"].items())
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items()),
        "Input drift",
    )
    proof = json.loads((study.DEST / "seal").read_text())
    require(seal(proof) == original["evidence"], "Evidence")
    pages = []
    for n in range(1, study.N + 1):
        path = study.DEST / f"{n}.json"
        require(digest(path) == proof["files"][path.name], "Page changed")
        pages.append(json.loads(path.read_text()))
    outputs = {}
    for name in ("native", "raster"):
        found, outputs[name] = score.locate(pages, name)
        require(found == original["locations"][name], "Different page candidates")
    outputs["agreement"], outputs["complement"] = score.combine(
        outputs["native"], outputs["raster"]
    )
    require(
        seal({name: sorted(items.items()) for name, items in outputs.items()})
        == original["predictions"],
        "Predictions",
    )
    outputs.update(protect(outputs["complement"]))
    expected = expected_pages((study.DATA / "index.html").read_text(encoding="latin1"))
    truth = labels()
    summaries = {}
    for mode, candidates in outputs.items():
        by_table = {}
        for table, page in expected.items():
            keys = {key for key in truth if key[0] == table}
            accepted = keys.intersection(candidates)
            errors = Counter()
            for key in accepted:
                refs = candidates[key]
                if not all(p == page for p, _, _ in refs):
                    errors["wrong_page"] += 1
                elif not close_enough(refs[0][2], truth[key]):
                    errors["different_value"] += 1
            right = len(accepted) - sum(errors.values())
            by_table[table] = {
                "eligible": len(keys),
                "accepted": len(accepted),
                "correct": right,
                "wrong_page": errors["wrong_page"],
                "different_value": errors["different_value"],
            }
            if mode in score.MODES:
                source = original["tables"][table]
                require(
                    len(keys) == source["eligible"]
                    and len(accepted) == source["modes"][mode]["accepted"]
                    and right == source["modes"][mode]["correct"],
                    "Independent recheck",
                )
        total = Counter()
        for table, counts in by_table.items():
            if table != "01":
                total.update(counts)
        summaries[mode] = {"evaluation": dict(total), "by_table": by_table}
    return {
        "protocol": LOCK,
        "source": digest(RESULT),
        "adapter": digest(Path(__file__)),
        "scope": "Audit of sealed predictions. Page identifiers derived from the PDF links adjoining the CSV references on EIA's index. CSV order and integer ratios for numeric agreement. Diagnostic filters on the complement, each requires a strict majority of at least three other reported cells (same row, same column, or both) matching the number of decimal places. No accuracy claim outside this bulletin.",
        "page_links": expected,
        "modes": summaries,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
