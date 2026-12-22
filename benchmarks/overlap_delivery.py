"""Tie each benchmark matrix to the installation it actually tested."""

import argparse
import hashlib
import json
import sys
from unittest.mock import patch

import delivery
from check import HERE, LOCK, digest, require

RESULTS = HERE / "results"
INSTALLATIONS = {
    "overlap": "overlap",
    "mobility": "overlap",
    "alerts": "overlap",
    "bulletin": "bulletin",
    "yearbook": "bulletin",
    "rows": "rows",
    "certainty": "steps",
    "rescue": "rescue",
    "reading": "reading",
    "exactfile": "exactfile",
    "eligibility": "eligibility",
    "providerdeps": "providerdeps",
    "admittrace": "admittrace",
    "value": "admittrace",
    "lexstop": "lexstop",
    "fitcost": "fitcost",
    "peercheck": "peercheck",
    "price": "peercheck",
    "records": "records",
    "whole": "whole",
    "slots": "slots",
    "horizon": "horizon",
    "duo": "duo",
    "lean": "lean",
    "eu26": "eu26",
    "lines": "lines",
    "keyed": "keyed",
    "commerce": "keyed",
    "units": "units",
    "transfer20": "units",
    "pressurefix": "pressurefix",
    "tourism": "tourism",
    "visual": "tourism",
    "nomatch": "nomatch",
    "entities": "nomatch",
    "batchproof": "batchproof",
    "suggestions": "batchproof",
    "routing": "routing",
    "passage": "routing",
    "peers": "routing",
    "pt": "routing",
    "shortlist": "routing",
    "overrun": "overrun",
    "languages": "overrun",
    "region": "overrun",
    "supportlimit": "supportlimit",
    "globalsearch": "supportlimit",
    "candidatecap": "candidatecap",
    "ocrtrace": "ocrtrace",
    "marginal": "marginal",
    "fields": "marginal",
    "vectorcheck": "vectorcheck",
    "reserved": "vectorcheck",
    "banking": "vectorcheck",
    "openset": "openset",
    "rankreply": "rankreply",
    "hint": "hint",
    "parallelrank": "parallelrank",
    "reciprocal": "parallelrank",
    "centering": "centering",
    "exactdisplay": "exactdisplay",
    "stresschoice": "stresschoice",
    "auditedpair": "stresschoice",
    "pricedreview": "pricedreview",
    "alarmreview": "pricedreview",
    "matrixproof": "matrixproof",
    "visiondeps": "visiondeps",
    "selectiontrace": "visiondeps",
    "reviewshift": "reviewshift",
    "rankbound": "rankbound",
    "nlureview": "rankbound",
    "compound": "compound",
    "tourismlong": "compound",
    "introsearch": "introsearch",
    "reservedcheck": "reservedcheck",
    "evidencecheck": "evidencecheck",
    "launchpolicy": "launchpolicy",
    "runtimecheck": "runtimecheck",
    "centertransfer": "runtimecheck",
    "lineproof": "lineproof",
    "equationcheck": "equationcheck",
    "pagelimits": "pagelimits",
    "supporttransfer": "pagelimits",
    "intentroute": "intentroute",
    "claimscope": "claimscope",
    "claimcost": "claimcost",
    "reviewgate": "reviewgate",
    "deskhelp": "reviewgate",
    "literalproof": "literalproof",
    "linelookup": "linelookup",
    "costplan": "costplan",
    "uivote": "costplan",
    "sessiontime": "sessiontime",
    "amicenter": "sessiontime",
    "keyset": "keyset",
    "requestclock": "requestclock",
    "dispatchclock": "dispatchclock",
    "mathtitles": "dispatchclock",
    "transfergate": "transfergate",
    "audioinfo": "audioinfo",
    "toolprivacy": "toolprivacy",
    "stdio-start": "stdio-start",
    "codecname": "codecname",
    "workerowner": "workerowner",
    "vectorbatch": "vectorbatch",
    "planlang": "planlang",
    "orphan": "planlang",
    "pricerange": "pricerange",
    "metertext": "metertext",
    "headerfix": "headerfix",
    "avtext": "avtext",
    "jsonkeys": "jsonkeys",
    "naturalview": "naturalview",
    "revision": "naturalview",
    "interfacepack": "naturalview",
}


def installation(matrix="overlap"):
    require(matrix in INSTALLATIONS, "Unknown matrix")
    build = INSTALLATIONS[matrix]
    return patch.multiple(
        delivery,
        REPORT=RESULTS / f"delivery-{matrix}.json",
        INSTALL=RESULTS / f"offline-{build}.json",
        REBUILD=RESULTS / f"rebuilt-{build}.json",
        CI=[RESULTS / f"ci3{i}-{matrix}.json" for i in (11, 12, 13)],
    )


def check_matrix():
    files = {f.name: digest(f) for f in HERE.glob("test_*.py")}
    fingerprint = hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    full = delivery.read(delivery.INSTALL)["installation"]
    counts = set()
    for minor, path in zip((11, 12, 13), delivery.CI, strict=True):
        ci = delivery.read(path)
        tests = ci["suites"]["tests"]
        evaluation = ci["suites"]["benchmarks"]
        require(
            ci["protocol"] == LOCK
            and ci["python"].startswith(f"3.{minor}.")
            and ci["workflow"] == digest(HERE.parent / ".github/workflows/ci.yml")
            and ci["adapter"] == digest(HERE / "ci_matrix.py")
            and ci["wheel_probe"] == digest(HERE / "wheel_probe.py")
            and ci["stdio"] == digest(RESULTS / "stdio-051.json")
            and ci["isolation"]
            == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
            and ci["wheel"] == full["candidate"]["wheel"]
            and tests["passed"] + len(tests["skipped"]) == tests["ran"] == full["tests"]
            and len(tests["skipped"]) == 7
            and evaluation["tests"] == fingerprint
            and evaluation["passed"] == evaluation["ran"] > 0
            and not evaluation["skipped"],
            "Matrix drift",
        )
        counts.add(evaluation["ran"])
    require(len(counts) == 1, "Inconsistent benchmark counts")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument(
        "--matrix", choices=tuple(INSTALLATIONS), default="interfacepack"
    )
    args, remaining = parser.parse_known_args()
    with (
        installation(args.matrix),
        patch.object(sys, "argv", [sys.argv[0], *remaining]),
    ):
        check_matrix()
        delivery.main()
