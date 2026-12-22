"""Read local Mallard documentation. Neither resolve includes nor export credits."""

import hashlib
import json
from pathlib import Path

from defusedxml.ElementTree import fromstring

TOPICS = {
    "a11y",
    "clock",
    "color",
    "contacts",
    "display",
    "files",
    "keyboard",
    "look",
    "mouse",
    "multitasking",
    "nautilus",
    "power",
    "printing",
    "search",
    "shell",
    "sound",
    "tips",
    "touchpad",
    "wacom",
}
NS = "{http://projectmallard.org/1.0/}"


def text(element):
    return " ".join("".join(element.itertext()).split())


def pages(folder):
    result = {}
    for path in sorted(folder.glob("*.page")):
        if path.stem.split("-")[0] not in TOPICS:
            continue
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected regular page")
        raw = path.read_bytes()
        page = fromstring(raw, forbid_dtd=True)
        if page.get("type") != "topic":
            continue
        title = text(page.find(NS + "title"))
        excerpt = " ".join(text(p) for p in page.findall(NS + "p"))
        if len(excerpt) > 480:
            excerpt = excerpt[:480].rsplit(" ", 1)[0]
        if len(excerpt) >= 80:
            result[path.name] = [title, excerpt, hashlib.sha256(raw).hexdigest()]
    return result


if __name__ == "__main__":
    print(
        json.dumps(
            {
                lang: pages(Path("/usr/share/help") / folder / "gnome-help")
                for lang, folder in (("pt", "pt"), ("en", "C"))
            }
        )
    )
