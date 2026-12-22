"""Descriptive audit. How often was the right source found with inexact words?"""

from collections import Counter
from pathlib import Path

import falar_score
import minds_audio as speech
import minds_match as match
from check import HERE, digest, require
from horizon_trial import save
from minds_audio import SIZES, read
from minds_match_score import REPORT, score

from model_pool_mcp.speech_quality import rapid_repetition

OUTPUT = HERE / "results/minds-words.json"


def audit():
    prior = read(REPORT)
    require(prior == score(), "Changed matching evidence")
    rows = match.speech_rows()
    findings = {}
    for locale in SIZES:
        lang = locale[:2]
        refs = speech.column(locale, "transcription")
        total = Counter()
        per_method = {k: Counter() for k in prior["cells"][lang + "-full"]["arms"]}
        for name, query, _, truth in match.layout(locale, speech.sample(locale)):
            if not name.endswith("-full"):
                continue
            indices = [i for i in query if rows[locale, i].get("segments")]
            predictions = read(match.FOLDER / (name + ".json"))["decisions"]
            linked = {
                k: {
                    indices[i]
                    for i, j in pairs
                    if (query.index(indices[i]), j) in truth
                }
                for k, pairs in predictions.items()
            }
            for i in query:
                segments = [
                    {"start": a, "end": b, "text": t}
                    for a, b, t in rows[locale, i].get("segments", [])
                ]
                counts = falar_score.measure(refs[i], segments)
                exact = counts["edits"] == 0
                high = 2 * counts["edits"] >= counts["words"]
                flagged = rapid_repetition(segments)
                total.update(
                    clips=1,
                    token_exact=int(exact),
                    at_least_half=int(high),
                    rapid_loop=int(flagged),
                    loop_edits=counts["edits"] if flagged else 0,
                    edits=counts["edits"],
                )
                for key, ids in linked.items():
                    if i in ids:
                        per_method[key].update(
                            correct=1,
                            token_exact=int(exact),
                            at_least_half=int(high),
                            rapid_loop=int(flagged),
                        )
        require(
            total["clips"] == 112
            and total["edits"] == prior["audio"][lang]["edits"]
            and all(
                v["correct"] == prior["cells"][lang + "-full"]["arms"][k]["correct"]
                for k, v in per_method.items()
            ),
            "Audit totals",
        )
        findings[lang] = {
            "speech": dict(total),
            "correct_identifications": dict(per_method),
        }
    return {
        "source": digest(REPORT),
        "scorer": digest(Path(__file__)),
        "scope": "Post hoc. Full reference lists only. Exact means token equality ignoring case and punctuation. Half means edit distance at least half the supplied token count. Loop flag uses optional installed predicate on archived segments, no extra inference or modification of output.",
        "findings": findings,
    }


if __name__ == "__main__":
    data = audit()
    if OUTPUT.exists():
        require(read(OUTPUT) == data, "Word audit drift")
    else:
        save(OUTPUT, data)
    print("Verified", digest(OUTPUT))
