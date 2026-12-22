"""Build the offline research explorer. Never changes the serving catalog."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    source = ROOT / "docs/team-models.json"
    data = json.loads(source.read_text())
    rows = data["models"]
    assert len({r["id"] for r in rows}) == len(rows)
    catalog = json.loads((ROOT / "src/model_pool_mcp/catalog.json").read_text())
    local = {m["source"]: m["id"] for m in catalog["models"] if m["installable"]}
    for row in rows:
        assert row["priority"] in ("A", "B", "C", "R", "L")
        assert re.fullmatch(r"[a-zA-Z0-9._-]+/[a-zA-Z0-9._-]+", row["id"])
        assert re.fullmatch(r"[0-9a-f]{40}", row["revision"])
        assert row["source"] in [
            host + row["id"] + "/tree/" + row["revision"]
            for host in ("https://github.com/", "https://huggingface.co/")
        ]
        if "local" in row:
            assert row["priority"] == "L"
            assert local.pop(row["id"]) == row["local"]["id"]
            assert row["local"]["revision"] == row["revision"]
    assert not local, "Review newly installed providers before regenerating"
    template = Path(__file__).with_suffix(".html").read_text()
    report = json.loads((ROOT / "docs/team-results.json").read_text())
    data["experiments"] = {
        "index": report["speech"]["test"],
        "forecast": report["forecast"],
        "archive": report["archive_repeat"]["test"],
        "development": report["archive_repeat"]["dev"],
    }
    content = json.dumps(data, ensure_ascii=False).replace("<", r"\u003c")
    target = ROOT / "artifacts/equipas.html"
    target.parent.mkdir(exist_ok=True)
    target.write_text(template.replace("/*DATA*/null", content))
    print(target)


if __name__ == "__main__":
    main()
