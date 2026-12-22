"""Check abstention, skipped inference and refusal of altered scope receipts."""

import asyncio
import json

from check import HERE, digest, require
from topic_scope_score import check_calls, verify_row

from examples.scope_review import catalogue, review


async def skipped():
    calls = []

    async def invoke(req):
        calls.append(req["capabilities"][0])
        role = req["inputs"]["embedding_role"]
        vectors = [[1, 0], [0, 1], [-1, 0]] * 2 if role == "passage" else [[-1, 0]]
        data = {
            "role": role,
            "representation_id": "one",
            "vectors": vectors,
            "dimension": 2,
        }
        return {
            "status": "ok",
            "result": data,
            "evidence": [
                {"id": "a", "value": data, "depends_on": [], "capability": "embed"}
            ],
            "result_evidence": {"embed": ["a"]},
        }

    answer = await review(
        invoke, ["text"], {"a": "aa", "b": "bb"}, {"c": "cc"}, "pt", {}
    )
    require(
        answer
        == [{"status": "abstain", "reason": "outside_catalogue", "suggestion": None}]
        and calls == ["embed", "embed"],
        "Excluded candidate reached verification",
    )


def main():
    asyncio.run(skipped())
    row = {"descriptions": [0.92, 0.1, 0.2, 0.3, 0.92, 0.4], "support": [0.9, 0.95]}
    decision = {"status": "abstain", "reason": "outside_catalogue", "suggestion": None}
    require(verify_row(row, decision, "abcd") == 0, "Tie exposed")
    rejected = []
    for name, run in (
        ("overlap", lambda: catalogue({"a": "aa", "b": "bb"}, {" A ": "cc"})),
        (
            "changed decision",
            lambda: verify_row(row, decision | {"suggestion": "a"}, "abcd"),
        ),
        (
            "missing support",
            lambda: verify_row(row | {"support": []}, decision, "abcd"),
        ),
        (
            "missing competitor",
            lambda: verify_row(row | {"descriptions": [0.5] * 4}, decision, "abcd"),
        ),
        (
            "unexpected check",
            lambda: check_calls(
                [["embed", 1, 1, 1], ["embed", 1, 1, 1], ["verify_claim", 1, 1, 1]], 0
            ),
        ),
        (
            "invalid time",
            lambda: check_calls([["embed", 1, 61, 1], ["embed", 1, 1, 1]], 0),
        ),
    ):
        try:
            run()
        except ValueError:
            rejected.append(name)
        else:
            raise ValueError(name)
    return {
        "controls": rejected,
        "tie": "abstain",
        "all_excluded_calls": 2,
        "checker": digest(HERE / "topic_scope_controls.py"),
        "report": digest(HERE / "results/topic-scope.json"),
    }


if __name__ == "__main__":
    print(json.dumps(main(), indent=2))
