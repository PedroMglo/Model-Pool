"""Bounded evidence search. Text and visual matches retain independent spaces."""

import math
import re
import unicodedata
from collections import Counter

from .decisions import QUOTES
from .errors import PoolError
from .knowledge import ProviderRegistry, compose, encode_chunks
from .knowledge_contracts import (
    EncodeChunksRequest,
    Hit,
    KnowledgeRequest,
    QueryVector,
    Ranking,
    Representation,
    SearchFilter,
    VectorCollection,
)
from .knowledge_ranking import score_collection
from .native import require
from .retrieval import lexical

# These words identify a task or an input, not a subject to look for.
_STOP = frozenset(
    re.findall(
        r"\w+",
        """
as os de da do das dos na nas no nos em ao aos por para com que qual quais
quanto quantos quando onde como quem esta este estes esse esses essa se sao ou
uma uns umas um ser era tem foi mais diz aparece mostra fala sobre entre existe
video imagem audio documento texto ficheiro ficheiros folha tabela registo
the of an what which when where who how is was were in on at for this that to do
does and or from with about can by has are much many say says shows show mentions
document image file files table sheet row text find please
""",
    )
)


def normalized(text):
    return "".join(
        ch
        for ch in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(ch)
    )


def anchors(text):
    terms = re.findall(r"[^\W_]+(?:[-./][^\W_]+)*", normalized(text))
    return {
        t
        for t in terms
        if t not in _STOP and (len(t) > 2 or any(c.isdigit() for c in t))
    }


def alignment(question, hits, *, include_section=False):
    """Report lexical contact only. Quoted and numeric constraints cannot be fuzzy."""
    required = anchors(question)
    exact = {t for t in required if any(c.isdigit() for c in t)}
    quotes = [
        normalized(p)
        for parts in re.findall(QUOTES, question)
        for p in parts
        if p.strip()
    ]
    matched = set()
    literals = set()
    for hit in hits:
        text = hit["candidate"]["text"]
        matched.update(anchors(text) & required)
        if include_section:
            matched.update(
                anchors(hit["candidate"]["source"].get("section", "")) & required
            )
        value = normalized(text)
        literals.update(
            p for p in quotes if re.search(r"(?<!\w)" + re.escape(p) + r"(?!\w)", value)
        )
    missing = len(exact - matched) + len(set(quotes) - literals)
    return {
        "basis": "literal_contact_only",
        "content_terms": len(required),
        "matched_terms": len(matched),
        "missing_identifiers_or_quotes": missing,
        "has_anchor": bool(matched or literals) and missing == 0,
    }


def shortlist(request, hits):
    """Reserve places before cutting the candidates down to a Ranking."""
    if request.selection == "shared":
        return hits[:64]
    quota = 64 // len(request.sources)
    counts = Counter()
    selected = []
    for hit in hits:
        key = hit.candidate.source.source_id
        if counts[key] < quota:
            selected.append(hit)
            counts[key] += 1
    return selected


def _terms(text):
    # Keep an identifier such as AA-52 distinct from AA-521 and AA-53.
    # Encode all terms so a real input cannot collide with an escaped one.
    return " ".join("t" + t.encode("utf-8").hex() for t in sorted(anchors(text)))


def _literal_pattern(term):
    # An identifier or decimal is indivisible, even around a suffix or a prefix.
    return re.compile(
        r"(?<!\w)(?<!\w[-./])(?<!\d,)"
        + re.escape(normalized(term))
        + r"(?!\w|[-./]\w|,\d)"
    )


def _restrict(run):
    """Constrain text to one chunk and its own section, before any top-K cut."""
    constraints = {}
    for spec, entry in zip(run.request.sources, run.coverage, strict=True):
        if spec.required_terms:
            summary = {
                "term_count": len(spec.required_terms),
                "require_unique": spec.require_unique,
                "matching_chunks": 0,
            }
            entry["text_requirement"] = summary
            constraints[entry["source_id"]] = (
                [_literal_pattern(t) for t in spec.required_terms],
                summary,
            )
    if not constraints:
        return
    kept = []
    with run.native_slot():
        for item in run.texts:
            run.check()
            scope = constraints.get(item.source.source_id)
            if scope:
                patterns, summary = scope
                text = normalized(item.text)
                section = normalized(item.source.section or "")
                if not all(p.search(text) or p.search(section) for p in patterns):
                    continue
                summary["matching_chunks"] += 1
            kept.append(item)
    run.texts = kept


def _coverage(run, hits):
    """Require the witness in the returned text. Visual leads cannot satisfy it."""
    returned = Counter(hit["candidate"]["source"]["source_id"] for hit in hits)
    missing = 0
    for entry in run.coverage:
        if check := entry.get("text_requirement"):
            total = check["matching_chunks"]
            check["returned_chunks"] = returned[entry["source_id"]]
            check["status"] = (
                "not_observed"
                if not total
                else "ambiguous"
                if check["require_unique"] and total != 1
                else "outside_limit"
                if not check["returned_chunks"]
                else "matched"
            )
            missing += int(check["status"] != "matched")
    return missing


def _lexical(question, texts, contextual):
    if contextual:
        values = [_terms(c.text + "\n" + (c.source.section or "")) for c in texts]
        return lexical(_terms(question), values)
    return lexical(
        " ".join(sorted(anchors(question))), [normalized(c.text) for c in texts]
    )


def _vector(out, visual):
    result = out["result"]
    rep = Representation(
        representation_id=result["representation_id"],
        dimension=result["dimension"],
        revision=out["operations"][0]["provenance"]["revision"],
    )
    return QueryVector(
        representation=rep,
        modality="text",
        processing=result["processing"],
        values=result["vector"] if visual else result["vectors"][0],
    )


def _dense(run, *, visual):
    if visual:
        _, out = run.analyze(
            "embed_visual_query", query=run.request.question, optional=("token_limit",)
        )
        if not out.get("result"):
            return None
    else:
        _, out = run.analyze(
            "embed", texts=[run.request.question], embedding_role="query"
        )
    query = _vector(out, visual)
    if visual:
        routes = [
            ("video", "video_probe_thumbnail_clip_center_crop_224"),
            ("image", "clip_center_crop_224"),
        ]
        allowed = "clip_text_tokenized"
    else:
        allowed = query.processing
        processing = {
            "e5_query_prefix": "e5_passage_prefix",
            "paraphrase_symmetric": "paraphrase_symmetric",
        }.get(allowed)
        require(processing, "representation_mismatch")
        routes = [
            (m, processing) for m in ("text", "structured", "image", "audio", "video")
        ]
    require(query.processing == allowed, "representation_mismatch")
    profile = {
        "queries": [{"modality": "text", "processing": allowed}],
        "indexed": [{"modality": m, "processing": p} for m, p in routes],
    }
    values = run.frames if visual else run.texts
    hits = []
    for start in range(0, len(values), 64):
        run.check()
        batch = values[start : start + 64]
        if not visual:
            request = EncodeChunksRequest(
                chunks=batch,
                expected_representation=query.representation,
                policy=run.options(),
                language=run.request.language,
            )
            response = encode_chunks(request, cancelled=run.cancelled)
            if response["status"] != "ok":
                errors = response["errors"]
                code = errors[0]["code"] if errors else "unavailable"
                raise PoolError(code, "Failed to encode the complete candidate set")
            run.charge("embed_chunks_v1", response)
            require(
                response["execution"]["steps_used"] >= math.ceil(len(batch) / 16),
                "invalid_output",
            )
            batch = response["items"]
        try:
            group = VectorCollection(
                id="batch", query=query, items=batch, vector_profile=profile
            )
        except ValueError as exc:
            raise PoolError(
                "representation_mismatch", "Incompatible source projection"
            ) from exc
        hits.extend(score_collection(group, SearchFilter()).hits)
    hits.sort(key=lambda hit: (-hit.raw_score, hit.candidate.id))
    return Ranking(
        id="visual" if visual else "text",
        channel="dense",
        hits=shortlist(run.request, hits),
        representation=query.representation,
    )


def _review(run, ranks):
    review = KnowledgeRequest(
        query=run.request.question,
        limit=run.request.limit,
        rankings=ranks,
        language=run.request.language,
        policy=run.policy,
        selection="distinct_parents",
    )
    return compose(review, ProviderRegistry(), cancelled=run.cancelled)


def match(run):
    q = run.request
    run.check()
    _restrict(run)
    ranks = []
    if run.texts:
        with run.native_slot():
            run.check()
            scores = _lexical(q.question, run.texts, q.selection == "per_source")
            order = sorted(range(len(scores)), key=lambda i: -scores[i])
            hits = [
                Hit(candidate=run.texts[i], raw_score=scores[i])
                for i in order
                if scores[i] > 0
            ]
            ranks.append(
                Ranking(id="terms", channel="lexical", hits=shortlist(q, hits))
            )
        if q.strategy == "hybrid":
            ranks.append(_dense(run, visual=False))
    result = (
        _review(run, ranks)
        if ranks
        else {"hits": [], "method": "none", "exact_duplicates": {}}
    )
    hits = result["hits"]
    frames = _dense(run, visual=True) if run.frames else None
    visuals = _review(run, [frames])["hits"] if frames else []
    # Detector labels are separate observations. Never add them to textual
    # premises or turn vector similarity into an object identification.
    needed = anchors(q.question)
    for hit in hits:
        terms = anchors(hit["candidate"]["text"])
        if q.selection == "per_source":
            terms.update(anchors(hit["candidate"]["source"].get("section", "")))
        hit["matched_terms"] = len(terms & needed)
    matched = [item for item in run.detections if anchors(item["text"]) & needed]
    evidence = alignment(q.question, hits, include_section=q.selection == "per_source")
    missing = _coverage(run, hits)
    evidence["unmet_source_requirements"] = missing
    has_contact = evidence["has_anchor"] and not missing
    return {
        "status": "partial"
        if run.gaps
        else "ok"
        if has_contact
        else "insufficient_evidence",
        "abstained": bool(run.gaps) or not has_contact,
        "strategy": q.strategy,
        "selection": q.selection,
        "lexical_fields": ["text", "source.section"]
        if q.selection == "per_source"
        else ["text"],
        "method": result["method"],
        "evidence_only": True,
        "contact": evidence,
        "hits": hits,
        "visual_hits": visuals,
        "detections": matched[: q.limit],
        "matching_detections": len(matched),
        "exact_duplicates": result["exact_duplicates"],
    }
