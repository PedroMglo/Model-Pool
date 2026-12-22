"""Audit disjoint-list mistakes after scoring. Intents never enter the matcher."""

from collections import Counter
from pathlib import Path

import minds_audio as speech
import minds_match as match
from check import HERE, digest, require
from horizon_trial import save
from minds_match_score import REPORT, replay, score

from examples.phrase_check import tokens

OUTPUT = HERE / "results/minds-overlap.json"


def audit():
    prior = speech.read(REPORT)
    require(prior == score(), "Changed inputs")
    rows = match.speech_rows()
    findings = {}
    for locale in speech.SIZES:
        lang = locale[:2]
        labels = speech.column(locale, "intent_class")
        refs = speech.column(locale, "transcription")
        totals = {
            k: Counter(
                wrong=0,
                exact_words=0,
                same_intent=0,
                same_reference_text=0,
                equals_proposal=0,
            )
            for k in prior["cells"][lang + "-none"]["arms"]
        }
        for name, query, target, truth in match.layout(locale, speech.sample(locale)):
            if not name.endswith("-none"):
                continue
            require(not truth, "Unexpected true link")
            kept = [i for i, k in enumerate(query) if rows[locale, k].get("segments")]
            left = [
                " ".join(
                    " ".join(
                        t for a, b, t in rows[locale, query[i]]["segments"]
                    ).split()
                )
                for i in kept
            ]
            right = [" ".join(refs[j].split()) for j in target]
            batch = speech.read(match.FOLDER / (name + ".json"))
            links = replay(batch, left, right, kept)
            by_row = dict(zip(kept, left, strict=True))
            for arm, pairs in links.items():
                for i, j in pairs:
                    source = query[i]
                    hyp = tokens(by_row[i])
                    ref = tokens(refs[source])
                    proposed = tokens(right[j])
                    totals[arm].update(
                        wrong=1,
                        exact_words=int(hyp == ref),
                        same_intent=int(labels[source] == labels[target[j]]),
                        same_reference_text=int(ref == proposed),
                        equals_proposal=int(hyp == proposed),
                    )
        require(
            all(
                v["wrong"] == prior["cells"][lang + "-none"]["arms"][k]["wrong"]
                for k, v in totals.items()
            ),
            "False link totals",
        )
        findings[lang] = totals
    return {
        "source": digest(REPORT),
        "scorer": digest(Path(__file__)),
        "scope": "Post hoc. Only wrong pairs in disjoint lists. Categories can overlap. Exact words compares ASR with the original supplied text. Same reference text compares the true and proposed corpus rows. Equality uses normalized phrase tokens. No examples, audio or text published.",
        "findings": findings,
    }


if __name__ == "__main__":
    data = audit()
    if OUTPUT.exists():
        require(speech.read(OUTPUT) == data, "Overlap audit drift")
    else:
        save(OUTPUT, data)
    print("Verified", digest(OUTPUT))
