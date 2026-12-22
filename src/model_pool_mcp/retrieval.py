"""Experimental, request-local cooperation between independent retrievers."""

import math
import re
from collections import Counter

from . import service
from .contracts import PoolError
from .native import literal_spans, require
from .search import fuse_rankings

ENCODERS = {"e5-small": "no_exact_match", "paraphrase-minilm": "no_consensus"}
PRIMARY, REVIEWER = ENCODERS
UNAVAILABLE = service.PROVIDER_UNAVAILABLE


def reading_context(ranking, passages, locations, size, anchors):
    """Expand from scored anchors, then return unique passages in source order."""
    hits = [h for h in ranking if h.get("ranks", True)]
    require(hits, "insufficient_evidence")
    require(
        len(hits) <= anchors
        or not math.isclose(
            hits[anchors - 1]["score"], hits[anchors]["score"], rel_tol=1e-12
        ),
        "ambiguous_context",
    )
    starts = [h["index"] for h in hits[:anchors]]
    require(
        len(set(starts)) == len(starts)
        and all(type(i) is int and 0 <= i < len(passages) for i in starts),
        "invalid_output",
    )
    # Complete each distance before going further. Earlier context wins ties.
    selected = {}
    limit = min(size, len(passages))
    for distance in range(len(passages)):
        for offset in (-distance, distance) if distance else (0,):
            for anchor in starts:
                i = anchor + offset
                if 0 <= i < len(passages) and len(selected) < limit:
                    selected.setdefault(i, anchor)
        if len(selected) == limit:
            break
    require(len(selected) == limit, "invalid_output")
    return {
        "limit": size,
        "anchors": starts,
        "passages": [
            {
                "index": i,
                "anchor": selected[i],
                "text": passages[i],
                **(locations[i] if locations else {}),
            }
            for i in sorted(selected)
        ],
        "limitations": [
            "Adjacent text provides context only. A neighbour need not be relevant to the query."
        ],
    }


def stop_policy():
    return {
        "name": "lexical_margin",
        "status": "experimental",
        "minimum_passages": 4,
        "minimum_terms": 3,
        "minimum_rare": 2,
        "maximum_document_fraction": 0.25,
        "minimum_score_ratio": 1.75,
    }


def lexical(query, passages, *, review=None):
    """BM25 with k1=1.2 and b=0.75. Zero overlap contributes no vote."""

    def tokens(text):
        return Counter(re.findall(r"[^\W_]+", text.casefold()))

    terms = tokens(query)
    docs = [tokens(p) for p in passages]
    lengths = [d.total() for d in docs]
    avg = sum(lengths) / max(1, len(docs)) or 1
    df = Counter(term for doc in docs for term in doc if term in terms)
    weights = {t: math.log((len(docs) + 1) / (n + 0.5)) for t, n in df.items()}
    scores = [
        math.fsum(
            weights[t] * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * size / avg))
            for t, count in doc.items()
            if t in weights
        )
        for doc, size in zip(docs, lengths, strict=True)
    ]
    if review is not None:
        policy = stop_policy()
        top = max(scores, default=0.0)
        winner = scores.index(top) if top > 0 and scores.count(top) == 1 else None
        second = sorted(scores, reverse=True)[1] if len(scores) >= 2 else 0.0
        matched = terms.keys() & docs[winner].keys() if winner is not None else set()
        rare = sum(
            df[t] <= len(docs) * policy["maximum_document_fraction"] for t in matched
        )
        review.update(
            winner=winner,
            top=top,
            runner_up=second,
            matched_terms=len(matched),
            rare_terms=rare,
            stop=(
                winner is not None
                and len(docs) >= policy["minimum_passages"]
                and len(matched) >= policy["minimum_terms"]
                and rare >= policy["minimum_rare"]
                and top >= second * policy["minimum_score_ratio"]
            ),
        )
    return scores


def ranks(scores, positive_only=False):
    """Assign the mean position to tied hits, independent of input order."""
    order = sorted(
        (i for i, v in enumerate(scores) if not positive_only or v > 0),
        key=lambda i: -scores[i],
    )
    result = {}
    start = 0
    while start < len(order):
        end = start + 1
        while end < len(order) and scores[order[start]] == scores[order[end]]:
            end += 1
        for i in order[start:end]:
            result[f"{i:03d}"] = (start + 1 + end) / 2
        start = end
    return result


def leaders(ballots):
    return {
        key for votes in ballots.values() for key, rank in votes.items() if rank == 1
    }


def encode(run, name, query, passages, base, candidate_role="passage", *, indices=None):
    # Sibling model calls share the original sources, never one another's vectors.
    parents = run.deps
    run.deps = list(base)
    try:
        output = run.worker(
            "embed",
            query=query,
            candidate_indices=indices,
            cache=("retrieval", name, candidate_role),
            options={
                "candidates": passages,
                "encoder": name,
                "candidate_role": candidate_role,
                "pool_fragments": run.data.retrieval_overflow == "pool",
            },
        )
        parents.append(run.deps[-1])
        return output
    finally:
        run.deps = parents


def dual_cosine(run):
    """Average two within-space cosines. No corpus-dependent normalization."""
    query = (run.d.query or "").strip()
    passages = run.data.passages
    require(query and passages, "missing_inputs")
    lang, _ = run.worker_settings("embed")
    for name in ENCODERS:
        run.trace.check()
        service.resolve("embed", lang, policy=run.req.policy, provider_id=name)
    base = list(run.deps)
    representations, scores, winners = {}, {}, []
    for name in ENCODERS:
        output = encode(run, name, query, passages, base, candidate_role="query")
        signature = output["representation_id"]
        require(
            signature and signature not in representations.values(),
            "incompatible_model",
        )
        representations[name] = signature
        scores[name] = output["similarities"]
        best = max(scores[name])
        winners.append(
            {
                i
                for i, s in enumerate(scores[name])
                if math.isclose(s, best, rel_tol=1e-12)
            }
        )
    hits = []
    for i, passage in enumerate(passages):
        by_model = {name: values[i] for name, values in scores.items()}
        hits.append(
            {
                "index": i,
                "text": passage,
                "cosines": by_model,
                "score": math.fsum(by_model.values()) / len(by_model),
            }
        )
    hits.sort(key=lambda hit: -hit["score"])
    return {
        "ranking": hits,
        "candidates": len(hits),
        "participants": list(scores),
        "representations": representations,
        "method": "mean_cosine",
        "skipped": {},
        "disagreement": not set.intersection(*winners),
        "tied_first": [
            h["index"]
            for h in hits
            if math.isclose(h["score"], hits[0]["score"], rel_tol=1e-12)
        ],
        "limitations": [
            "Experimental symmetric similarity. Scores are not probabilities or independent verification."
        ],
    }


def native_ballots(query, passages, stop):
    require(query, "query")
    require(all(p.strip() for p in passages), "invalid_input")
    exact = [p.strip() == query for p in passages]
    if any(exact):
        return {"exact": ranks(exact, positive_only=True)}, None
    review = {} if stop else None
    votes = ranks(lexical(query, passages, review=review), positive_only=True)
    return ({"bm25": votes} if votes else {}), review


def skip_encoder(ballots, review, denied, remaining):
    if "exact" in ballots:
        return "exact_match"
    if review and review["stop"]:
        return "lexical_margin"
    if (
        len(ballots) >= 2
        and len(leaders(ballots)) == 1
        and all(1 in v.values() for v in ballots.values())
    ):
        return "consensus"
    if "embed" in denied:
        return "excluded"
    if remaining <= 0:
        return "step_budget"
    return None


def _winner(votes):
    return next((key for key, rank in votes.items() if rank == 1), None)


def _eligible(ballots, limit):
    # A tie of size m ending at position p has mean rank p - (m-1)/2.
    votes = ballots.get("bm25", {})
    counts = Counter(votes.values())
    return {
        key for key, rank in votes.items() if rank + (counts[rank] - 1) / 2 <= limit
    }


def _support(ballots, limit):
    """Only confirm the primary choice. Neither the reviewer nor RRF can replace it."""
    if "exact" in ballots:
        return "exact" if _winner(ballots["exact"]) else "ambiguous_exact"
    eligible = _eligible(ballots, limit)
    if not eligible:
        return "no_lexical_support"
    if PRIMARY not in ballots:
        return "missing_primary"
    top = _winner(ballots[PRIMARY])
    if top is None:
        return "ambiguous_primary"
    if top not in eligible:
        return "outside_limit"
    if _winner(ballots["bm25"]) == top:
        return "bm25"
    if REVIEWER not in ballots:
        return "missing_reviewer"
    return REVIEWER if _winner(ballots[REVIEWER]) == top else "unconfirmed"


def _support_skip(name, ballots, limit, *, pending=False, planned=()):
    if not limit or "exact" in ballots:
        return None
    eligible = _eligible(ballots, limit)
    if not pending and not eligible:
        return "no_lexical_support"
    if name == PRIMARY:
        return None
    if PRIMARY in ballots:
        decision = _support(ballots, limit)
        if decision not in ("bm25", "missing_reviewer"):
            return decision
    elif PRIMARY not in planned:
        return "missing_primary"
    elif limit == 1 or (not pending and len(eligible) == 1):
        return "lexical_confirmation_only"
    return None


def _needs_reviewer(ballots, limit, spans):
    if not limit or not _eligible(ballots, limit):
        return False
    leader = _winner(ballots["bm25"])
    return leader is None or bool(spans and leader not in spans)


def _shortlist(ballots, cap):
    """Keep lexical ranks on the full source. Workers see selected rows in source order."""
    if not cap or "exact" in ballots:
        return None
    return sorted(int(key) for key in _eligible(ballots, cap))


def _shortlist_blocker(ballots, indices):
    if indices is not None and len(indices) < 2:
        return "insufficient_candidates" if "bm25" in ballots else "no_lexical_support"
    return None


def _screen(run, ballots, indices, passages):
    """Veto impossible confirmations without altering any ranks or breaking ties."""
    blocker = _shortlist_blocker(ballots, indices)
    literals = run.data.retrieval_literals
    if blocker or not literals or not passages:
        return blocker, {}
    if "exact" in ballots:
        winner = _winner(ballots["exact"])
        eligible = {winner} if winner is not None else set()
    else:
        eligible = _eligible(ballots, run.data.retrieval_support_limit)
    spans = {}
    for key in eligible:
        run.trace.check()
        if match := literal_spans(passages[int(key)], literals):
            spans[key] = match
    return ("missing_literal" if eligible and not spans else None), spans


def preview_selection(run, graph, remaining):
    """Estimate the path for stable manifests without reading a source or encoding."""
    passages = run.data.passages
    ballots, review = {}, None
    if passages:
        ballots, review = native_ballots(
            (run.d.query or "").strip(), passages, run.data.retrieval_stop
        )
    nodes = {n["id"]: n for n in graph}
    order, skipped = [], {}
    limit = run.data.retrieval_support_limit
    cap = run.data.retrieval_candidate_limit
    indices = _shortlist(ballots, cap) if passages else None
    blocker, spans = _screen(run, ballots, indices, passages)
    for name in ENCODERS:
        reason = blocker or _support_skip(
            name, ballots, limit, pending=not passages, planned=order
        )
        reason = reason or skip_encoder(ballots, review, run.denied, remaining)
        if not reason:
            reason = nodes[f"retrieval:{name}"].get("unavailable")
        if reason:
            skipped[name] = reason
        else:
            order.append(name)
            remaining -= 1
    if _needs_reviewer(ballots, limit, spans) and order == [PRIMARY]:
        order.clear()
        skipped[PRIMARY] = "missing_reviewer"
    insufficient = bool(passages and not ballots and not order)
    if limit:
        if "exact" in ballots:
            insufficient = bool(blocker) or _winner(ballots["exact"]) is None
        else:
            insufficient = bool(passages and PRIMARY not in order)
    return {
        "advisory_only": True,
        "native": next(iter(ballots), "none" if passages else "pending"),
        "encoder_order": order,
        "skipped": skipped,
        "may_stop_on_consensus": len(order) > 1
        and (not passages or 1 in ballots.get("bm25", {}).values()),
        "insufficient_evidence": insufficient,
        **(
            {"candidate_count": len(indices) if indices is not None else None}
            if cap
            else {}
        ),
    }


def cooperative(run):
    query = (run.d.query or "").strip()
    passages, locations = run.retrieval_source
    ballots, review = native_ballots(query, passages, run.data.retrieval_stop)
    base = list(run.deps)
    skipped, representations = {}, {}
    limit = run.data.retrieval_support_limit
    cap = run.data.retrieval_candidate_limit
    indices = _shortlist(ballots, cap)
    scope = (
        {
            "candidate_limit": cap,
            "candidate_count": len(indices) if indices is not None else None,
        }
        if cap
        else {}
    )
    blocker, spans = _screen(run, ballots, indices, passages)
    if run.data.retrieval_literals:
        scope["literal_count"] = len(run.data.retrieval_literals)
    if blocker:
        return {
            "abstention": "insufficient_evidence",
            "skipped": dict.fromkeys(ENCODERS, blocker),
            "support": {"lexical_limit": limit, "decision": blocker, **scope},
        }
    candidates = [passages[i] for i in indices] if indices is not None else passages
    if _needs_reviewer(ballots, limit, spans):
        # A tied or ineligible lead cannot corroborate any primary. Admit both
        # encoders before spending even one worker step.
        blocker = skip_encoder(
            ballots, review, run.denied, run.req.policy.max_steps - run.trace.steps - 1
        )
        if not blocker:
            try:
                lang, _ = run.worker_settings("embed")
                service.resolve(
                    "embed", lang, policy=run.req.policy, provider_id=REVIEWER
                )
            except PoolError as exc:
                if exc.code not in UNAVAILABLE:
                    raise
                blocker = exc.code
        if blocker:
            return {
                "abstention": "insufficient_evidence",
                "skipped": {PRIMARY: "missing_reviewer", REVIEWER: blocker},
                "support": {
                    "lexical_limit": limit,
                    "decision": "missing_reviewer",
                    **scope,
                },
            }
    for name in ENCODERS:
        run.trace.check()
        reason = _support_skip(name, ballots, limit) or skip_encoder(
            ballots, review, run.denied, run.req.policy.max_steps - run.trace.steps
        )
        if reason:
            skipped[name] = reason
        else:
            # Check without charging for uninstalled or inadmissible providers.
            # The worker rechecks the exact same provider under the execution lock.
            try:
                lang, _ = run.worker_settings("embed")
                service.resolve("embed", lang, policy=run.req.policy, provider_id=name)
            except PoolError as exc:
                if exc.code not in UNAVAILABLE:
                    raise
                skipped[name] = exc.code
                continue
            try:
                output = encode(run, name, query, candidates, base, indices=indices)
            except PoolError as exc:
                # Only pre-launch refusals can mean an optional provider was
                # unavailable. An encoder's input length limit is recoverable.
                if exc.code != "token_limit" and not (
                    isinstance(exc, service.ProviderRefusal) and exc.code in UNAVAILABLE
                ):
                    raise
                skipped[name] = exc.code
                continue
            signature = output["representation_id"]
            require(
                signature and signature not in representations.values(),
                "incompatible_model",
            )
            representations[name] = signature
            votes = ranks(output["similarities"])
            if indices is not None:
                require(len(votes) == len(indices), "invalid_output")
                votes = {f"{indices[int(k)]:03d}": v for k, v in votes.items()}
            ballots[name] = votes
            if name == PRIMARY and spans:
                winner = _winner(votes)
                if winner in _eligible(ballots, limit) and winner not in spans:
                    # The reviewer cannot change the primary choice.
                    skipped[REVIEWER] = "missing_literal"
                    return {
                        "abstention": "insufficient_evidence",
                        "skipped": skipped,
                        "support": {
                            "lexical_limit": limit,
                            "decision": "missing_literal",
                            **scope,
                        },
                    }
    support = None
    if limit:
        decision = _support(ballots, limit)
        support = {"lexical_limit": limit, "decision": decision, **scope}
        if decision not in ("exact", "bm25", REVIEWER):
            return {
                "abstention": "insufficient_evidence",
                "skipped": skipped,
                "support": support,
            }
    if not ballots:
        return {"abstention": "insufficient_evidence", "skipped": skipped}
    if support and PRIMARY in ballots:
        # Preserve a full ordered list for structured callers. Only the first
        # position has been corroborated. Scores are reciprocal primary ranks.
        rows = [
            {
                "id": key,
                "score": 1 / (60 + rank),
                "ranks": {name: v[key] for name, v in ballots.items() if key in v},
            }
            for key, rank in ballots[PRIMARY].items()
        ]
    elif len(ballots) > 1:
        rows = fuse_rankings(
            {k: list(v) for k, v in ballots.items()},
            limit=len(passages),
            tied_ranks=ballots,
        )
    else:
        name, votes = next(iter(ballots.items()))
        rows = [
            {"id": key, "score": 1 / (60 + rank), "ranks": {name: rank}}
            for key, rank in votes.items()
        ]
    # Preserve the rerank permutation contract even for zero lexical overlap.
    observed = {int(row["id"]) for row in rows}
    rows.extend(
        {
            "id": str(i),
            "score": 0.0,
            "ranks": {
                name: votes[f"{i:03d}"]
                for name, votes in ballots.items()
                if f"{i:03d}" in votes
            },
        }
        for i in range(len(passages))
        if i not in observed
    )
    hits = []
    for row in rows:
        index = int(row["id"])
        hits.append(
            {
                "index": index,
                "text": passages[index],
                "score": row["score"],
                "ranks": row["ranks"],
                **(locations[index] if locations else {}),
            }
        )
    tied = [
        h["index"]
        for h in hits
        if math.isclose(h["score"], hits[0]["score"], rel_tol=1e-12)
    ]
    if run.data.retrieval_literals:
        index = hits[0]["index"]
        proof = spans.get(f"{index:03d}")
        require(
            proof and tied == [index] and hits[0]["text"] == passages[index],
            "invalid_evidence",
        )
        support["literal_spans"] = proof
    return {
        "ranking": hits[:16],
        "candidates": len(passages),
        "method": "corroborated_primary"
        if support and PRIMARY in ballots
        else "reciprocal_rank_fusion"
        if len(ballots) > 1
        else next(iter(ballots)),
        **({"support": support} if support else {}),
        "participants": list(ballots),
        **({"lexical_review": review} if review else {}),
        "skipped": skipped,
        "representations": representations,
        "tied_first": tied,
        "disagreement": len(leaders(ballots)) > 1,
        "limitations": [
            *(["Only the first passage is a reading suggestion."] if support else []),
            *(
                ["Zero-score passages outside the shortlist were not encoded."]
                if indices is not None
                else []
            ),
            "Experimental retrieval only. Rank scores are not probabilities.",
            "Unranked passages have zero score. Agreement does not verify claims.",
        ],
    }
