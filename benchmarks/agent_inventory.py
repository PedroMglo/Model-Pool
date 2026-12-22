"""Protocol tracks P02 and P03. Metadata only, without executing any task."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from media_inventory import DATA, SOURCES, git_blob, tree

REVISIONS = {
    "P02": ("Accenture/mcp-bench", "7a8eaeae83a842a2949080acc5473f65e1569daf"),
    "P03": ("eval-sys/mcpmark", "cd45b7f57923b9b3985467f5139927575f83141c"),
}
CANDIDATES = {"Math MCP", "Unit Converter", "Scientific Computing"}


def tasks(entries):
    files = {}
    ids = set()
    for path, entry in entries.items():
        if not path.startswith("tasks/"):
            continue
        file = DATA / "P02" / Path(path).name
        require(
            file.suffix == ".json" and git_blob(file.read_bytes()) == entry["sha"],
            "Task blob",
        )
        doc = json.loads(file.read_text())
        groups = doc["server_tasks"]
        n = 0
        local = 0
        distractions = 0
        for group in groups:
            servers = set(group["servers"])
            require(len(servers) == len(groups[0]["servers"]) > 0, "Width")
            for row in group["tasks"]:
                require(row["task_id"] not in ids, "Duplicate task")
                ids.add(row["task_id"])
                n += 1
                if servers <= CANDIDATES:
                    local += 1
                    distractions += bool(set(row["distraction_servers"]) - CANDIDATES)
        files[path] = {
            "sha256": digest(file),
            "declared": doc["total_tasks"],
            "counted": n,
            "server_count": len(groups[0]["servers"]),
            "groups": len(groups),
            "primary_candidates": local,
            "other_distraction_services": distractions,
        }
    require(len(files) == 3 and len(ids) == 104, "Missing tasks")
    return {
        "files": files,
        "unique": len(ids),
        "primary_filter": sorted(CANDIDATES),
        "limitation": "Screening by primary server only. Other services, data, tool effects, individual tasks and grading require review before isolation.",
    }


def filesystem(entries):
    groups = defaultdict(set)
    for path in entries:
        if path.startswith("tasks/filesystem/") and not path.endswith("/.gitkeep"):
            file = Path(path)
            groups[file.parent].add(file.name)
    require(
        groups
        and all(
            s == {"meta.json", "description.md", "verify.py"} for s in groups.values()
        ),
        "Task manifest",
    )
    return {
        "tasks": len(groups),
        "levels": dict(Counter(p.parts[2] for p in groups)),
        "categories": dict(Counter(p.parts[3] for p in groups)),
        "license_blob": entries["LICENSE"]["sha"],
        "guide_blob": entries["docs/mcp/filesystem.md"]["sha"],
        "limitation": "Upstream downloads test environments at runtime. No fixture acquired or verification script executed.",
    }


def run():
    verify()
    with patch.dict(SOURCES, REVISIONS):
        return {
            "protocol": LOCK,
            "adapter": digest(Path(__file__)),
            "tree_validator": digest(HERE / "media_inventory.py"),
            "sources": REVISIONS,
            "P02": tasks(tree("P02")),
            "P03": filesystem(tree("P03")),
            "executed": 0,
        }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
