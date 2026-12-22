"""Bounded retrieval with verifiable source offsets."""

import math
import re

from .decisions import normalize
from .native import require


def retrieval_query(query):
    """Expand a few technical terms for mixed-language support handbooks."""
    text = normalize(query)
    additions = []
    for pattern, terms in (
        (r"reconhecimento de (?:voz|fala)|transcricao", "speech recognition ASR"),
        (r"taxa de erro de palavras", "word error rate WER"),
        (r"reconhecimento (?:otico|optico) de caracteres", "OCR"),
        (r"memoria de video", "VRAM"),
        (r"disco de estado solido", "SSD"),
    ):
        if re.search(pattern, text):
            additions.append(terms)
    if additions and "erro" in text and "ASR" in additions[0]:
        additions.append("WER")
    return " ".join([query, *additions])


def passages_for_search(pages):
    """Keep long lines searchable without silently truncating the source."""
    passages = []
    for page, text in pages:
        for i, line in enumerate(text.splitlines(), 1):
            if not line.strip():
                continue
            start = 0
            while start < len(line):
                end = min(len(line), start + 900)
                if end < len(line):
                    split = line.rfind(" ", start + 600, end)
                    if split > start:
                        end = split
                chunk = line[start:end]
                if chunk.strip():
                    passages.append(
                        {"page": page, "line": i, "column": start + 1, "text": chunk}
                    )
                    require(len(passages) <= 256, "passage_limit")
                if end == len(line):
                    break
                start = end - 100
    require(passages, "empty_result")
    return passages


def alignment_batches(count):
    return (count + 15) // 16


def _check_alignment_size(left, right, mode, policy):
    if mode == "centered":
        require(min(left, right) >= 3, "ambiguous_alignment")
        require(
            min(left, right) >= _centering_limits(left, right)["minimum_pairs"],
            "insufficient_alignment_support",
        )
    if mode in ("consensus", "cascade", "assignment", "adaptive"):
        require(min(left, right) >= 2, "ambiguous_alignment")
    if mode == "adaptive":
        from .alignment_policy import required_support

        require(policy["eligible"], "ambiguous_alignment")
        if "guard" in policy:
            require(
                min(left, right) >= required_support(policy["guard"], left, right),
                "insufficient_alignment_support",
            )


LINE_LIMIT = 4096


def _alignment_items(pages, unit, *, limit=256):
    if unit == "passage":
        return passages_for_search(pages)
    require(unit == "line" and len(pages) == 1, "invalid_input")
    page, text = pages[0]
    lines = text.splitlines()
    require(0 < len(lines) <= limit, "passage_limit")
    require(
        all(line.strip() and len(line) <= LINE_LIMIT for line in lines), "invalid_input"
    )
    return [
        {"page": page, "line": i, "column": 1, "text": line}
        for i, line in enumerate(lines, 1)
    ]


def _record_counts(sources, records, unit):
    """Keep offsets stable. Neither dropping empty lines nor splitting fields is safe."""
    counts = []
    for source in sources:
        lines = source.source.splitlines()
        require(
            lines
            and len(lines) % records.size == 0
            and all(
                line.strip() and len(line) <= (LINE_LIMIT if unit == "line" else 900)
                for line in lines
            ),
            "invalid_input",
        )
        counts.append(len(lines) // records.size)
    return counts


def _record_links(matches, records, *, headed=False):
    # Reciprocal matching uses each field at most once. A strict majority
    # therefore rules out a second qualifying record on either side.
    groups = {}
    for hit in matches:
        key = tuple(
            (hit[k]["line"] - 1) // (records.size + int(headed))
            for k in ("source", "target")
        )
        groups.setdefault(key, []).append(hit)
    accepted = []
    links = []
    for (i, j), hits in sorted(groups.items()):
        if len(hits) >= records.minimum:
            links.append(
                {
                    "source_index": i,
                    "target_index": j,
                    "support": len(hits),
                    "line_pairs": sorted(
                        [h["source"]["line"], h["target"]["line"]] for h in hits
                    ),
                }
            )
            accepted.extend(hits)
    return accepted, links


def _record_parts(pages, records):
    stride = records.size + 1
    headings, fields = [], []
    for side in pages:
        rows = _alignment_items(side, "line", limit=(256 // records.size) * stride)
        require(len(rows) % stride == 0, "invalid_input")
        headings.append(rows[::stride])
        fields.append([row for i, row in enumerate(rows) if i % stride])
    return headings, fields


def _sizing(items):
    counts = list(map(len, items))
    return {
        "passages": counts,
        "batches": [alignment_batches(n) for n in counts],
        "loads_per_encoder": [(n + 127) // 128 for n in counts],
    }


def preview_alignment(sources, mode, policy, records=None, unit="passage"):
    """Count bounded text chunks. Other formats require execution to size."""
    from .contracts import PoolError
    from .decisions import TEXT

    if not all(source.ext in TEXT for source in sources):
        return {"sizing": "after_extraction"}
    try:
        if mode == "record_review":
            headings, fields = _record_parts(
                [[(None, s.source)] for s in sources], records
            )
            return {
                "sizing": "text",
                **_sizing(fields),
                "headings": _sizing(headings),
                "records": list(map(len, headings)),
            }
        sizing = _sizing(
            [_alignment_items([(None, source.source)], unit) for source in sources]
        )
    except (UnicodeError, OSError):
        return {"sizing": "unavailable", "blocker": "invalid_input"}
    except PoolError as exc:
        return {"sizing": "unavailable", "blocker": exc.code}
    counts = sizing["passages"]
    result = {"sizing": "text", **sizing}
    if mode == "centered":
        result["centering"] = _centering_limits(*counts)
    try:
        # Record alignment retains at most one row of scores per encoder.
        require(records is not None or counts[0] * counts[1] <= 16384, "input_limit")
        if records:
            result["records"] = _record_counts(sources, records, unit)
        _check_alignment_size(*counts, mode, policy)
    except PoolError as exc:
        result["blocker"] = exc.code
    return result


def _alignment_vectors(
    run, sources, items, name, batches, *, role=None, prerequisites=()
):
    """Keep both files and every worker load in the same vector space."""
    vectors = []
    representation = None
    dimension = None
    for source, (_, ids), chunks in zip(run.sources, sources, items, strict=True):
        encoded = []
        for i in range(0, len(chunks), 128):
            source.deps = [*ids, *prerequisites]
            rows = chunks[i : i + 128]
            passages = [p["text"] for p in rows]
            key = (
                ("align", name, role, tuple(p["line"] for p in rows))
                if role
                else ("align", name, i)
            )
            batch = source.worker(
                "embed",
                texts=passages[:16],
                embedding_role="passage",
                cache=key,
                options={
                    "encoder": name,
                    "additional_passages": passages[16:],
                    "pool_fragments": run.data.alignment_overflow == "pool",
                },
            )
            representation = representation or batch["representation_id"]
            require(batch["representation_id"] == representation, "incompatible_model")
            require(len(batch["vectors"]) == len(passages), "invalid_output")
            for vector in batch["vectors"]:
                dimension = dimension or len(vector)
                require(dimension and len(vector) == dimension, "incompatible_model")
                norm = math.hypot(*vector)
                require(math.isfinite(norm) and norm > 0, "invalid_output")
                encoded.append([v / norm for v in vector])
            batches.append(source.deps[-1])
        vectors.append(encoded)
    return representation, vectors


def _cosines(row, right):
    return [
        max(-1.0, min(1.0, sum(x * y for x, y in zip(row, v, strict=True))))
        for v in right
    ]


def _centering_limits(left, right):
    size = max(left, right)
    return {
        "minimum_pairs": (3 * size + 4) // 5,
        "neighbors": (size + 4) // 5,
        "minimum_separation": 0.05,
        "support_weight": 1.5,
        "minimum_score": 1.05,
    }


def _residual_vectors(rows, check):
    """Subtract the mean of one list only. A zero residual has no direction."""
    center = [math.fsum(col) / len(rows) for col in zip(*rows, strict=True)]
    result = []
    for row in rows:
        check()
        residual = [x - y for x, y in zip(row, center, strict=True)]
        norm = math.hypot(*residual)
        require(norm >= 1e-10, "ambiguous_alignment")
        result.append([x / norm for x in residual])
    return result


def _centered_links(scores, pairs, limits, check):
    """Measure competition before filtering. Never count a link as its own support."""
    gaps = {}
    for i, j in pairs:
        check()
        rival = max(
            max(v for k, v in enumerate(scores[i]) if k != j),
            max(row[j] for k, row in enumerate(scores) if k != i),
        )
        gaps[i, j] = 1 - (1 - scores[i][j]) / (1 - rival)
    evidence = {}
    neighbors = limits["neighbors"]
    ranked = sorted(gaps, key=gaps.get, reverse=True)[: neighbors + 1]
    for p, gap in gaps.items():
        check()
        support = math.fsum([gaps[k] for k in ranked if k != p][:neighbors]) / neighbors
        score = gap + limits["support_weight"] * support
        if gap >= limits["minimum_separation"] and score >= limits["minimum_score"]:
            evidence[p] = {"separation": gap, "support": support, "score": score}
    return evidence


def _alignment_scores(run, sources, items, name, batches):
    """Build one similarity matrix. Vectors never cross encoder boundaries."""
    representation, (left, right) = _alignment_vectors(
        run, sources, items, name, batches
    )
    if run.data.alignment_mode == "centered":
        left = _residual_vectors(left, run.trace.check)
        right = _residual_vectors(right, run.trace.check)
    scores = []
    for row in left:
        run.trace.check()
        scores.append(_cosines(row, right))

    return representation, scores


def _best_passage(row, strict=False):
    best = max(row)
    if strict and (len(row) < 2 or best < 0.5 or best - sorted(row)[-2] < 0.02):
        return None
    positions = [i for i, value in enumerate(row) if best - value <= 1e-12]
    return positions[0] if len(positions) == 1 else None


class _ColumnBest:
    """The two largest scores suffice for ties and the consensus margin."""

    __slots__ = ("best", "index", "runner_up")

    def __init__(self):
        self.best = self.runner_up = -math.inf
        self.index = None

    def add(self, i, value):
        if value > self.best:
            self.runner_up, self.best, self.index = self.best, value, i
        elif value > self.runner_up:
            self.runner_up = value

    def winner(self, strict=False):
        values = [self.best]
        if self.runner_up != -math.inf:
            values.append(self.runner_up)
        return self.index if _best_passage(values, strict) == 0 else None


def _record_matches(run, items, vectors):
    """Compare every field against the whole other file across worker boundaries."""
    left, right = map(len, items)
    columns = [_ColumnBest() for _ in range(right)]
    consensus = len(vectors) > 1
    peers = (
        {k: [_ColumnBest() for _ in range(right)] for k in vectors} if consensus else {}
    )
    pending = []
    tied = 0
    for i in range(left):
        run.trace.check()
        rows = {k: _cosines(a[i], z) for k, (a, z) in vectors.items()}
        mean = [sum(values) / len(rows) for values in zip(*rows.values(), strict=True)]
        for j, score in enumerate(mean):
            columns[j].add(i, score)
            for k, best in peers.items():
                best[j].add(i, rows[k][j])
        j = _best_passage(mean)
        if j is None:
            tied += 1
            continue
        if any(_best_passage(rows[k], True) != j for k in peers):
            continue
        hit = {"source": items[0][i], "target": items[1][j], "cosine": mean[j]}
        if consensus:
            hit["cosines"] = {k: row[j] for k, row in rows.items()}
        pending.append((i, j, hit))
    backward = [col.winner() for col in columns]
    matches = [
        hit
        for i, j, hit in pending
        if backward[j] == i
        and all(best[j].winner(True) == i for best in peers.values())
    ]
    return matches, [tied, backward.count(None)]


def review_encoder(primary):
    from .retrieval import ENCODERS

    require(primary in ENCODERS, "model_unavailable")
    return next(name for name in ENCODERS if name != primary)


def _reciprocal(matrix, strict=False):
    forward = [_best_passage(row, strict) for row in matrix]
    backward = [_best_passage(col, strict) for col in zip(*matrix, strict=True)]
    return {(i, j) for i, j in enumerate(forward) if j is not None and backward[j] == i}


def _centered(mean, neighbors=4):
    # Do not let a frequent passage attract every source. Estimate its local
    # similarity background separately on each side, before removing anchors.
    def background(values):
        top = sorted(values, reverse=True)[:neighbors]
        return math.fsum(top) / len(top)

    left = [background(row) for row in mean]
    right = [background(col) for col in zip(*mean, strict=True)]
    return [
        [score - (left[i] + right[j]) / 2 for j, score in enumerate(row)]
        for i, row in enumerate(mean)
    ]


def _assignment_weights(mean, neighbors=4):
    centered = _centered(mean, neighbors) if neighbors else mean
    return [
        [
            max(0, round(1_000_000 * min(x - 0.5, gap)))
            for x, gap in zip(row, background, strict=True)
        ]
        for row, background in zip(mean, centered, strict=True)
    ]


def _cascade_pairs(primary, review, mean, *, assignment=None):
    """Keep anchors, reject strict disagreements, then seek additional links."""
    anchors = _reciprocal(primary, True)
    if review is None:
        return anchors, set(), 0
    alternate = _reciprocal(review, True)
    rows = {i for i, _ in alternate}
    cols = {j for _, j in alternate}
    conflicts = {(i, j) for i, j in anchors - alternate if i in rows or j in cols}

    # A conflict reserves both endpoints. Never reassign them by elimination.
    locked_left = {i for i, _ in anchors}
    locked_right = {j for _, j in anchors}

    def allowed(i, j):
        return (
            i not in locked_left
            and j not in locked_right
            and (i not in rows and j not in cols or (i, j) in alternate)
        )

    if assignment is not None:
        # Measure stability on the full matrix so a locked endpoint cannot
        # make an unrelated pair appear reliable by elimination.
        both = _reciprocal(primary) & _reciprocal(review)
        recovered = {
            (i, j)
            for (i, j), gap in assignment.items()
            if allowed(i, j) and gap > 0 and (gap >= 40000 or (i, j) in both)
        }
        return anchors - conflicts, recovered, len(conflicts)

    centered = _centered(mean)
    recovered = {
        (i, j)
        for i, j in _reciprocal(centered)
        if allowed(i, j) and mean[i][j] >= 0.5 and centered[i][j] > 0
    }
    return anchors - conflicts, recovered, len(conflicts)


def _review_provider(run, primary, pending, calls):
    """Only absence at admission permits fallback. Propagate inference failures."""
    from . import service
    from .contracts import PoolError

    if not pending:
        return None, "all_anchored"
    policy = run.req.policy
    if run.trace.steps + calls > policy.max_steps:
        return None, "step_budget"
    run.trace.check()
    lang, _ = run.worker_settings("embed")
    try:
        peer = review_encoder(primary)
        service.resolve("embed", lang, policy=policy, provider_id=peer)
    except PoolError as exc:
        if exc.code not in service.PROVIDER_UNAVAILABLE:
            raise
        return None, exc.code
    return peer, "reviewed"


def _screen_quantities(run, matches, extra):
    if run.data.alignment_guard != "quantities":
        return matches
    from .quantities import screen

    kept, extra["quantity_check"] = screen(matches, run.trace.check)
    require(kept, "insufficient_alignment_support")
    return kept


def _record_review(run, sources):
    """Keep title proposals fixed. Only supported primary links are returned as matches."""
    from . import service

    records = run.data.alignment_records
    headings, fields = _record_parts([pages for pages, _ in sources], records)
    counts = list(map(len, headings))
    field_steps = sum(_sizing(fields)["batches"])
    required = sum(_sizing(headings)["batches"]) + field_steps
    require(run.trace.steps + required <= run.req.policy.max_steps, "step_budget")
    lang, _ = run.worker_settings("embed")
    model, _ = service.resolve("embed", lang, policy=run.req.policy)
    primary = model["id"]
    batches = []
    signature, vectors = _alignment_vectors(
        run, sources, headings, primary, batches, role="heading"
    )
    require(signature, "incompatible_model")
    spaces = {primary: signature}
    matches, tied = _record_matches(run, headings, {primary: vectors})
    require(matches, "ambiguous_alignment")
    extra = {}
    matches = _screen_quantities(run, matches, extra)
    stride = records.size + 1
    proposals = {
        tuple((h[k]["line"] - 1) // stride for k in ("source", "target")): h
        for h in matches
    }

    def supported(name, eligible):
        parents = () if name == primary else tuple(batches)
        space, encoded = _alignment_vectors(
            run, sources, fields, name, batches, role="field", prerequisites=parents
        )
        if name == primary:
            require(
                space == signature and len(vectors[0][0]) == len(encoded[0][0]),
                "incompatible_model",
            )
        else:
            require(space and space not in spaces.values(), "incompatible_model")
            spaces[name] = space
        hits, _ = _record_matches(run, fields, {name: encoded})
        _, links = _record_links(hits, records, headed=True)
        selected = {}
        for link in links:
            i, j = link["source_index"], link["target_index"]
            if (i, j) in eligible:
                selected[i, j] = {
                    **link,
                    "heading_lines": [1 + i * stride, 1 + j * stride],
                }
        return selected

    initial = supported(primary, proposals)
    require(initial, "insufficient_alignment_support")
    pending = proposals.keys() - initial.keys()
    peer, reason = _review_provider(run, primary, pending, field_steps)
    suggestions = supported(peer, pending) if peer else {}
    run.deps = batches
    unmatched = [n - len(initial) for n in counts]
    return {
        **extra,
        "method": "record_review",
        "alignment_unit": "line",
        "alignment_overflow": run.data.alignment_overflow,
        "representations": spaces,
        "passages": counts,
        "tied_best": tied,
        "unmatched": unmatched,
        "alignments": sorted(
            (proposals[p] for p in initial), key=lambda h: -h["cosine"]
        ),
        "records": {
            **records.model_dump(),
            "counts": counts,
            "links": list(initial.values()),
            "unmatched": unmatched,
        },
        "review": {
            "primary": primary,
            "peer": peer,
            "reason": reason,
            "proposed": len(proposals),
            "initial": len(initial),
            "suggestions": [
                {**link, "verified": False} for link in suggestions.values()
            ],
        },
        "limitations": [
            "Experimental. Similarity does not prove equivalence. Review suggestions require separate verification."
        ],
    }


def _cascade(run, sources, items, calls, batches):
    from . import service

    lang, _ = run.worker_settings("embed")
    policy = run.req.policy
    model, _ = service.resolve("embed", lang, policy=policy)
    primary = model["id"]
    signature, first = _alignment_scores(run, sources, items, primary, batches)
    require(signature, "incompatible_model")
    spaces, matrices = {primary: signature}, {primary: first}
    anchors = _reciprocal(first, True)
    second = None
    peer, reason = _review_provider(
        run, primary, len(anchors) < min(map(len, items)), calls
    )
    if peer:
        signature, second = _alignment_scores(run, sources, items, peer, batches)
        require(signature and signature not in spaces.values(), "incompatible_model")
        spaces[peer], matrices[peer] = signature, second
    scores = (
        first
        if second is None
        else [
            [(a + b) / 2 for a, b in zip(row, other, strict=True)]
            for row, other in zip(first, second, strict=True)
        ]
    )
    mode = run.data.alignment_mode
    gaps = None
    if mode == "assignment" and second is not None:
        from .assignment import assignment_gaps

        gaps = assignment_gaps(_assignment_weights(scores), run.trace.check)
    retained, extra, conflicts = _cascade_pairs(first, second, scores, assignment=gaps)
    hits = [
        {
            "source": items[0][i],
            "target": items[1][j],
            "cosine": scores[i][j],
            "cosines": {name: m[i][j] for name, m in matrices.items()},
            **(
                {"exchange_loss_micros": gaps[i, j]}
                if gaps is not None and (i, j) in extra
                else {}
            ),
            "stage": "anchor" if (i, j) in retained else "review",
        }
        for i, j in sorted(retained | extra)
    ]
    require(hits, "ambiguous_alignment")
    run.deps = batches
    return {
        "alignments": sorted(hits, key=lambda h: -h["cosine"]),
        "method": mode,
        "representations": spaces,
        "passages": list(map(len, items)),
        "unmatched": [len(col) - len(hits) for col in items],
        "tied_best": [
            sum(_best_passage(row) is None for row in axis)
            for axis in (scores, zip(*scores, strict=True))
        ],
        "alignment_overflow": run.data.alignment_overflow,
        "review": {
            "primary": primary,
            "reason": reason,
            "initial": len(anchors),
            "conflicts": conflicts,
            "added": len(extra),
        },
        "limitations": [
            "Experimental assignment. Exchange loss applies to the unconstrained similarity objective. It is not a probability or proof of equivalence."
            if mode == "assignment"
            else "Experimental reciprocal matching. An anchor may use only one encoder. Similarity does not prove equivalence."
        ],
    }


def align(run):
    """Compare independently encoded passages using reciprocal neighbours."""
    from . import service
    from .retrieval import ENCODERS

    sources = [source.extracted for source in run.sources]
    if run.data.alignment_mode == "record_review":
        return _record_review(run, sources)
    unit = run.data.alignment_unit
    items = [_alignment_items(pages, unit) for pages, _ in sources]
    left, right = map(len, items)
    records = run.data.alignment_records
    require(records is not None or left * right <= 16384, "input_limit")
    record_counts = _record_counts(run.sources, records, unit) if records else None
    mode = run.data.alignment_mode
    adaptive = mode == "adaptive"
    paired = mode in ("dual_cosine", "consensus", "adaptive")
    names = list(ENCODERS) if paired else [None]
    calls = len(names) * sum(alignment_batches(len(chunks)) for chunks in items)
    require(run.trace.steps + calls <= run.req.policy.max_steps, "step_budget")
    policy = None
    if adaptive:
        from .alignment_policy import select_pairs, selection

        policy = selection(run.data.alignment_error_cost, run.data.alignment_guard)
    _check_alignment_size(left, right, mode, policy)
    if mode in ("cascade", "assignment"):
        return _cascade(run, sources, items, calls, [])
    if adaptive:
        require([k for k, _ in policy["encoders"]] == names, "incompatible_model")
    if paired:
        lang, _ = run.worker_settings("embed")
        expected = {}
        for name in names:
            run.trace.check()
            model, record = service.resolve(
                "embed", lang, policy=run.req.policy, provider_id=name
            )
            if adaptive:
                require(
                    record["revision"] == dict(policy["encoders"])[name],
                    "incompatible_model",
                )
                pooling = (
                    "paraphrase-mean-l2-128-v1"
                    if name == "paraphrase-minilm"
                    else "e5-mean-l2-v1"
                )
                expected[name] = (
                    f"{model['source']}@{record['revision']}:onnx-fp32:{pooling}"
                )
                if run.data.alignment_overflow == "pool":
                    expected[name] += ":bisect-masked-mean-v1"
    batches = []
    encode = _alignment_vectors if records else _alignment_scores
    spaces, encoded = {}, {}
    for name in names:
        signature, values = encode(run, sources, items, name, batches)
        require(signature and signature not in spaces.values(), "incompatible_model")
        if adaptive:
            require(signature == expected[name], "incompatible_model")
        spaces[name] = signature
        encoded[name] = values
    run.deps = batches
    extra = {}
    if records:
        matches, tied = _record_matches(run, items, encoded)
    else:
        matrices = encoded
        scores = [
            [sum(m[i][j] for m in matrices.values()) / len(names) for j in range(right)]
            for i in range(left)
        ]
        forward = [_best_passage(row) for row in scores]
        backward = [_best_passage(column) for column in zip(*scores, strict=True)]
        if adaptive:
            selected, gaps, audit = select_pairs(
                *matrices.values(), scores, policy, run.trace.check
            )
            pairs = sorted(selected)
        else:
            pairs = [
                (i, j)
                for i, j in enumerate(forward)
                if j is not None and backward[j] == i
            ]
        if mode == "centered":
            limits = _centering_limits(left, right)
            proof = _centered_links(scores, pairs, limits, run.trace.check)
            extra.update(
                method=mode,
                centering={
                    **limits,
                    "reciprocal_pairs": len(pairs),
                    "separated_pairs": len(proof),
                },
            )
            pairs = sorted(proof)
            require(
                len(pairs) >= limits["minimum_pairs"], "insufficient_alignment_support"
            )
        matches = []
        for i, j in pairs:
            if mode == "consensus" and any(
                _best_passage(m[i], True) != j
                or _best_passage([row[j] for row in m], True) != i
                for m in matrices.values()
            ):
                continue
            hit = {"source": items[0][i], "target": items[1][j], "cosine": scores[i][j]}
            if mode == "centered":
                hit["centering"] = proof[i, j]
            if paired:
                hit["cosines"] = {name: m[i][j] for name, m in matrices.items()}
            if adaptive:
                hit["stage"] = selected[i, j]
                if selected[i, j] == "assignment":
                    hit["exchange_loss_micros"] = gaps[i, j]
            matches.append(hit)
        tied = [forward.count(None), backward.count(None)]
    require(matches, "ambiguous_alignment")
    matches = _screen_quantities(run, matches, extra)
    if mode == "centered":
        require(
            len(matches) >= limits["minimum_pairs"], "insufficient_alignment_support"
        )
    if unit == "line":
        extra["alignment_unit"] = unit
    if records:
        matches, links = _record_links(matches, records)
        require(links, "insufficient_alignment_support")
        extra["records"] = {
            **records.model_dump(),
            "counts": record_counts,
            "links": links,
            "unmatched": [n - len(links) for n in record_counts],
        }
    return {
        **extra,
        "alignments": sorted(matches, key=lambda h: -h["cosine"]),
        "passages": [left, right],
        "tied_best": tied,
        "unmatched": [left - len(matches), right - len(matches)],
        "alignment_overflow": run.data.alignment_overflow,
        **({"selection": policy, "review": audit} if adaptive else {}),
        **(
            {"representations": spaces, "method": mode}
            if paired
            else {"representation_id": spaces[None]}
        ),
        "limitations": [
            "Experimental suggestions for high-overlap lists only. Cosines use centered vectors. Support comes from the same lists. Review matches individually."
            if mode == "centered"
            else "Experimental EN to PT calibration on software messages. Agreement is not independent verification. Price limits do not guarantee precision."
            if adaptive
            else "Unique reciprocal nearest neighbours only. Similarity does not establish a match or entailment."
        ],
    }


def anchors(text):
    """Conservative lexical screen. A match permits review, it cannot prove the claim."""
    return {
        term
        for term in re.findall(r"[^\W\d_]+", normalize(text))
        if len(term) >= 4
        and term
        not in {
            "para",
            "pela",
            "pelo",
            "como",
            "esta",
            "este",
            "esses",
            "essa",
            "foram",
            "mais",
            "only",
            "were",
            "have",
            "that",
            "this",
            "with",
            "from",
            "there",
            "they",
            "their",
            "about",
        }
    }


def reserve_claim(run, checking):
    """Admit the mandatory adaptive path before buying its first ranking."""
    from . import service
    from .decisions import TEXT

    data = run.data
    strict = run.structured and not run.structured.allow_partial
    if (
        data.evidence_mode != "adaptive"
        or data.evidence
        or not data.claim
        or not run.d.query
        or not (data.passages or run.ext)
        or not (checking or (strict and "verify" in run.d.goals))
        or "verify_claim" in run.cache
    ):
        return False

    run.trace.check()
    run.check_access()
    required = [cap for cap in ("rerank", "verify_claim") if cap not in run.cache]
    for cap in required:
        require(cap not in run.denied, "excluded")
    # A fresh non-text source needs at least one extraction. For partially
    # cached sources, wait for the real count instead of charging twice.
    unopened = (
        0
        if data.passages
        else sum(source.ext not in TEXT and not source.cache for source in run.sources)
    )
    require(
        run.trace.steps + unopened + len(required) <= run.req.policy.max_steps,
        "step_budget",
    )
    for cap in required:
        language, _ = run.worker_settings(cap)
        service.resolve(cap, language, policy=run.req.policy)
    return True


def verify_claim(run):
    from .contracts import PoolError

    data, d = run.data, run.d
    if data.claim_pairs:
        return run.worker("verify_claim")
    claim, evidence = data.claim, data.evidence
    index = None
    if not evidence and (data.passages or run.ext) and claim and d.query:
        require("rerank" not in d.excluded, "excluded")
        ranked = run.rank(checking=True)["ranking"]
        if data.evidence_mode == "contrast":
            return contrast(run, claim, ranked)
        index = run.passage_index = ranked[0]["index"]
        evidence = ranked[0]["text"]
    require(claim and evidence, "missing_inputs")
    proposal = run.worker("verify_claim", claim=claim, evidence=evidence)
    if index is not None and len(ranked) > 1:
        scores = sorted(proposal.get("scores", {}).values(), reverse=True)
        uncertain = len(scores) > 1 and (
            scores[0] - scores[1] < 0.2 or proposal["relation"] == "neutral"
        )
        if uncertain:
            run.passage_index = ranked[1]["index"]
            second = run.worker(
                "verify_claim",
                claim=claim,
                evidence=ranked[1]["text"],
                cache=("verify_claim", run.passage_index),
            )
            if second["relation"] != proposal["relation"]:
                raise PoolError("conflict", "Ranked passages disagree")
            proposal = {
                **proposal,
                "reviewed_indices": [index, run.passage_index],
            }
    return {"evidence": evidence, "passage_index": index, **proposal}


def contrast(run, claim, ranking):
    """Review distinct passages as peers. Shared NLI scores are not independent votes."""
    source_count = len(run.sources)
    if source_count > 3:
        return {
            "abstention": "insufficient_evidence",
            "reviews": [],
            "unconfirmed_sources": list(range(source_count)),
        }
    distinct = {}
    for hit in ranking:
        key = " ".join(hit["text"].split())
        if key:
            distinct.setdefault(key, hit)
        if len(distinct) == 3 and source_count == 1:
            break
    if len(distinct) < 2:
        return {"abstention": "insufficient_evidence", "reviews": []}
    topic = anchors(claim)
    minimum = 2 if len(topic) >= 3 else 1
    anchored = [
        hit for text, hit in distinct.items() if len(topic & anchors(text)) >= minimum
    ]
    # A close retrieval competitor can invalidate a proposed decision even
    # without shared words. It cannot alone justify accepting that decision.
    selected = anchored
    if anchored and all("score" in hit for hit in distinct.values()):
        best = anchored[0]["score"]
        selected = [
            hit
            for hit in distinct.values()
            if hit in anchored or hit["score"] >= best - 2
        ]
    skipped = [hit["index"] for hit in distinct.values() if hit not in selected]
    if not selected:
        return {
            "abstention": "insufficient_evidence",
            "reviews": [],
            "no_anchor": skipped,
        }
    if source_count > 1:
        # Reserve one review per source before taking a second from any source.
        first = {}
        for hit in selected:
            first.setdefault(hit["page"]["source"], hit)
        rest = [hit for hit in selected if hit not in first.values()]
        selected = (list(first.values()) + rest)[:3]
    locations = [
        {
            **{k: hit[k] for k in ("index", "page", "line", "column") if k in hit},
            "review_only": hit not in anchored,
        }
        for hit in selected
    ]
    return run.worker(
        "verify_claim",
        claim=claim,
        passages=[h["text"] for h in selected],
        options={
            "contrast_locations": locations,
            "no_anchor": skipped,
            "contrast_sources": source_count if source_count > 1 else 0,
        },
    )


def opposing_states(left, right):
    """Conservative veto only. Never infer a state or accept a claim from keywords."""
    texts = [normalize(left), normalize(right)]
    if any(
        re.search(r"\b(?:nao|sem|nunca|nem|no|not|never|without)\b|n't\b", t)
        for t in texts
    ):
        return False
    if re.findall(r"\d+", texts[0]) != re.findall(r"\d+", texts[1]):
        return False
    if len(anchors(left) & anchors(right)) < 2:
        return False
    for positive, negative in (
        (r"open|abert[oa]s?", r"closed|fechad[oa]s?"),
        (r"enabled|ativad[oa]s?", r"disabled|desativad[oa]s?"),
        (r"active|ativ[oa]s?", r"inactive|inativ[oa]s?"),
        (r"allowed|permitted|permitid[oa]s?", r"forbidden|prohibited|proibid[oa]s?"),
        (r"approved|aprovad[oa]s?", r"rejected|rejeitad[oa]s?"),
    ):
        signs = [
            int(bool(re.search(rf"\b(?:{positive})\b", t)))
            - int(bool(re.search(rf"\b(?:{negative})\b", t)))
            for t in texts
        ]
        if signs[0] * signs[1] == -1:
            return True
    return False


def reconcile(checks, locations, passages, conflicts=(), *, sources=0, claim=None):
    """Preserve both sides of any conflict, including low-margin opposition."""
    reviews = []
    verdicts = set()
    for hit, proposal in zip(locations, checks, strict=True):
        scores = sorted(proposal["scores"].values(), reverse=True)
        require(len(scores) >= 2, "invalid_output")
        relation = proposal["relation"]
        margin = scores[0] - scores[1]
        reviews.append(
            {
                "passage_index": hit["index"],
                "relation": relation,
                "margin": margin,
                "review_only": hit.get("review_only", False),
                **{k: hit[k] for k in ("page", "line", "column") if k in hit},
            }
        )
        if relation != "neutral":
            verdicts.add(relation)
    state_conflicts = [
        [locations[i]["index"], locations[j]["index"]]
        for j, right in enumerate(passages)
        for i, left in enumerate(passages[:j])
        if opposing_states(left, right)
    ]
    vetoed = [
        review["passage_index"]
        for review, text in zip(reviews, passages, strict=True)
        if claim and review["relation"] == "entailment" and opposing_states(claim, text)
    ]
    if len(verdicts) > 1 or conflicts or state_conflicts or vetoed:
        return {
            "abstention": "conflict",
            "reviews": reviews,
            "conflicting_pairs": list(conflicts),
            "opposing_states": state_conflicts,
            "claim_conflicts": vetoed,
        }
    strong = [
        item
        for item in reviews
        if not item["review_only"]
        and item["relation"] != "neutral"
        and item["margin"] >= 0.2
    ]
    if sources:
        confirmed = {
            item["page"]["source"]
            for item in strong
            if isinstance(item.get("page"), dict) and "source" in item["page"]
        }
        missing = sorted(set(range(sources)) - confirmed)
        if missing:
            return {
                "abstention": "insufficient_evidence",
                "unconfirmed_sources": missing,
                "reviews": reviews,
            }
    if not strong:
        return {"abstention": "insufficient_evidence", "reviews": reviews}
    chosen = strong[0]
    return {
        "relation": chosen["relation"],
        "passage_index": chosen["passage_index"],
        "evidence": next(
            text
            for text, hit in zip(passages, locations, strict=True)
            if hit["index"] == chosen["passage_index"]
        ),
        "reviews": reviews,
        "limitations": [
            "Reviews up to three distinct passages. Requires lexical overlap and may miss paraphrases or translations. Scores are uncalibrated. One NLI model cannot certify a critical claim."
        ],
    }


def fuse_rankings(rankings, limit=10, *, tied_ranks=None):
    """Reciprocal rank fusion over common document IDs, never over raw vectors."""
    require(isinstance(limit, int) and 1 <= limit <= 256, "invalid_input")
    require(1 < len(rankings) <= 16, "invalid_input")
    scores = {}
    evidence = {}
    for provider, ranking in sorted(rankings.items()):
        require(provider and 0 < len(ranking) <= 256, "invalid_input")
        require(all(isinstance(key, str) and key for key in ranking), "invalid_input")
        require(len(ranking) == len(set(ranking)), "invalid_input")
        for position, key in enumerate(ranking, 1):
            if tied_ranks is not None:
                position = tied_ranks[provider][key]
                require(1 <= position <= len(ranking), "invalid_input")
            evidence.setdefault(key, {})[provider] = position
            scores[key] = scores.get(key, 0.0) + 1 / (60 + position)
    order = sorted(
        scores, key=lambda key: (-scores[key], min(evidence[key].values()), key)
    )
    return [
        {"id": key, "score": scores[key], "ranks": evidence[key]}
        for key in order[:limit]
    ]
