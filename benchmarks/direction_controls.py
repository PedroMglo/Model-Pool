"""Verify that neither an extra test nor an altered old suite can escape validation."""

import json
from pathlib import Path
from unittest.mock import patch

import direction_delivery as extension
from check import HERE, digest, require
from delivery import read
from reuse_check import suite_hash


def checks():
    extension.verify_extension()
    original = read(extension.ORIGINAL)
    rejected = {}

    def reject(key, expected, probe):
        try:
            probe()
        except ValueError as exc:
            require(str(exc) == expected, "Wrong rejection")
            rejected[key] = str(exc)
        else:
            raise ValueError(f"Missed control {key}")

    for key, source, message in (
        ("changed_receipt", extension.EXTENDED, "Changed extension receipt"),
        (
            "changed_consumer",
            HERE.parent / "examples/queued_contradictions.py",
            "Changed extension files",
        ),
        ("changed_tests", extension.ADDITION, "Changed extension files"),
    ):
        with patch.object(
            extension,
            "digest",
            lambda p, src=source: "0" * 64 if p == src else digest(p),
        ):
            reject(key, message, extension.verify_extension)
    for key in ("unrecorded_test", "historical_suite", "engine_suite"):

        def changed(folder, control=key):
            actual = suite_hash(folder)
            historical = actual == original["benchmarks"]
            if (
                (
                    control == "unrecorded_test"
                    and folder == "benchmarks"
                    and not historical
                )
                or (control == "historical_suite" and historical)
                or (control == "engine_suite" and folder == "tests")
            ):
                return "0" * 64
            return actual

        with patch.object(extension.reuse_check, "suite_hash", changed):
            reject(
                key,
                "Expanded suite" if key == "unrecorded_test" else "Historical suites",
                lambda: extension.main("pairlimit_check", []),
            )
    reject(
        "wrong_revision",
        "Only pairlimit",
        lambda: extension.main("clean_rehearsal", ["--revision", "pairnli"]),
    )
    extension.verify_extension()
    return {
        "extension": digest(extension.EXTENDED),
        "historical": digest(extension.ORIGINAL),
        "checker": digest(Path(extension.__file__)),
        "adapter": digest(Path(__file__)),
        "controls": rejected,
        "scope": "Local in-memory digest mutations with trusted reference receipts.",
    }


if __name__ == "__main__":
    print(json.dumps(checks(), indent=2, sort_keys=True))
