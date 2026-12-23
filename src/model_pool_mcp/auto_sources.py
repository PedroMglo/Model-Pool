"""One client-owned MCP call for a bounded, explicitly sourced auto turn."""

import hashlib
import json
import re
from dataclasses import dataclass

from .contracts import PoolError
from .source_question import SourceQuestion, literal_field_pattern

# The source is an opaque capability selected by the user, never a path or a URL.
REF = r"local:[0-9a-f]{64}(?:#p[1-9]\d{0,5}(?:-[1-9]\d{0,5})?)?"
TURN = re.compile(
    rf"(?:Sources|Fontes)(?: (?P<refs>{REF}(?: {REF}){{0,3}}))?: (?P<query>[^\r\n]{{1,1200}})",
    re.IGNORECASE,
)
FIELD = re.compile(
    r'(?:What is the exact value of|Qual é o valor literal de) "([^":\x00-\x1f]{1,96})"\?',
    re.IGNORECASE,
)
SYNTHESIS = re.compile(
    r"(?:Summarize evidence for|Resume os excertos sobre) (.+)", re.IGNORECASE
)
PREFIX = "call_mp_source_"
MAX_RECEIPT_CHARS = 48_000
MAX_EXCERPTS = 4


@dataclass(frozen=True)
class SourceTurn:
    reason: str
    reply: dict | None = None
    tool_call: dict | None = None
    excerpts: tuple[dict, ...] = ()


def _text(message):
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "".join(part["text"] for part in content)
    return ""


def _receipt(content):
    if not content or len(content) > MAX_RECEIPT_CHARS:
        return {}
    try:
        receipt = json.loads(content)
    except (ValueError, RecursionError):
        return {}
    return receipt if isinstance(receipt, dict) else {}


def _source(address):
    ref, _, scope = address.partition("#")
    source = {"file_ref": ref}
    if scope:
        first, _, last = scope[1:].partition("-")
        source["pages"] = [int(first), int(last or first)]
    return source


def _reference(proof, revisions):
    if not isinstance(proof, dict):
        return None
    source = proof.get("source")
    quote = proof.get("quote", proof.get("text"))
    start, end = proof.get("start"), proof.get("end")
    if not (
        isinstance(source, dict)
        and isinstance(source.get("source_id"), str)
        and source.get("revision") == revisions.get(source["source_id"])
        and source.get("revision")
        and isinstance(quote, str)
        and 0 < len(quote) <= 1200
        and type(start) is int
        and type(end) is int
        and 0 <= start == end - len(quote)
    ):
        return None
    position = {
        key: source[key]
        for key in ("page", "locator", "segment_id")
        if isinstance(source.get(key), (int, str))
    }
    return {
        "source": source["source_id"],
        "revision": source["revision"],
        **position,
        "start": start,
        "end": end,
        "quote": quote,
    }


def _proofs(receipt, expected, field):
    if not receipt:
        return {"status": "unavailable", "reason": "source_receipt_missing"}
    if receipt.get("status") == "error":
        errors = receipt.get("errors", ())
        if isinstance(errors, list) and errors and isinstance(errors[0], dict):
            code = errors[0].get("code")
            if isinstance(code, str) and re.fullmatch(r"[a-z0-9_]{1,48}", code):
                return {"status": "unavailable", "reason": code}
        return {"status": "unavailable", "reason": "source_tool_error"}
    sources = receipt.get("sources")
    if receipt.get("schema_version") != 1 or not isinstance(sources, list):
        return {}
    revisions = {
        source["source_id"]: source["revision"]
        for source in sources
        if isinstance(source, dict)
        and isinstance(source.get("source_id"), str)
        and isinstance(source.get("revision"), str)
        and re.fullmatch(r"[a-f0-9]{64}", source["revision"])
    }
    if set(revisions) != {f"source-{i}" for i in range(1, expected + 1)}:
        return {}
    if field is not None:
        literal = receipt.get("literal_field")
        if not isinstance(literal, dict) or literal.get("label") != field:
            return {}
        status = literal.get("status")
        if status != "verified":
            return {"status": "conflict" if status == "conflict" else "insufficient"}
        matches = literal.get("matches")
        if not (
            receipt.get("status") == "ok"
            and receipt.get("gaps") == []
            and literal.get("coverage_complete") is True
            and isinstance(matches, list)
            and 1 <= len(matches) <= MAX_EXCERPTS
        ):
            return {}
        values = set()
        citations = []
        pattern = literal_field_pattern(field)
        for entry in matches:
            evidence = _reference(entry, revisions)
            if evidence is None:
                return {}
            match = pattern.fullmatch(evidence["quote"])
            if not match or entry.get("value") != match[1]:
                return {}
            values.add(match[1])
            citations.append(evidence)
        if len(values) != 1:
            return {"status": "conflict"}
        return {
            "status": "verified",
            "field": field,
            "value": values.pop(),
            "citations": citations,
        }

    if receipt.get("status") in ("insufficient_evidence", "partial"):
        return {"status": "insufficient"}
    hits = receipt.get("hits")
    if not isinstance(hits, list) or receipt.get("status") != "ok":
        return {}
    excerpts = []
    for hit in hits[:MAX_EXCERPTS]:
        evidence = (
            _reference(hit.get("candidate"), revisions)
            if isinstance(hit, dict)
            else None
        )
        if evidence is not None:
            excerpts.append({"id": len(excerpts) + 1, **evidence})
    return (
        {"status": "evidence", "citations": excerpts}
        if excerpts
        else {"status": "insufficient"}
    )


def source_turn(chat, tool_name):
    if not tool_name or chat.get("tool_choice", "auto") != "auto":
        return None
    messages = chat["messages"]
    last = messages[-1]
    if last["role"] not in {"user", "tool"}:
        return None
    start = next(
        (i for i in range(len(messages) - 1, -1, -1) if messages[i]["role"] == "user"),
        None,
    )
    if start is None:
        text = ""
    else:
        text = _text(messages[start])
    match = TURN.fullmatch(text) if len(text) <= 1500 else None
    if not match:
        if last["role"] == "tool" and last["tool_call_id"].startswith(PREFIX):
            return SourceTurn(
                "source_history_missing",
                {"status": "clarify", "reason": "source_history_missing"},
            )
        return None

    if not match["refs"]:
        return SourceTurn(
            "source_required",
            {
                "status": "clarify",
                "reason": "Provide one to four valid local source grants.",
            },
        )
    field_match = FIELD.fullmatch(match["query"])
    field = field_match[1].strip() if field_match else None
    synthesis = SYNTHESIS.fullmatch(match["query"])
    query = synthesis[1] if synthesis else match["query"]
    try:
        request = SourceQuestion.model_validate(
            {
                "question": query,
                "sources": [_source(ref) for ref in match["refs"].split()],
                "literal_field": field,
                "limit": MAX_EXCERPTS,
                "strategy": "lexical",
            }
        )
    except ValueError:
        raise PoolError("invalid_request", "Invalid source question") from None
    arguments = {
        "request": request.model_dump(
            mode="json", exclude_unset=True, exclude_none=True
        )
    }
    serialized = json.dumps(
        arguments, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    )
    identity = hashlib.sha256(f"{start}:{tool_name}:{serialized}".encode()).hexdigest()[
        :32
    ]
    call = {
        "id": PREFIX + identity,
        "type": "function",
        "function": {"name": tool_name, "arguments": serialized},
    }

    if last["role"] == "user":
        if (
            sum(tool["function"]["name"] == tool_name for tool in chat.get("tools", []))
            != 1
        ):
            return SourceTurn(
                "source_tool_unavailable",
                {"status": "clarify", "reason": "source_tool_unavailable"},
            )
        return SourceTurn("source_tool_requested", tool_call=call)

    # A provider may reserialize the arguments. Require the exact parsed request
    # and one corresponding result in the current turn.
    tail = messages[start + 1 :]
    calls = (
        tail[0].get("tool_calls", [])
        if len(tail) == 2 and tail[0]["role"] == "assistant"
        else []
    )
    previous = calls[0] if len(calls) == 1 and isinstance(calls[0], dict) else {}
    function = previous.get("function")
    if not (
        last["tool_call_id"] == call["id"]
        and previous.get("id") == call["id"]
        and previous.get("type") == "function"
        and isinstance(function, dict)
        and function.get("name") == tool_name
        and isinstance(function.get("arguments"), str)
        and _receipt(function["arguments"]) == arguments
    ):
        if last["tool_call_id"].startswith(PREFIX):
            return SourceTurn(
                "source_history_mismatch",
                {"status": "clarify", "reason": "source_history_mismatch"},
            )
        return None

    result = _proofs(_receipt(_text(last)), len(request.sources), field)
    if synthesis and result.get("status") == "evidence":
        return SourceTurn(
            "source_extractive_synthesis", excerpts=tuple(result["citations"])
        )
    return SourceTurn(
        "source_evidence_complete",
        result or {"status": "unavailable", "reason": "invalid_source_evidence"},
    )


def select_excerpts(content, excerpts):
    """Render only source observations even when the LLM adds or invents text."""
    selected = _receipt(content) if isinstance(content, str) else {}
    ids = selected.get("select")
    by_id = {entry["id"]: entry for entry in excerpts}
    if not (
        selected.keys() == {"select"}
        and isinstance(ids, list)
        and 1 <= len(ids) <= len(excerpts)
        and all(type(id) is int and id in by_id for id in ids)
        and len(set(ids)) == len(ids)
    ):
        return {"status": "evidence", "selection": "unverified", "citations": excerpts}
    return {
        "status": "evidence",
        "selection": "extractive",
        "citations": [by_id[id] for id in ids],
    }
