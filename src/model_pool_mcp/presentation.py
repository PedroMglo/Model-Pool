"""Render user-facing answers from validated results and the request language."""

import re

QUESTIONS = {
    "file": ("Que ficheiro devo usar?", "Which file should I use?"),
    "query": (
        "Que expressão devo procurar entre aspas?",
        "What should I search for in quotes?",
    ),
    "one_query": (
        "Indica uma única expressão de pesquisa ou separa as pesquisas em pedidos distintos.",
        "Specify a single search expression or send each search separately.",
    ),
    "track": (
        "Queres pesquisar o texto no ecrã ou a transcrição?",
        "Search on-screen text or the transcript?",
    ),
    "chronology": (
        "Qual é a ordem temporal original?",
        "What is the original time order?",
    ),
    "incomplete_column": (
        "Há dados em falta ou não numéricos. Como devo tratá-los?",
        "How should missing or non-numeric data be handled?",
    ),
    "column": ("Que coluna numérica devo usar?", "Which numeric column should I use?"),
    "equations": ("Quais são as equações lineares?", "What are the linear equations?"),
    "evidence": (
        "Qual é a afirmação e que evidência devo usar para a verificar?",
        "What is the claim and which evidence should I check it against?",
    ),
    "labels": ("Quais são as categorias?", "Which categories should I use?"),
    "intent_text": ("Que pedido devo classificar?", "Which request should I classify?"),
    "video": (
        "Queres duração, cenas, transcrição ou análise multimodal?",
        "Duration, cuts, transcription or multimodal analysis?",
    ),
    "page": ("Qual é a página?", "Which page?"),
    "filter": (
        "Qual é o filtro, por exemplo preço>10?",
        "Which filter, for example price>10?",
    ),
    "ambiguous": ("Que resultado pretendes obter?", "What result do you need?"),
    "insufficient_data": ("Que dados devo usar?", "What data should I use?"),
}


def append_issues(answers, errors, tr, language, *, multiple_sources):
    for err in errors:
        code = err["code"]
        if code == "not_run":
            answers.append(
                tr("Tarefa não executada", "Task not run") + f" ({err['component']})."
            )
            continue
        if code == "arithmetic_unverified":
            # The amount label in the normal answer already warns the user.
            continue
        if code in QUESTIONS:
            question = QUESTIONS[code][language == "en"]
            if question not in answers:
                answers.append(question)
        elif code == "truncated" and err.get("component") in ("read", "ocr"):
            answers.append(
                tr(
                    "A leitura atingiu o limite de texto. O resultado está incompleto.",
                    "The text limit was reached. This reading is incomplete.",
                )
            )
        elif code == "formula_not_decoded":
            answers.append(
                tr(
                    "A extração deixou fórmulas por ler. Confirma-as no documento original.",
                    "Some formulas could not be read. Check the original document.",
                )
            )
        elif code == "no_matching_line":
            answers.append(
                tr(
                    "Nenhuma linha contém todas as referências.",
                    "No line contains all references.",
                )
            )
        elif code == "ambiguous_line":
            answers.append(
                tr(
                    "Várias linhas contêm todas as referências.",
                    "Several lines contain all references.",
                )
            )
        elif code == "conflict":
            answers.append(
                tr(
                    "Encontrei informações contraditórias. Confirma os trechos nas fontes originais.",
                    "The evidence conflicts. Check the passages in the original sources.",
                )
            )
        elif code == "insufficient_evidence" and multiple_sources:
            answers.append(
                tr(
                    "Falta evidência suficiente em pelo menos uma fonte. Fornece o trecho relevante de cada ficheiro.",
                    "At least one source lacks sufficient evidence. Provide the relevant passage from each file.",
                )
            )
        else:
            answers.append(
                tr("Resultado incompleto", "Incomplete result") + f" ({code})."
            )


def _literal(value):
    """Keep control characters inside quoted data in the text response."""
    import json

    return json.dumps(value, ensure_ascii=not value.isprintable())


def _render_entities(result, tr):
    lines = []
    if "text_count" in result:
        total = result["text_count"]
        missing = result["without_hits"]
        lines.append(
            tr(
                f"Entidades encontradas em {total - len(missing)} de {total} textos.",
                f"Entities found in {total - len(missing)} of {total} texts.",
            )
        )
        if missing:
            lines.append(
                tr("Textos sem deteções", "Texts without detections")
                + " — "
                + ", ".join(str(i + 1) for i in missing)
            )
    lines.append(
        tr(
            "Os intervalos contam caracteres a partir de zero e excluem a posição final.",
            "Character offsets start at zero and exclude the end position.",
        )
    )
    for item in result["entities"]:
        prefix = ""
        if "text_index" in item:
            prefix = tr("Texto", "Text") + f" {item['text_index'] + 1} "
        lines.append(
            f"{prefix}[{item['start']}, {item['end']}) · "
            f"{_literal(item['label'])} — {_literal(item['text'])}"
        )
    return "\n".join(lines)


def render(goal, r, tr, decision, *, rank_fusion):
    if goal == "entities" and r.get("entities"):
        return _render_entities(r, tr)
    if goal == "classify_intent":
        if r["abstained"]:
            return tr(
                "Não foi possível escolher uma intenção com segurança.",
                "There was insufficient evidence to select an intent.",
            )
        return (
            tr("Intenção proposta", "Suggested intent")
            + f" “{r['selection']}”. "
            + tr("Confirma antes de agir.", "Confirm before acting.")
        )
    if goal == "align":
        notes = []
        total_pairs = len(r["records"]["links"] if "records" in r else r["alignments"])
        if total_pairs > 10:
            notes.append(
                tr(
                    f"Mostram-se 10 de {total_pairs} pares. A lista completa está no resultado estruturado.",
                    f"Showing 10 of {total_pairs} pairs. The structured result contains the full list.",
                )
            )
        if audit := r.get("quantity_check"):
            total = audit["proposals"]
            checked = audit["compared"]
            removed = len(audit["conflicts"])
            notes.append(
                tr(
                    f"Medidas comparadas em {checked}/{total} pares. Pares excluídos por conflito — {removed}.",
                    f"Measurements compared in {checked}/{total} pairs. Excluded for conflicts — {removed}.",
                )
            )
        if "records" in r:
            group = r["records"]
            label = tr("Registos", "Records")
            fields = tr("campos", "fields")
            warning = tr(
                "A semelhança dos campos não prova equivalência.",
                "Similar fields do not prove equivalence.",
            )
            lines = [
                f"{label} {h['source_index'] + 1} ↔ {h['target_index'] + 1} "
                f"({h['support']}/{group['size']} {fields})"
                for h in group["links"][:10]
            ]
            if r.get("review", {}).get("suggestions"):
                count = len(r["review"]["suggestions"])
                lines.append(
                    tr(
                        f"Sugestões por rever em separado — {count}",
                        f"Separate suggestions awaiting review — {count}",
                    )
                )
            return "\n".join([*lines, *notes, warning])

        def passage(item):
            page = f"p.{item['page']} " if item.get("page") else ""
            column = f" C{item['column']}" if item.get("column", 1) != 1 else ""
            return f"{page}L{item['line']}{column} {_literal(item['text'])}"

        lines = [
            f"{passage(h['source'])} ↔ {passage(h['target'])} ({h['cosine']:.3f})"
            for h in r["alignments"][:10]
        ]
        return "\n".join([*lines, *notes])
    if goal == "compare" and "changes" in r:
        lines = [str(r["count"]) + tr(" alterações", " changes")]
        for change in r["changes"]:
            for side, mark in (("before", "-"), ("after", "+")):
                block = change[side]
                lines.extend(
                    f"{mark} L{i} {text}"
                    for i, text in enumerate(block["lines"], block["line"])
                )
        return "\n".join(lines)
    if goal == "duration":
        minutes, seconds = divmod(r["duration_seconds"], 60)
        return f"{int(minutes)} min {seconds:.3f} s"
    if goal == "metadata":
        lines = []
        if r.get("duration_seconds") and "duration" not in decision.goals:
            lines.append(f"{r['duration_seconds']:.3f} s")
        for stream in r["streams"]:
            name = (
                tr("Áudio", "Audio")
                if stream["type"] == "audio"
                else tr("Vídeo", "Video")
            )
            parts = [name, stream.get("canonical_codec", stream["codec"])]
            if rate := stream.get("sample_rate_hz"):
                parts.append(f"{rate} Hz")
            if channels := stream.get("channels"):
                label = (
                    tr("canal", "channel")
                    if channels == 1
                    else tr("canais", "channels")
                )
                parts.append(f"{channels} {label}")
            lines.append(" · ".join(parts))
        return "\n".join(lines)
    if goal == "invoice":
        label = (
            tr("Total", "Total")
            if r["arithmetic_checked"]
            else tr(
                "Total indicado, sem confirmação aritmética",
                "Printed total, arithmetic unverified",
            )
        )
        currency = r["currency"] or ""
        lines = []
        if r["total"] is not None:
            lines.append(f"{label} {r['total']} {currency}".strip())
        if r["amount_due"] is not None:
            title = tr("Valor a pagar indicado", "Printed amount due")
            lines.append(f"{title} {r['amount_due']} {currency}".strip())
        if not r["arithmetic_checked"]:
            lines.append(
                tr(
                    "A reconciliação está incompleta. Confirma os campos no documento.",
                    "Reconciliation incomplete. Check the original document.",
                )
            )
        return "\n".join(lines)
    if goal == "page_count":
        return f"{r['pages']} " + tr("página(s)", "page(s)")
    if "segments" in r or "events" in r:
        video = goal == "analyze_video"
        segments = r.get("transcribed" if video else "segments", [])
        label = tr("Fala", "Speech") + " · " if video else ""
        lines = [
            (s["start"], f"{s['start']:.2f}s {label}{s['text']}") for s in segments
        ]
        for event in r.get("events", []):
            details = []
            if text := event.get("ocr", "").strip():
                details.append((tr("Ecrã", "Screen") + " · " if video else "") + text)
            if objects := event.get("classified"):
                names = ", ".join(x["label"] for x in objects)
                details.append(
                    (tr("Objetos", "Objects") + " · " if video else "") + names
                )
            if "cosine" in event:
                details.append(str(event["cosine"]))
            if "jpeg_b64" in event:
                details.append("JPEG")
            if details:
                lines.append((event["at"], f"{event['at']}s " + " · ".join(details)))
        # A visual search is ranked by similarity. Only the combined view is chronological.
        if video:
            lines.sort(key=lambda line: line[0])
            if not lines and r.get("events"):
                count = len(r["events"])
                return tr(
                    f"{count} fotogramas analisados sem conteúdo reconhecido.",
                    f"{count} frames analysed with no recognised content.",
                )
        transcript = "\n".join(text for _, text in lines)
        if segments and r.get("speech_language" if video else "language") == "pt":
            transcript += "\n" + tr(
                "Confirma a transcrição portuguesa no áudio original. A avaliação local revelou omissões frequentes.",
                "Check Portuguese transcripts against the original audio. Local evaluation found frequent omissions.",
            )
        return transcript
    if "cuts" in r:
        return (
            tr("Mudanças de cena estimadas", "Estimated scene changes")
            + " (s) "
            + str(r["cuts"])
        )
    if "objects" in r:
        return ", ".join(x["label"] for x in r["objects"])
    if goal == "code":
        if "tables" in r:
            answer = tr("Tabelas", "Tables") + " " + (", ".join(r["tables"]) or "0")
            if "referenc" in decision.positive:
                answer += (
                    "\n"
                    + tr("Referências", "References")
                    + " "
                    + (", ".join(r["references"]) or "0")
                )
            return answer
        lines = []
        if "symbols" in r:

            def describe(symbol):
                name = symbol["name"]
                if symbol.get("kind") == "pair":
                    name = _literal(name)
                return f"{name} (L{symbol['line']})"

            lines.append(
                tr("Símbolos", "Symbols")
                + " "
                + (", ".join(describe(s) for s in r["symbols"]) or "0")
            )
            lines.append(
                tr("Importações", "Imports")
                + " "
                + (", ".join(s["module"] for s in r["imports"]) or "0")
            )
        if re.search("referenc", decision.positive):
            lines.append(
                ", ".join(
                    f"{s['name']} (L{s['line']})" for s in r.get("references", [])
                )
            )
        for diag in r.get("diagnostics", []) + r.get("ruff_diagnostics", []):
            lines.append(str(diag.get("message", diag)))
        if r.get("ruff_status") == "complete" and not r["ruff_diagnostics"]:
            lines.append(tr("O Ruff não encontrou problemas.", "Ruff found no issues."))
        elif r.get("ruff_status") == "truncated":
            lines.append(
                tr(
                    "Só são apresentados os primeiros 200 diagnósticos do Ruff.",
                    "Only the first 200 Ruff diagnostics are shown.",
                )
            )
        return "\n".join(lines) or str(r.get("syntax_valid"))
    if "matches" in r:
        if r.get("method") == "unique_line":
            hit = r["matches"][0]
            columns = ", ".join(str(s["start"] + 1) for s in hit["spans"])
            return tr(
                f"Linha {hit['line']}, colunas {columns}.",
                f"Line {hit['line']}, columns {columns}.",
            )
        if "track" in r:
            title = tr(
                "ocorrência(s) exata(s) nas amostras", "exact match(es) in samples"
            )
            extra = []
            if r.get("suggestions"):
                extra.append(
                    tr(
                        "Grafias próximas para confirmar no áudio",
                        "Similar spellings to check in the audio",
                    )
                )
                extra.extend(
                    f"{x['at']}s [{x['recognized']}] {x['excerpt']}"
                    for x in r["suggestions"]
                )
            return "\n".join(
                [
                    f"{r['count']} {title}",
                    *(f"{x['at']}s {x['excerpt']}" for x in r["matches"][:10]),
                    *extra,
                ]
            )
        return (
            f"{r['count']} "
            + tr("ocorrência(s)", "match(es)")
            + "\n"
            + "\n".join(
                f"{x['page'] or ''} L{x['line']} {x['excerpt']}"
                for x in r["matches"][:10]
            )
        )
    if rank_fusion and r.get("method") == "reserved_unanimity":
        if r["skip_remaining"]:
            return tr(
                "A lista completa não pode ser unânime. Dispensa-se a consulta das listas restantes.",
                "The full shortlist cannot be unanimous. Skip the remaining lists.",
            )
        return tr(
            "Ainda é preciso consultar as listas restantes para avaliar a unanimidade.",
            "Check the remaining lists to assess unanimity.",
        )
    if rank_fusion and r.get("method") == "unanimity_bound":
        if r["skip_second"]:
            return tr(
                "A unanimidade é impossível. Dispensa-se a segunda lista.",
                "Unanimity is impossible. Skip the second list.",
            )
        return tr(
            "É preciso consultar a segunda lista para avaliar a unanimidade.",
            "Check the second list to assess unanimity.",
        )
    if "ranking" in r:
        if rank_fusion:
            return (
                tr(
                    "Posições para revisão (a partir de zero)",
                    "Review positions (zero-based)",
                )
                + "\n"
                + ", ".join(str(item["index"]) for item in r["ranking"])
            )

        def cite(hit):
            page = f"p.{hit['page']} " if hit.get("page") else ""
            line = f"L{hit['line']}" if hit.get("line") else f"#{hit['index']}"
            return f"{page}{line} {hit['text']}"

        hits = [h for h in r["ranking"] if h.get("ranks", True)]
        if "support" in r and "context" not in r:
            return (
                tr("Sugestão de leitura", "Reading suggestion") + "\n" + cite(hits[0])
            )
        if "context" in r:
            summary = (
                tr("Contexto de leitura", "Reading context")
                + "\n"
                + "\n".join(cite(hit) for hit in r["context"]["passages"])
            )
        else:
            summary = "\n".join(cite(hit) for hit in hits[:3])
        if r.get("method") == "bm25":
            summary = tr("Apenas pesquisa lexical. ", "Lexical search only. ") + summary
        if len(r.get("tied_first", [])) > 1:
            summary = (
                tr("Empate no primeiro lugar. ", "Tie for first place. ") + summary
            )
        elif r.get("disagreement"):
            summary = tr("Os métodos divergem. ", "Retrievers disagree. ") + summary
        return summary
    if goal == "linear":
        if not r["consistent"]:
            return tr("O sistema não tem solução.", "The system has no solution.")
        return ", ".join(r.get("variables", [])) + " " + r["solution"]
    if "pages" in r and isinstance(r["pages"], list):
        return "\n".join(p["text"] for p in r["pages"])
    if "markdown" in r:
        return r["markdown"]
    if "vectors" in r:
        return f"{len(r['vectors'])} × {r['dimension']}"
    if goal == "count":
        return tr(
            f"{r['lines']} linhas, {r['words']} palavras, {r['characters']} caracteres",
            f"{r['lines']} lines, {r['words']} words, {r['characters']} characters",
        )
    if goal == "verify":
        if "relations" in r:
            return (
                tr("Pares avaliados", "Pairs evaluated") + f" ({len(r['relations'])})"
            )
        return (
            tr("Relação com a evidência", "Relation to evidence")
            + " — "
            + r["relation"]
        )
    selection = r.get("alert_selection", {})
    if goal == "capacity_plan":

        def series(numbers):
            return ", ".join(f"{n:.8g}" for n in numbers)

        def steps(indices):
            return ", ".join(map(str, indices)) or tr("nenhum", "none")

        lines = []
        if "alert" in selection:
            verdict = (
                tr("Alerta", "Alert")
                if selection["alert"]
                else tr("Sem alerta", "No alert")
            )
            lines.extend(
                [
                    verdict + " · " + selection["selected"],
                    tr(
                        "Experimental. A decisão usa custos e histórico.",
                        "Experimental. The decision uses costs and past observations.",
                    ),
                ]
            )
        lines.extend(
            [
                tr("Capacidade", "Capacity") + f" {r['capacity']:.8g}",
                tr("Folga prevista", "Forecast headroom") + " " + series(r["headroom"]),
                tr("Passos com excesso previsto", "Projected excess at steps")
                + " — "
                + steps(r["exceeded_steps"]),
                tr(
                    "Passos com excesso possível na banda empírica",
                    "Possible excess within the empirical band at steps",
                )
                + " — "
                + steps(r["possible_excess_steps"]),
            ]
        )
        if "scenario" in r:
            lines.append(
                tr("Folga no cenário não verificado", "Unverified scenario headroom")
                + " "
                + series(r["scenario"]["headroom"])
            )
        return "\n".join(lines)
    if goal == "forecast":
        text = (
            tr("Previsão", "Forecast")
            + " "
            + ", ".join(f"{n:.8g}" for n in r["forecast"])
        )
        if "alert" in selection and "capacity_plan" not in decision.goals:
            text += "\n" + (
                tr("Alerta experimental", "Experimental alert")
                if selection["alert"]
                else tr("Sem alerta experimental", "No experimental alert")
            )
        if "scenario" in r:
            text += "\n" + tr("Cenário não verificado", "Unverified scenario")
            text += " " + ", ".join(f"{n:.8g}" for n in r["scenario"]["forecast"])
        return text
    if goal == "optimize":
        return (
            tr("Índices selecionados", "Selected indices")
            + " "
            + str(r["selected"])
            + " · "
            + tr("valor", "value")
            + f" {int(r['total_value'])}"
        )
    if "rows" in r:
        import json

        return json.dumps(r["rows"], ensure_ascii=False, indent=2)
    if goal == "posterior":
        lo, hi = r["interval_95"]
        return (
            tr("Média posterior", "Posterior mean")
            + f" {r['mean']:.8g}\n"
            + tr("Intervalo de credibilidade de 95%", "95% credible interval")
            + f" [{lo:.8g}, {hi:.8g}]\n"
            + tr("Distribuição posterior", "Posterior distribution")
            + f" Beta({r['alpha']:g}, {r['beta']:g})"
        )
    if "mean" in r:
        return (
            tr("Média", "Mean")
            + f" {r['mean']}  "
            + ", ".join(
                f"{k} = {v}"
                for k, v in r.items()
                if k not in ("mean", "limitations", "column", "verification")
            )
        )
    if "anomalies" in r:
        if not r["anomalies"]:
            return tr("Nenhuma anomalia assinalada.", "No outliers flagged.")
        if "scores" in r:
            return (
                tr(
                    "Índices para revisão (a partir de zero)",
                    "Review indices (zero-based)",
                )
                + " — "
                + ", ".join(map(str, r["anomalies"]))
            )
        return (
            tr(
                "Leituras para revisão (registo a partir de 1, valor)",
                "Readings for review (one-based record, value)",
            )
            + " — "
            + ", ".join(f"({hit['record']}, {hit['value']})" for hit in r["anomalies"])
        )
    return "\n".join(
        f"{k} = {v}"
        for k, v in r.items()
        if k not in ("limitations", "scores", "vector")
    )
