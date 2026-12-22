"""Small bounded operations with explicit evidence locations."""

import csv
import io
import math
import operator
import re
import statistics
import unicodedata
from decimal import Decimal

from .decisions import normalize
from .errors import PoolError


def require(condition, code="insufficient_data"):
    if not condition:
        raise PoolError(code, code)


def equation_parts(instruction):
    """Keep the entire expression. Never search ahead for a parseable suffix."""
    text = instruction.strip()
    if ":" in text:
        header, text = text.split(":", 1)
        require(
            not re.search(r"[=+*/^−-]|\d\s*$", header),
            "equations",
        )
    else:
        text = re.sub(
            r"^(?:please\s+)?(?:(?:solve|resolve|resolva)\s+)?"
            r"(?:(?:the |o |a |as )?(?:following |seguinte )?"
            r"(?:(?:linear )?system(?: of (?:linear )?equations)?|"
            r"sistema(?: linear)?(?: de equa(?:çõ|co)es(?: lineares)?)?|"
            r"(?:linear )?equations?|equa(?:ção|cao|ções|coes)(?: linear(?:es)?)?)\s+)?",
            "",
            text,
            count=1,
            flags=re.IGNORECASE,
        )
    text = text.strip().replace("−", "-")
    if text.endswith((".", "?")):
        text = text[:-1]
    require(
        re.fullmatch(r"[a-zA-Z0-9\s.*+,;=-]+", text)
        and not re.search(r"[\d.][^\S\n]+[\d.]", text),
        "equations",
    )
    parts = re.split(r"[,;\n]|\s+(?:and|e)\s+", text.lower())
    require(1 <= len(parts) <= 32, "equations")
    return parts


def equations(instruction):
    """Parse sums of rational decimal coefficients, never evaluate expressions."""
    parts = equation_parts(instruction)
    names = set()
    rows = []
    for part in parts:
        require(part.count("=") == 1, "equations")
        row = {"": Decimal(0)}
        for sign, side in zip((1, -1), part.split("=")):
            side = re.sub(r"\s+", "", side)
            require(side, "equations")
            if side[0] not in "+-":
                side = "+" + side
            while side:
                m = re.match(
                    r"([+-])(?:(\d{1,10}(?:\.\d{1,8})?)\*?([a-z])?|([a-z]))(?=[+-]|$)",
                    side,
                )
                require(m and not m[0].endswith("*"), "equations")
                var = m[3] or m[4] or ""
                if var:
                    names.add(var)
                row[var] = row.get(var, 0) + sign * Decimal(m[1] + (m[2] or "1"))
                side = side[m.end() :]
        rows.append(row)
    require(names, "equations")
    names = sorted(names)

    def coefficient(value):
        # The worker contract transports numbers as floats and reads str(value).
        # Reject any coefficient which that transport would silently change.
        n = float(value)
        require(abs(n) <= 1e9 and Decimal(str(n)) == value, "equations")
        return n

    return (
        names,
        [[coefficient(row.get(v, 0)) for v in names] for row in rows],
        [coefficient(-row[""]) for row in rows],
    )


def numeric(value):
    try:
        n = float(value.replace(",", "."))
        if math.isfinite(n) and abs(n) <= 1e9:
            return n
    except ValueError:
        pass
    return None


class Table:
    def __init__(self, source, text, ext, args=()):
        lines = source.splitlines()
        require(lines, "table")
        sep = "\t" if ext == "tsv" else max((",", ";", "\t"), key=lines[0].count)
        reader = csv.reader(io.StringIO(source), delimiter=sep, strict=True)
        self.headers = next(reader)
        require(
            0 < len(self.headers) <= 64
            and all(self.headers)
            and len(set(self.headers)) == len(self.headers),
            "table",
        )
        self.rows = []
        for i, row in enumerate(reader, 1):
            if row:
                require(len(row) == len(self.headers) and i <= 10000, "table")
                self.rows.append((i, dict(zip(self.headers, row))))
        self.text = normalize(text)
        self.fields = {normalize(k): k for k in self.headers}
        require(len(self.fields) == len(self.headers), "table")
        limit = re.search(
            r"\b(?:top|primeir[oa]s?|first|limit(?:e)?)\s+(\d+)\b", self.text
        )
        self.limit = int(limit[1]) if limit else None
        require(self.limit is None or 1 <= self.limit <= 100, "row_limit")
        self.sorted = False
        self.filtered = False
        self.group = None
        predicate = re.compile(r"([\w.]+)\s*(>=|<=|!=|==|=|<|>)\s*([^\s;]+)")
        self.target = predicate.sub(" ", self.text)
        for match in predicate.finditer(self.text):
            key = self.fields.get(match[1])
            require(key, "column")
            op = {
                "=": operator.eq,
                "==": operator.eq,
                ">": operator.gt,
                "<": operator.lt,
                "!=": operator.ne,
                ">=": operator.ge,
                "<=": operator.le,
            }[match[2]]
            value = match[3].strip("\"',?")
            token = re.fullmatch(r"__arg(\d+)__", value)
            if token:
                require(int(token[1]) < len(args), "filter")
                value = normalize(args[int(token[1])])
            require(value, "filter")
            num = numeric(value)
            if num is not None:
                require(
                    all(numeric(row[key]) is not None for _, row in self.rows), "column"
                )
                self.rows = [r for r in self.rows if op(numeric(r[1][key]), num)]
            else:
                self.rows = [r for r in self.rows if op(normalize(r[1][key]), value)]
            self.filtered = True
        if re.search(r"\b(?:filter\w*|filtr\w*)\b", self.text):
            require(self.filtered, "filter")
        require(self.rows, "empty_result")
        # Consume an explicit introducer in full, even if its key is missing.
        # Otherwise "sort rows by price" can silently order a column named rows.
        order = re.search(
            r"\b(?:sort\w*|ordena\w*)\s+"
            r"(?:(?:(?:the\s+)?rows\s+|(?:as\s+)?linhas\s+)?"
            r"(?:by|por)(?:\s+|$))?+"
            r"([\w.]*)",
            self.text,
        )
        if order:
            key = self.fields.get(order[1])
            require(key, "column")
            numbers = all(numeric(r[key]) is not None for _, r in self.rows)
            self.rows.sort(
                key=lambda r: numeric(r[1][key]) if numbers else r[1][key],
                reverse=bool(re.search(r"\b(desc\w*|decrescente)\b", self.text)),
            )
            self.target = self.target.replace(order[0], " ")
            self.sorted = True
        group = re.search(r"(?:group\w* by|agrupa\w* por)\s+([\w.]+)", self.text)
        if group:
            self.group = self.fields.get(group[1])
            require(self.group, "column")

    def series(self):
        possible = [k for k in self.headers if k != self.group]
        # Never replace an explicitly named, incomplete measurement with
        # another numeric field (typically an ID, timestamp or year).
        candidates = [
            k for k in possible if all(numeric(r[k]) is not None for _, r in self.rows)
        ]
        selected = [
            k
            for k in possible
            if re.search(r"(?<!\w)" + re.escape(normalize(k)) + r"(?!\w)", self.target)
        ]
        if not selected and re.search(
            r"\b(?:mean|median|average|sum|media|mediana|soma|p95|p50)\s+(?:of|de)\s+[\w.]+",
            self.target,
        ):
            raise PoolError("column", "Unknown numeric column")
        if not selected:
            selected = [
                k
                for k in candidates
                if re.search(
                    r"(?<!\w)" + re.escape(normalize(k)) + r"(?!\w)", self.text
                )
            ]
        options = selected or candidates
        require(len(options) == 1, "column")
        key = options[0]
        require(key in candidates, "incomplete_column")
        return key, [numeric(row[key]) for _, row in self.rows]

    def result(self):
        if self.group:
            key, values = self.series()
            groups = {}
            for (_, r), v in zip(self.rows, values):
                groups.setdefault(r[self.group], []).append(v)
            require(len(groups) <= 100, "group_limit")
            return {
                "column": key,
                "group_by": self.group,
                "groups": {k: describe(v) for k, v in groups.items()},
            }
        shown = self.rows[: self.limit or 100]
        return {
            "rows": [row for _, row in shown],
            "records": [i for i, _ in shown],
            "returned": len(shown),
            "count": len(self.rows),
            "truncated": self.limit is None and len(self.rows) > 100,
        }


def describe(values):
    require(values)
    ordered = sorted(values)
    return {
        "count": len(values),
        "mean": statistics.fmean(values),
        "sum": math.fsum(values),
        "median": statistics.median(ordered),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
        "p99": ordered[math.ceil(0.99 * len(ordered)) - 1],
        "min": min(values),
        "max": max(values),
        "population_stddev": statistics.pstdev(values),
    }


def latest_anomaly(values, records):
    """Screen a single new observation. Never fit a threshold on the target."""
    require(len(values) >= 33)
    # Reserve the most recent three observations for directional confirmation.
    history = values[:-3]
    q1, center, q3 = statistics.quantiles(history, n=4, method="inclusive")
    deviations = sorted(abs(x - center) for x in history)
    scales = {
        "mad": 1.4826 * statistics.median(deviations),
        "iqr": (q3 - q1) / 1.349,
        "tail": deviations[math.ceil(0.95 * len(history)) - 1] / 2,
    }
    # Heavy tails and repeated zeros make any single scale unreliable.
    scale = max(scales.values())
    delta = [x - center for x in values[-3:]]
    spike = abs(delta[-1]) > 5 * scale
    shift = min(delta) > 3 * scale or max(delta) < -3 * scale
    hits = [{"record": records[-1], "value": values[-1]}] if spike or shift else []
    return {
        "method": "robust_online_v1",
        "count": len(values),
        "target_record": records[-1],
        "reference_count": len(history),
        "center": center,
        "scales": scales,
        "bounds": [center - 5 * scale, center + 5 * scale],
        "shift_bounds": [center - 3 * scale, center + 3 * scale],
        "signals": {"spike": spike, "persistent_shift": shift},
        "anomalies": hits,
        "limitations": [
            (
                "Latest record only. Experimental screening, not an incident probability. "
                "Signals share history. Zero dispersion flags any change. Seasonality is not removed."
            )
        ],
    }


def anomalies(values, records):
    require(len(values) >= 5)
    low, _, high = statistics.quantiles(values, n=4, method="inclusive")
    margin = 1.5 * (high - low)
    return {
        "method": "Tukey 1.5 IQR",
        "count": len(values),
        "bounds": [low - margin, high + margin],
        "anomalies": [
            {"record": i, "value": v}
            for i, v in zip(records, values)
            if not low - margin <= v <= high + margin
        ],
        "limitations": ["Outliers are candidates for review. Records are one-based."],
    }


def nearby_speech(samples, query):
    """Offer up to five review points, never substitute a transcript or exact hit."""
    needle = normalize(query)
    if not needle.isalpha() or not 5 <= len(needle) <= 40:
        return []

    def similar(word):
        a, b = sorted((needle, normalize(word)), key=len)
        if len(a) == len(b):
            return sum(x != y for x, y in zip(a, b)) <= 1
        if len(b) != len(a) + 1:
            return False
        i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), len(a))
        return a[i:] == b[i + 1 :]

    suggestions = []
    for at, text in samples:
        for match in re.finditer(r"[^\W\d_]+", text):
            # The literal search already reports exact substrings, even in
            # longer words. Keep them out of the review suggestions.
            if query not in match[0] and similar(match[0]):
                suggestions.append(
                    {
                        "at": at,
                        "recognized": match[0],
                        "excerpt": text[max(0, match.start() - 45) : match.end() + 45],
                    }
                )
                if len(suggestions) == 5:
                    return suggestions
    return suggestions


def _literal_boundary(text, pos):
    if not 0 <= pos < len(text):
        return True
    c = text[pos]
    if c.isalnum() or c in "_-" or unicodedata.category(c).startswith("M"):
        return False
    # Do not accept a part of a decimal number or a dotted numeric version.
    return not (
        c in ".,"
        and 0 < pos < len(text) - 1
        and text[pos - 1].isdecimal()
        and text[pos + 1].isdecimal()
    )


def literal_spans(text, literals):
    spans = []
    for literal in literals:
        start = text.find(literal)
        while start >= 0:
            end = start + len(literal)
            if _literal_boundary(text, start - 1) and _literal_boundary(text, end):
                spans.append({"start": start, "end": end})
                break
            start = text.find(literal, start + 1)
        else:
            return None
    return spans


def unique_line(text, references, check):
    """Require one line across the full source. Count lines, never occurrences."""
    hit = None
    for number, line in enumerate(text.splitlines(), 1):
        if number % 256 == 1:
            check()
        spans = literal_spans(line, references)
        if not spans:
            continue
        if hit is not None:
            return {"abstention": "ambiguous_line"}
        hit = {
            "page": None,
            "line": number,
            "column": spans[0]["start"] + 1,
            "spans": spans,
        }
    if hit is None:
        return {"abstention": "no_matching_line"}
    return {
        "method": "unique_line",
        "matches": [hit],
        "count": 1,
        "truncated": False,
        "case_sensitive": True,
    }


def literal(pages, query):
    require(query and query.strip(), "query")
    hits = []
    count = 0
    for page, text in pages:
        for i, line in enumerate(text.splitlines(), 1):
            start = 0
            while (at := line.find(query, start)) != -1:
                count += 1
                start = at + len(query)
                if count <= 500:
                    hits.append(
                        {
                            "page": page,
                            "line": i,
                            "column": at + 1,
                            "excerpt": line[max(0, at - 60) : at + 120],
                        }
                    )
    return {
        "matches": hits,
        "count": count,
        "truncated": count > 500,
        "case_sensitive": True,
    }


_INVOICE_NUMBER = re.compile(
    r"(?:invoice (?:number|no\.?|id|#)|"
    r"(?:numero|n\.? ?o\.?) (?:da |de )?fac?tura|"
    r"fac?tura (?:numero|n\.? ?o\.?|#))"
)


def fields(pages, question):
    want_nif = bool(re.search(r"\bnif\b", question))
    want_number = bool(
        re.search(r"\b(?:numero (?:da |de )?fatura|invoice number)\b", question)
    )
    found = []
    seen_nif = seen_number = False
    for page, text in pages:
        for i, line in enumerate(text.splitlines(), 1):
            m = re.match(r"^([^:\n]{1,60})\s*:\s*(\S.{0,180})$", line.strip())
            if m:
                if want_nif or want_number:
                    label = " ".join(normalize(m[1]).split())
                    nif = want_nif and bool(re.search(r"\bnif\b", label))
                    number = want_number and bool(_INVOICE_NUMBER.fullmatch(label))
                    if not (nif or number):
                        continue
                    if len(found) < 100:
                        seen_nif |= nif
                        seen_number |= number
                found.append({"page": page, "line": i, "field": m[1], "value": m[2]})
    require(
        found and seen_nif == want_nif and seen_number == want_number, "empty_result"
    )
    return {"fields": found[:100], "truncated": len(found) > 100}


def compare(texts):
    require(len(texts) == 2, "source_count")
    return compare_lines([text.splitlines() for text in texts])


def compare_lines(lines):
    from difflib import SequenceMatcher

    require(len(lines) == 2, "source_count")
    require(all(lines) and max(map(len, lines)) <= 5000, "input_limit")
    changes = []
    for kind, a, b, c, d in SequenceMatcher(None, *lines).get_opcodes():
        if kind == "equal":
            continue
        changes.append(
            {
                "kind": kind,
                "before": {"line": a + 1, "lines": lines[0][a:b]},
                "after": {"line": c + 1, "lines": lines[1][c:d]},
            }
        )
    return {
        "changes": changes[:200],
        "count": len(changes),
        "truncated": len(changes) > 200,
        "limitations": [
            "Line comparison of extracted text. Images without text and layout may differ."
        ],
    }
