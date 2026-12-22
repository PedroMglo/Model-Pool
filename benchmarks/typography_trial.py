"""Run the page-addressing benchmark unchanged on three TeX Live releases."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

import page_scope as pages
from check import HERE, digest, require
from disconnected_trial import network

from model_pool_mcp.policy import fingerprint

PLAN = HERE / "typography-plan.json"
VERSION = "naturalview"
WORK = pages.WORK.parent / "typography"
BASE_PIN = pages.pin
SOURCES = {
    k: f"/usr/share/texlive/texmf-dist/doc/generic/{k}/{k}.pdf"
    for k in ("ltxcmds", "pdftexcmds", "iftex")
}


def pin():
    spec = BASE_PIN()
    require(
        spec["wheels"][VERSION]
        == "af2c60c4d45c02012bc9a27592b5fa49df712066688eff406d395fbaf92bfa67",
        "Wrong installation",
    )
    return {
        **spec,
        "helpers": {**spec["helpers"], "typography_trial.py": digest(Path(__file__))},
        "source": "TeX Live on Fedora, LPPL-1.3c. texlive-ltxcmds and texlive-pdftexcmds svn77682-4.fc44 and texlive-iftex svn77682-11.fc44. One source, three documents.",
        "engine": fingerprint(),
        "network": network(),
        "scope": "Repeat frozen page addressing directly on 3 previously unused TeX Live command and engine manuals. Count each, then read 3 non-cover pages chosen by the unchanged Poppler anchor method. No claim beyond count, page and distinctive token. Require selection >=95%, exact precision >=98%, complete trace and CLI parity on counts and first page query. Four routes to same inputs. No tuning or promotion.",
        "controls": "Reuse earlier artificial scan as separate diagnostic only, never for primary results. Three cross-client groups, 27 refusals for exclusions and access, bounded zero hit per file and limits for both overlong documents. No OCR and no models on any primary request.",
    }


def main(action):
    with patch.multiple(
        pages, PLAN=PLAN, WORK=WORK, VERSIONS=(VERSION,), SOURCES=SOURCES, pin=pin
    ):
        if action == "pin":
            data = pin()
            path = PLAN
        else:
            require(action == "run", "Action")
            data = asyncio.run(pages.run(VERSION))
            path = HERE / "results/typography.json"
        with path.open("x") as f:
            print(json.dumps(data, sort_keys=True, allow_nan=False, indent=2), file=f)
        print(digest(path))


if __name__ == "__main__":
    main(sys.argv[1])
