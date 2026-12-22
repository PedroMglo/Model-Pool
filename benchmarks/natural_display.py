"""Independent, local display cross-check. Fail without printing private content."""

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
root = HERE.parent / "artifacts/benchmarks/v1/naturalview"
decoder = json.JSONDecoder()


def read(path, sha):
    data = path.read_bytes()
    assert hashlib.sha256(data).hexdigest() == sha
    return json.loads(data)


def entity(line):
    m = re.match(r"(Texto|Text) (\d+) \[(\d+), (\d+)\) · ", line)
    label, pos = decoder.raw_decode(line, m.end())
    assert line.startswith(" — ", pos)
    text, end = decoder.raw_decode(line, pos + 3)
    assert end == len(line)
    return (m[1], int(m[2]) - 1, int(m[3]), int(m[4]), label, text)


def passage(line):
    m = re.match(r"(?:p\.(\d+) )?L(\d+)(?: C(\d+))? ", line)
    text, end = decoder.raw_decode(line, m.end())
    return (int(m[1] or "0"), int(m[2]), int(m[3] or "1"), text), line[end:]


def expected_passage(d):
    return (d.get("page") or 0, d["line"], d.get("column", 1), d["text"])


def main():
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    counts = Counter()
    for kind, sha in (
        ("ner", "4352e19a1515403c96b3cc539a70e93a4b5d0ffd848ccd5fa9fd3dacb69b9070"),
        ("line", "04217e89e0d7553f80008129997eaac09cad832cee758c64bcf600a35645cd42"),
    ):
        proof = read((HERE / "results") / (kind + "-replay.json"), sha)
        for name, h in proof["lock"]["files"].items():
            row = read(root / name, h)
            out = row["out"]
            pt = row["key"][-1] == "pt"
            if out["status"] == "abstain":
                assert row["key"][0] == "empty" and not out.get("result")
                counts["negative"] += 1
                continue
            lines = out["answer"].splitlines()
            data = out["result"]
            if kind == "ner":
                hits = data["entities"]
                visible = [entity(s) for s in lines[-len(hits) :]]
                expected = [
                    (
                        "Texto" if pt else "Text",
                        i["text_index"],
                        i["start"],
                        i["end"],
                        i["label"],
                        i["text"],
                    )
                    for i in hits
                ]
                assert visible == expected
                missing = set(range(data["text_count"])) - {e[1] for e in visible}
                assert list(map(int, re.findall(r"\d+", lines[0]))) == [
                    data["text_count"] - len(missing),
                    data["text_count"],
                ]
                assert len(lines) == len(hits) + 2 + bool(missing)
                if missing:
                    assert list(map(int, re.findall(r"\d+", lines[1]))) == [
                        v + 1 for v in sorted(missing)
                    ]
                counts["entity"] += len(hits)
                counts["empty_texts"] += len(missing)
            else:
                assert len(lines) == 11
                for line, i in zip(lines[:10], data["alignments"][:10], strict=True):
                    left, more = passage(line)
                    assert more.startswith(" ↔ ")
                    right, more = passage(more[3:])
                    assert left == expected_passage(
                        i["source"]
                    ) and right == expected_passage(i["target"])
                    assert more == f" ({i['cosine']:.3f})"
                    counts["visible_pairs"] += 1
                assert list(map(int, re.findall(r"\d+", lines[-1]))) == [
                    10,
                    len(data["alignments"]),
                ]
                counts["structured_pairs"] += len(data["alignments"])
    print(json.dumps(counts))


if __name__ == "__main__":
    main()
