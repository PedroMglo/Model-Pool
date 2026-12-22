"""Check a bounded delivery list against a separate name/size manifest via MCP.

Supply a trusted manifest and an independent file listing as (name, bytes) pairs.
Only fingerprints and byte counts are sent. Never extracts or imports packages.
"""

import hashlib
import json


def require(condition):
    if not condition:
        raise ValueError("Invalid manifest or unverified reconciliation")


def entries(rows):
    names = set()
    for name, size in rows:
        require(isinstance(name, str) and name and name not in names)
        require(type(size) is int and 0 <= size < 10**18 and len(names) < 100000)
        names.add(name)
        raw = json.dumps(
            [name, size], ensure_ascii=False, separators=(",", ":")
        ).encode()
        yield hashlib.sha256(raw).hexdigest(), size
    require(names)


def inputs(declared):
    keys = sorted(key for key, _ in entries(declared))
    digest = hashlib.sha256()
    for key in keys:
        digest.update(b"\x00\x00\x00\x40" + key.encode("ascii"))
    return {
        "table_summary": {
            "expected_keys_sha256": digest.hexdigest(),
            "unique_by": "entry",
            "expected_matches": len(keys),
            "sum_column": "bytes",
        }
    }


def write_inventory(stream, observed):
    stream.write("entry,bytes\n")
    for key, size in entries(observed):
        stream.write(f"{key},{size}\n")


def verified_bytes(response, spec):
    """Fail closed on older servers, partial results or mismatched certificates."""
    require(response.get("status") == "ok")
    first, proof = response["evidence"]
    ids = [first["id"], proof["id"]]
    result = response["result"]
    execution = response["execution"]
    method = "integer_table_recount"
    require(
        len(set(ids)) == 2
        and first["capability"] == "stats"
        and not first["depends_on"]
        and proof["capability"] == method
        and proof["depends_on"] == ids[:1]
        and response["result_evidence"]["stats"] == ids
        and execution["generative_calls"] == execution["models_loaded"] == 0
        and execution["steps"] == ["stats"]
        and execution["steps_used"] == 2
        and execution["critical_checks"]
        == [
            {
                "goal": "stats",
                "capability": "stats",
                "method": method,
                "verified": True,
                "proposal_id": ids[0],
                "verification_id": ids[1],
            }
        ]
        and result["verification"] == {"method": method, "verified": True}
        and result.get("keys_checked") is True
        and result["scanned"] == result["matched"] == spec["expected_matches"]
        and result["sum_column"] == spec["sum_column"]
        and result["group_by"] == []
    )
    (group,) = result["groups"]
    require(
        group["key"] == []
        and group["count"] == result["matched"]
        and group["sum"].isascii()
        and group["sum"].isdecimal()
    )
    return int(group["sum"])


async def reconcile(tool, token, declared):
    """Call as await reconcile(client.tool, file_ref, declared) on a local server."""
    spec = inputs(declared)
    info = await tool("capabilities")
    require("expected_keys_sha256" in info["contracts"]["stats"]["table_summary"])
    req = {
        "capabilities": ["stats"],
        "file_ref": token,
        "inputs": spec,
        "policy": {
            "risk": "critical",
            "max_steps": 2,
            "max_threads": 1,
            "max_seconds": 20,
            "max_mib": 1024,
        },
    }
    dry = await tool("preview", request=req)
    require(
        dry["status"] == "preview"
        and dry["planning"]["table_summary"].get("check_keys") is True
        and dry["planning"]["graph"][-1]["capability"] == "integer_table_recount"
        and not dry["execution"]["steps"]
    )
    return verified_bytes(await tool("analyze", request=req), spec["table_summary"])
