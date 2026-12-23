"""Read a pinned benchmark CSV with a short-lived MCP file grant."""

import hashlib

from model_pool_mcp.references import grant, revoke


async def project(session, path, sha256, columns, *, equals=None, count=100):
    token = grant(path, ttl=300)["file_ref"]
    try:
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != sha256:
                raise ValueError("CSV input differs from pinned revision")
        first, calls, records = 1, 0, []
        selection = equals or {}
        while first is not None:
            request = {
                "file_ref": token,
                "capabilities": ["rows"],
                "inputs": {
                    "record_window": {
                        "columns": columns,
                        "first_record": first,
                        "record_count": count,
                        "equals": selection,
                    }
                },
            }
            reply = await session.call_tool("analyze", {"request": request})
            out = reply.structuredContent
            if reply.isError or not out or out["status"] != "ok":
                raise ValueError("CSV projection failed")
            page = out["result"]
            calls += 1
            if page["returned"] != len(page["rows"]) or page["has_more"] != (
                page["next_record"] is not None
            ):
                raise ValueError("CSV page receipt mismatch")
            for index, lines, row in zip(
                page["records"], page["line_ranges"], page["rows"], strict=True
            ):
                if (
                    set(row) != set(columns)
                    or any(
                        row[key] != value
                        for key, value in selection.items()
                        if key in row
                    )
                    or index < first
                    or len(lines) != 2
                    or not 1 < lines[0] <= lines[1]
                    or records
                    and (index <= records[-1][0] or lines[0] <= records[-1][1][1])
                ):
                    raise ValueError("Record filter, physical lines or cursor mismatch")
                records.append((index, lines, row))
            first = page["next_record"]
            if first is not None and (not page["rows"] or first <= records[-1][0]):
                raise ValueError("Missing continuation")
        return records, {"calls": calls, "records": len(records)}
    finally:
        revoke(token)
