"""Conservative comparison of explicit measurements in proposed text matches."""

import re

# Integer powers of ten relative to the named dimension's base unit.
_UNITS = {
    "%": ("percent", 0),
    "mm": ("length", -3),
    "cm": ("length", -2),
    "m": ("length", 0),
    "km": ("length", 3),
    "mg": ("mass", -3),
    "g": ("mass", 0),
    "kg": ("mass", 3),
    "mL": ("volume", -3),
    "ml": ("volume", -3),
    "L": ("volume", 0),
    "ms": ("time", -3),
    "s": ("time", 0),
}
# Capture whole numeric runs, including forms we explicitly decline to parse.
# Never interpret a trailing portion of a grouped or compound value as a unit.
_NUMBER = re.compile(r"[+\-−]?[0-9]+(?:[.,/'’–\- \t\u00a0\u202f]+[0-9]+)*")
# Allow a hyphen in a modifier such as "12-cm tube". Ranges remain a
# single numeric run and still fail the decimal check.
_UNIT = re.compile(
    r"(?:-(?=[a-zA-Z])|\s*)(?:(mm|cm|m)\s*(?:de\s+)?(Hg|H[2₂]O)"
    r"|(" + "|".join(_UNITS) + r"|(?i:per\s*cent|por\s+cento)))(?![\w/²³^])"
)
_DECIMAL = re.compile(r"([+\-−]?)([0-9]{1,18})(?:[.,]([0-9]{1,9}))?")


def _values(text):
    """Use exact decimal scaling. Skip a whole dimension if any value is ambiguous."""
    values = {}
    uncertain = set()
    for hit in _NUMBER.finditer(text):
        unit = _UNIT.match(text, hit.end())
        if not unit:
            continue
        dimension, power = _UNITS.get(unit[1] or unit[3], _UNITS["%"])
        # A slash-separated reading can make a column ambiguous, without
        # suppressing unrelated lengths. Never convert between fluids.
        if unit[2]:
            dimension = "mercury_column" if unit[2] == "Hg" else "water_column"
        if hit.start():
            before = text[hit.start() - 1]
            if before.isalnum() or before in "_.,/+-−–":
                uncertain.add(dimension)
                continue
        number = _DECIMAL.fullmatch(hit[0])
        if not number or (number[3] and len(number[3]) == 3 and number[2] != "0"):
            uncertain.add(dimension)
            continue
        sign, whole, fraction = number.groups("")
        # Integer billionths of the smallest unit, with no floating-point tolerance.
        amount = int(whole + fraction) * 10 ** (12 + power - len(fraction))
        values.setdefault(dimension, []).append(
            -amount if sign in ("-", "−") else amount
        )
    return {k: sorted(v) for k, v in values.items() if k not in uncertain}


def screen(matches, check):
    """Only veto existing proposals. Never pair a rejected endpoint again."""
    kept = []
    conflicts = []
    compared = 0
    for hit in matches:
        check()
        source, target = hit["source"], hit["target"]
        left, right = _values(source["text"]), _values(target["text"])
        common = left.keys() & right.keys()
        compared += int(bool(common))
        different = sorted(k for k in common if left[k] != right[k])
        if different:
            conflicts.append(
                {
                    "source_line": source["line"],
                    "target_line": target["line"],
                    "dimensions": different,
                }
            )
        else:
            kept.append(hit)
    return kept, {
        "proposals": len(matches),
        "compared": compared,
        "uncompared": len(matches) - compared,
        "conflicts": conflicts,
    }
