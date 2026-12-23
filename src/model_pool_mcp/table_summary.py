"""Bounded streaming CSV projections and independent aggregate checks."""

import csv
import hashlib
import os
import re
from decimal import Decimal, localcontext

from .native import require

MAX_BYTES = 64 * 1024**2
MAX_RECORD = 256 * 1024
NUMBER = re.compile(r"[+-]?[0-9]{1,18}(?:\.[0-9]{1,8})?")


def key_digest(keys, check):
    """UTF-8 preserves Unicode scalar order. Lengths delimit even multiline IDs."""
    digest = hashlib.sha256()
    for i, key in enumerate(sorted(keys)):
        if i % 1024 == 0:
            check()
        raw = key.encode("utf-8")
        digest.update(len(raw).to_bytes(4, "big"))
        digest.update(raw)
    return digest.hexdigest()


def _records(stream, ext, delimiter, check):
    require(os.fstat(stream.fileno()).st_size <= MAX_BYTES, "input_limit")
    remaining = MAX_RECORD

    def lines():
        nonlocal remaining
        first = True
        total = 0
        while raw := stream.readline(remaining + 1):
            check()
            total += len(raw)
            remaining -= len(raw)
            require(remaining >= 0 and total <= MAX_BYTES, "input_limit")
            yield raw.decode("utf-8-sig" if first else "utf-8")
            first = False

    delimiter = delimiter or ("\t" if ext == "tsv" else ",")
    reader = csv.reader(lines(), delimiter=delimiter, strict=True)
    for row in reader:
        remaining = MAX_RECORD
        yield row, reader.line_num


def project_records(stream, ext, spec, check):
    reader = _records(stream, ext, spec.delimiter, check)
    header, line = next(reader, ([], 0))
    require(0 < len(header) <= 64, "table")
    # Unnamed index columns are common. Never rename, include or guess them.
    selected = set(spec.columns) | set(spec.equals)
    require(all(header.count(name) == 1 for name in selected), "column")
    positions = {key: header.index(key) for key in selected}
    rows, records, lines = [], [], []
    characters = index = 0
    following = None
    for row, end_line in reader:
        start_line, line = line + 1, end_line
        if not row:
            continue
        require(len(row) == len(header), "table")
        index += 1
        require(index <= 1_000_000, "input_limit")
        if index < spec.first_record or any(
            row[positions[k]] != value for k, value in spec.equals.items()
        ):
            continue
        size = sum(len(row[positions[k]]) for k in spec.columns)
        if len(rows) == spec.record_count or characters + size > 100_000:
            require(rows, "input_limit")
            following = index
            break
        characters += size
        rows.append({k: row[positions[k]] for k in spec.columns})
        records.append(index)
        lines.append([start_line, line])
    check()
    return {
        "rows": rows,
        "records": records,
        "line_ranges": lines,
        "column_indices": {k: positions[k] + 1 for k in spec.columns},
        "returned": len(rows),
        "characters": characters,
        "next_record": following,
        "has_more": following is not None,
    }


def summarize(stream, ext, spec, check):
    reader = _records(stream, ext, spec.delimiter, check)
    header, _ = next(reader, (None, 0))
    require(
        header
        and len(header) <= 64
        and all(x.strip() for x in header)
        and len(header) == len(set(header)),
        "table",
    )
    columns = {name: i for i, name in enumerate(header)}
    require(
        set(spec.group_by) <= columns.keys()
        and spec.equals.keys() <= columns.keys()
        and (spec.sum_column is None or spec.sum_column in columns),
        "column",
    )
    require(spec.unique_by is None or spec.unique_by in columns, "column")
    identity = columns.get(spec.unique_by)
    seen = set()
    filters = [(columns[k], v) for k, v in spec.equals.items()]
    group = [columns[k] for k in spec.group_by]
    amount = columns.get(spec.sum_column)
    groups = {}
    scanned = matched = 0
    with localcontext() as ctx:
        ctx.prec = 40
        for row, _ in reader:
            if not row:
                continue
            require(len(row) == len(header), "table")
            scanned += 1
            require(scanned <= 1000000, "input_limit")
            if any(row[i] != value for i, value in filters):
                continue
            if identity is not None:
                token = row[identity]
                require(token.strip() and token not in seen, "identity_conflict")
                require(len(token) <= 128 and len(seen) < 100_000, "input_limit")
                seen.add(token)
            key = tuple(row[i] for i in group)
            require(all(len(s) <= 256 for s in key), "input_limit")
            count, value = groups.get(key, (0, Decimal(0)))
            if amount is not None:
                token = row[amount]
                require(NUMBER.fullmatch(token), "invalid_number")
                value += Decimal(token)
            groups[key] = count + 1, value
            require(len(groups) <= 1000, "group_limit")
            matched += 1
    check()
    require(spec.expected_matches in (None, matched), "coverage_conflict")
    require(matched, "empty_result")
    if spec.expected_keys_sha256 is not None:
        require(
            identity is not None
            and key_digest(seen, check) == spec.expected_keys_sha256,
            "identity_conflict",
        )
    return {
        **({"keys_checked": True} if spec.expected_keys_sha256 is not None else {}),
        "scanned": scanned,
        "matched": matched,
        "group_by": spec.group_by,
        "sum_column": spec.sum_column,
        "groups": [
            {
                "key": list(key),
                "count": n,
                **({"sum": format(total, "f")} if amount is not None else {}),
            }
            for key, (n, total) in sorted(groups.items())
        ],
        "limitations": [
            "Exact text filters. Counts exclude blank records. Decimal sums are strings.",
            "Checks cover the supplied rows and filters only.",
        ],
    }


def verify_summary(stream, ext, spec, result, check):
    """Re-read by header name, accumulating signed units of 10^-8 as integers."""
    stream.seek(0)

    def lines():
        consumed = 0
        while raw := stream.readline(MAX_RECORD + 1):
            check()
            consumed += len(raw)
            require(len(raw) <= MAX_RECORD and consumed <= MAX_BYTES, "input_limit")
            yield raw.decode("utf-8-sig" if consumed == len(raw) else "utf-8")

    delimiter = spec.delimiter or {"csv": ",", "tsv": "\t"}[ext]
    reader = csv.DictReader(lines(), delimiter=delimiter, strict=True)
    header = reader.fieldnames or []
    required = set(spec.group_by) | set(spec.equals)
    if spec.sum_column:
        required.add(spec.sum_column)
    if spec.unique_by:
        required.add(spec.unique_by)
    require(
        0 < len(header) <= 64
        and all(x.strip() for x in header)
        and len(set(header)) == len(header)
        and required <= set(header),
        "verification_conflict",
    )
    counts = {}
    seen = set()
    scanned = 0
    for row in reader:
        scanned += 1
        require(scanned <= 1000000, "input_limit")
        require(None not in row and None not in row.values(), "verification_conflict")
        if not spec.equals.items() <= row.items():
            continue
        if spec.unique_by:
            key = row[spec.unique_by]
            require(key.strip() and key not in seen, "verification_conflict")
            require(len(key) <= 128 and len(seen) < 100_000, "input_limit")
            seen.add(key)
        group = tuple(row[name] for name in spec.group_by)
        require(all(len(s) <= 256 for s in group), "input_limit")
        n, units = counts.get(group, (0, 0))
        if spec.sum_column:
            value = row[spec.sum_column]
            require(NUMBER.fullmatch(value), "verification_conflict")
            whole, _, fraction = value.partition(".")
            units += int(whole + fraction.ljust(8, "0"))
        counts[group] = n + 1, units
        require(len(counts) <= 1000, "group_limit")
    matched = sum(n for n, _ in counts.values())
    if spec.expected_keys_sha256 is not None:
        # Build the verifier's input independently from the second CSV pass.
        from struct import pack

        audit = hashlib.sha256()
        for i, raw in enumerate(sorted(key.encode("utf-8") for key in seen)):
            if i % 1024 == 0:
                check()
            audit.update(pack(">I", len(raw)) + raw)
        require(
            spec.unique_by
            and len(seen) == matched
            and audit.hexdigest() == spec.expected_keys_sha256
            and result.get("keys_checked") is True,
            "verification_conflict",
        )
    else:
        require("keys_checked" not in result, "verification_conflict")
    require(
        matched
        and spec.expected_matches in (None, matched)
        and type(result.get("scanned")) is int
        and type(result.get("matched")) is int
        and scanned == result.get("scanned")
        and matched == result.get("matched")
        and result.get("group_by") == spec.group_by
        and result.get("sum_column") == spec.sum_column
        and isinstance(result.get("groups"), list)
        and len(counts) == len(result["groups"]),
        "verification_conflict",
    )
    for g in result["groups"]:
        require(
            isinstance(g, dict)
            and isinstance(g.get("key"), list)
            and all(isinstance(s, str) for s in g["key"])
            and type(g.get("count")) is int,
            "verification_conflict",
        )
        pair = counts.pop(tuple(g["key"]), None)
        require(pair and pair[0] == g.get("count"), "verification_conflict")
        if spec.sum_column:
            expected = Decimal(f"{pair[1]}e-8")
            value = g.get("sum")
            require(
                isinstance(value, str)
                and re.fullmatch(r"-?[0-9]{1,24}(?:\.[0-9]{1,8})?", value)
                and Decimal(value) == expected,
                "verification_conflict",
            )
        else:
            require("sum" not in g, "verification_conflict")
    require(not counts, "verification_conflict")
    check()
    return "integer_table_recount"
