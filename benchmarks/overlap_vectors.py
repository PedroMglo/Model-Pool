"""One sealed MCP index per app, with no pair selection or threshold fitting."""

import fcntl
import gettext
import sys
from collections import Counter
from contextlib import contextmanager
from unittest.mock import patch

import entailment_transfer as prior
import localization
import reciprocal_vectors as build
from check import HERE, digest, require
from context_migration import check_install
from horizon_trial import save
from squad_context import read

from model_pool_mcp.qualification import seal

ROOT = prior.ROOT.parent / "overlap-gate"
PLAN = HERE / "overlap-vectors-plan.json"
SOURCES = {
    "pt": [
        "gtk30",
        "sane-backends",
        "gnome-text-editor",
        "man-db",
        "gdk-pixbuf",
        "gutenprint",
    ],
    "pt_BR": ["git", "vlc", "nvim", "psql-18", "libexif-12", "parted"],
}
APPS = [a for group in SOURCES.values() for a in group]
HISTORY = (*prior.PRIOR, (prior.PLAN, prior.ROOT / "inputs"))
EXTRACT = localization.extract


def extract(name):
    if name not in SOURCES["pt_BR"] or localization.DATA != ROOT / "inputs":
        return EXTRACT(name)
    with (localization.DATA / f"{name}.mo").open("rb") as f:
        translations = gettext.GNUTranslations(f)
    require(translations.info()["language"] == "pt_BR", "Locale")
    rows = {}
    counts = Counter()
    for key, text in translations._catalog.items():
        if not key:
            continue
        if not isinstance(key, str):
            counts["plural_forms"] += 1
            continue
        pair = tuple(" ".join(s.split()) for s in (key.split("\x04")[-1], text))
        if not all(s and len(s) <= 900 and s.isprintable() for s in pair):
            counts["format"] += 1
        elif pair[0].casefold() == pair[1].casefold():
            counts["identical"] += 1
        else:
            rows[seal([name, key])] = pair
    return rows, counts


def pin():
    spec = prior.earlier.index.original.ORIGINAL()
    wheel = read(HERE / "results/delivery-rateproof.json")["archive"]
    require(check_install(prior.experiment.WHEEL, wheel) == 56, "Installed package")
    seen = {a for path, _ in HISTORY for a in read(path)["sources"]}
    require(
        len(seen) == 81 and len(set(APPS)) == 12 and not set(APPS) & seen,
        "New catalogues",
    )
    spec.update(
        wheel=wheel,
        excluded_catalogs=len(seen),
        locales=SOURCES,
        blocks=1,
        scope="Passage embeddings only. Twelve new public UI catalogues, English to Portuguese and Brazilian Portuguese. Exclude prior inventory texts in either language, duplicates per language, plurals, identities and passages above 149 characters. Select 160 pairs per app by hash. Independently ordered 80 English and 160 Portuguese passages per app. Each model sees 16 texts per batch. First batch per app, language and model has additional CLI and bilingual ask parity checks. No retries. 1200 seconds for the whole build. Freeze consumer choices separately before opening the indices for alignment.",
    )
    for name in (
        "overlap_vectors.py",
        "entailment_transfer.py",
        "anchor_vectors.py",
        "context_migration.py",
        "results/delivery-rateproof.json",
    ):
        spec["helpers"][name] = digest(HERE / name)
    return spec


@contextmanager
def study():
    with (ROOT / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with (
            patch.object(localization, "extract", extract),
            patch.multiple(
                build,
                ROOT=ROOT,
                WORK=ROOT / "vectors",
                PRIOR=HISTORY,
                BLOCKS=1,
                APPS=APPS,
                PLAN=PLAN,
                JOBS=3,
                plan=pin,
            ),
        ):
            yield


if __name__ == "__main__":
    with study():
        (mode,) = sys.argv[1:]
        if mode == "pin":
            save(PLAN, pin())
        elif mode == "build":
            build.run()
        else:
            raise SystemExit(2)
