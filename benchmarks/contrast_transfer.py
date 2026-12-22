"""Fresh, controlled bilingual probes with indirect wording. No external certification."""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

import contrast_review
from check import digest

TRANSFER = [
    (
        "pt",
        "A loja encerra ao domingo.",
        "Ao domingo a loja está fechada.",
        "A loja permanece aberta ao domingo.",
    ),
    (
        "en",
        "The train leaves before noon.",
        "The train departs at nine in the morning.",
        "The train leaves at three in the afternoon.",
    ),
    (
        "pt",
        "A encomenda chegou ontem.",
        "A entrega foi efetuada no dia anterior ao de hoje.",
        "A encomenda ainda não chegou.",
    ),
    (
        "en",
        "The bridge is open to cyclists.",
        "Cyclists may use the bridge.",
        "Cyclists cannot use the bridge.",
    ),
]


async def main():
    with patch.object(contrast_review, "PAIRS", TRANSFER):
        report = await contrast_review.review()
    report["transfer_sha256"] = digest(Path(__file__))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
