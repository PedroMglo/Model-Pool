"""Synthetic rehearsal only. No Impermanent records, scores or UTC cut."""

import asyncio
import json
import sys
from datetime import date, timedelta
from pathlib import Path

from activity_cut import CONTEXT, HORIZON, predict, score
from check import digest, require

CUT = date(2004, 2, 29)


def generate(future):
    first = CUT + timedelta(days=1 if future else 1 - CONTEXT)
    for i in range(HORIZON if future else CONTEXT):
        for repo, metric in [
            (1, "stars"),
            (1, "pushes"),
            (2, "stars"),
            (3, "prs_opened"),
            (4, "issues_opened"),
            (5, "stars"),
        ]:
            if (
                (repo == 5 and not future)
                or (repo == 3 and not future and i == 9)
                or (repo == 4 and future and i == 1)
            ):
                continue
            yield {
                "ds": (first + timedelta(days=i)).isoformat(),
                "repo_id": repo,
                "metric": metric,
                "unique_id": f"{repo}:{metric}",
                "y": 0 if metric == "pushes" else (i + repo) % 7,
            }


async def run(folder):
    receipt = await predict(folder, CUT, generate(False))
    read = False

    def future():
        nonlocal read
        read = True
        return generate(True)

    try:
        score(folder, "0" * 64, future)
    except ValueError as exc:
        require(str(exc) == "Receipt" and not read, "Premature read")
    else:
        raise ValueError("Invalid receipt accepted")
    report = score(folder, receipt, future)
    require(read and report["scored"] == 3, "Coverage")
    report.update(
        rehearsal=digest(Path(__file__)),
        invalid_receipt_reads=0,
        scope="Generated counts only. No Q06 data, no live cutoff. Projection parity covers every complete history. Leap day boundary.",
    )
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(Path(sys.argv[1]))), indent=2, allow_nan=False))
