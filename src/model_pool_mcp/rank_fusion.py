"""Bounded rank fusion on consumer-supplied evidence. No model or shared index."""

from .contracts import RankFusion
from .native import require
from .search import fuse_rankings


def combine(spec: RankFusion):
    width = len(str(spec.size - 1))
    quota = spec.limit // len(spec.lists) if spec.reserve else 0
    protected = set()
    votes = {}
    skipped = []
    for i, ranking in enumerate(spec.lists):
        provider = f"list_{i:02d}"
        if ranking.positions:
            votes[provider] = [str(k).zfill(width) for k in ranking.positions]
            protected.update(votes[provider][:quota])
        else:
            skipped.append({"provider": provider, "reason": "empty"})
    result = {
        "participants": list(votes),
        "skipped": skipped,
        "method": "reserved_rrf" if spec.reserve else "rrf",
        "scope": spec.lists[0].scope,
        "source": "consumer",
        "quota": quota,
        "limitations": [
            "Consumer-supplied ranks only. Scores are not probabilities. Lists do not establish independent verification."
        ],
    }
    if not votes:
        return {**result, "abstention": "insufficient_evidence"}
    if len(votes) == 1:
        name, keys = next(iter(votes.items()))
        order = [
            {"id": key, "ranks": {name: i}, "score": 1 / (60 + i)}
            for i, key in enumerate(keys, 1)
        ]
    else:
        order = fuse_rankings(votes, limit=sum(map(len, votes.values())))
    selected = protected.copy()
    for item in order[: spec.limit]:
        if len(selected) == spec.limit:
            break
        selected.add(item["id"])
    leaders = order[: spec.limit]
    extra = sorted(
        (r for r in order[spec.limit :] if r["id"] in protected),
        key=lambda r: (min(r["ranks"].values()), r["id"]),
    )
    result["ranking"] = [
        {
            "index": int(r["id"]),
            "score": r["score"],
            "ranks": r["ranks"],
            "protected": r["id"] in protected,
        }
        for r in leaders + extra
        if r["id"] in selected
    ]
    return result


def validate_fusion(spec, result):
    """Check returned evidence against the supplied positions and every rank."""
    rows = result.get("ranking")
    require(isinstance(rows, list) and rows, "empty_result")
    expected = {}
    scores = {}
    quota = spec.limit // len(spec.lists) if spec.reserve else 0
    for i, entry in enumerate(spec.lists):
        for rank, pos in enumerate(entry.positions, 1):
            expected.setdefault(pos, {})[f"list_{i:02d}"] = rank
            scores[pos] = scores.get(pos, 0.0) + 1 / (60 + rank)
    required = {pos for pos, ranks in expected.items() if min(ranks.values()) <= quota}
    seen = set()
    for row in rows:
        require(isinstance(row, dict), "invalid_output")
        k = row.get("index")
        require(
            type(k) is int
            and k in expected
            and k not in seen
            and row.get("ranks") == expected[k]
            and row.get("protected") is (k in required)
            and row.get("score") == scores[k],
            "invalid_output",
        )
        seen.add(k)
    order = sorted(expected, key=lambda k: (-scores[k], min(expected[k].values()), k))
    admitted = required | set(
        [k for k in order if k not in required][: spec.limit - len(required)]
    )
    prefix = [k for k in order[: spec.limit] if k in admitted]
    extra = sorted(
        admitted.difference(prefix), key=lambda k: (min(expected[k].values()), k)
    )
    require(
        [r["index"] for r in rows] == prefix + extra
        and result.get("quota") == quota
        and result.get("method") == ("reserved_rrf" if spec.reserve else "rrf")
        and result.get("participants")
        == [f"list_{i:02d}" for i, entry in enumerate(spec.lists) if entry.positions]
        and result.get("skipped")
        == [
            {"provider": f"list_{i:02d}", "reason": "empty"}
            for i, entry in enumerate(spec.lists)
            if not entry.positions
        ]
        and result.get("source") == "consumer"
        and result.get("scope") == spec.lists[0].scope,
        "invalid_output",
    )
