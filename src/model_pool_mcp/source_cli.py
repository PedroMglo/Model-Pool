"""Local convenience for an evidence question. Only this client mints grants."""

import json
from contextlib import ExitStack
from pathlib import Path

REGIONS = ("pages", "media_window_ms", "record_window", "sheet_window")


def _selector(raw):
    """Reject duplicate keys and null selectors before a file is opened."""
    from .native import require

    def unique(pairs):
        record = dict(pairs)
        if len(record) != len(pairs):
            raise ValueError("Repeated key in selector")
        return record

    try:
        value = json.loads(raw, object_pairs_hook=unique)
    except RecursionError as exc:
        raise ValueError("Selector nested too deeply") from exc
    require(isinstance(value, dict), "invalid_input")
    return value


def add_source_questions(sub):
    parser = sub.add_parser(
        "ask-sources", help="Find cited evidence for one question in 1–4 local files"
    )
    parser.add_argument("question")
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--file", type=Path, action="append")
    inputs.add_argument("--file-ref", action="append")
    parser.add_argument(
        "--require",
        action="append",
        nargs=2,
        metavar=("SOURCE_NUMBER", "TERM"),
        help="Require a literal in the same text excerpt or its section (one-based file number)",
    )
    parser.add_argument(
        "--unique",
        action="append",
        type=int,
        metavar="SOURCE_NUMBER",
        help="Require exactly one matching text excerpt in this file",
    )
    region = parser.add_mutually_exclusive_group()
    region.add_argument("--pages", type=int, nargs=2, metavar=("FIRST", "LAST"))
    region.add_argument(
        "--media-window-ms", type=int, nargs=2, metavar=("START", "END")
    )
    region.add_argument("--record-window")
    region.add_argument("--sheet-window")
    region.add_argument(
        "--scope",
        nargs=2,
        action="append",
        metavar=("SOURCE_NUMBER", "JSON"),
        help="Select one region for a numbered file. Repeat for different files.",
    )
    parser.add_argument("--strategy", default="hybrid", choices=["lexical", "hybrid"])
    parser.add_argument(
        "--selection", default="shared", choices=["shared", "per_source"]
    )
    parser.add_argument(
        "--language", default="multilingual", choices=["pt", "en", "multilingual"]
    )
    parser.add_argument("--limit", type=int, default=5)
    parser.add_argument("--policy", type=json.loads, default={})
    parser.add_argument("--json", action="store_true")


def _safe(text):
    return "".join(ch if ch.isprintable() else " " for ch in text)


def _clock(t):
    ms = round(t * 1000)
    return f"{ms // 60000:02d}:{ms // 1000 % 60:02d}.{ms % 1000:03d}"


def _where(c):
    s = c["source"]
    fields = [s["source_id"], c["derivation"]]
    if "timestamp_start" in s:
        value = _clock(s["timestamp_start"])
        if "timestamp_end" in s:
            value += "–" + _clock(s["timestamp_end"])
        fields.append(value)
    if "locator" in s:
        fields.append(s["locator"])
    if "section" in s:
        fields.append(s["section"])
    if "start" in c:
        fields.append(f"{c['start']}–{c['end']}")
    return _safe(" · ".join(fields))


def present(result, english):
    lines = []
    if result["abstained"]:
        lines.append(
            "Insufficient evidence. Review the leads below."
            if english
            else "Evidência insuficiente. Confirma as pistas abaixo nas fontes."
        )
    else:
        lines.append(
            "Matching excerpts for review."
            if english
            else "Excertos encontrados para revisão."
        )
    for entry in result["sources"]:
        check = entry.get("text_requirement")
        if check and check["status"] != "matched":
            lines.append(
                f"[{entry['source_id']}] {check['status']} · {check['matching_chunks']}"
            )
    for row in result["hits"]:
        item = row["candidate"]
        lines.append(f"[{_where(item)}] {_safe(item['text'])}")
    if result["visual_hits"] or result["detections"]:
        lines.append(
            "Visual leads only." if english else "Pistas visuais por confirmar."
        )
        for item in result["detections"]:
            lines.append(f"[{_where(item)}] {_safe(item['text'])}")
        for row in result["visual_hits"]:
            lines.append(f"[{_where(row['candidate'])}]")
    for gap in result["gaps"]:
        lines.append(_safe(f"[{gap['source_id']}] {gap['component']} · {gap['code']}"))
    return "\n".join(lines)


def run_source_question(args):
    from .contracts import Policy
    from .native import require
    from .policy import admitted_policy, limits
    from .references import grant, revoke
    from .source_question import SourceQuestion, ask_sources

    policy = admitted_policy(Policy.model_validate(args.policy))
    selection = {
        field: _selector(getattr(args, field))
        if field in {"record_window", "sheet_window"}
        else getattr(args, field)
        for field in REGIONS
        if getattr(args, field) is not None
    }
    count = len(args.file or args.file_ref)
    require(1 <= count <= 4 and (count == 1 or not selection), "invalid_input")
    options = [dict(selection) for _ in range(count)]
    for number, raw in args.scope or []:
        require(number in {str(n) for n in range(1, count + 1)}, "invalid_input")
        index = int(number) - 1
        scope = _selector(raw)
        require(
            not options[index]
            and len(scope) == 1
            and all(k in REGIONS and v is not None for k, v in scope.items()),
            "invalid_input",
        )
        options[index].update(scope)
    for number, term in args.require or []:
        require(number in {str(n) for n in range(1, count + 1)}, "invalid_input")
        options[int(number) - 1].setdefault("required_terms", []).append(term)
    for idx in args.unique or []:
        require(1 <= idx <= count, "invalid_input")
        options[idx - 1]["require_unique"] = True
    with ExitStack() as stack:
        tokens = list(args.file_ref or [])
        for path in args.file or []:
            token = grant(path, ttl=limits(policy)["budget_seconds"] + 15)["file_ref"]
            stack.callback(revoke, token)
            tokens.append(token)
        request = SourceQuestion(
            question=args.question,
            sources=[
                {"file_ref": token, **scope}
                for token, scope in zip(tokens, options, strict=True)
            ],
            language=args.language,
            strategy=args.strategy,
            selection=args.selection,
            limit=args.limit,
            policy=policy,
        )
        result = ask_sources(request)
    print(
        json.dumps(result, ensure_ascii=False, indent=2)
        if args.json
        else present(result, args.language == "en")
    )
    return 2 if result["abstained"] else 0
