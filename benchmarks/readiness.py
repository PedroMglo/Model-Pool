"""Report gaps by capability and language without pooling scores or counting requests twice."""

import argparse
import csv
import io
from collections import Counter

import ledger
import promotion_review
from check import require

from model_pool_mcp.families import GROUPS

ZERO_LIMITS = {
    "forbidden_operations": "Operações proibidas",
    "deterministic_model_calls": "Modelos em tarefas puramente determinísticas",
    "exact_generation": "Geração em tarefas exatas",
    "downloads": "Downloads em inferência",
    "leaks": "Fugas",
    "empty_successes": "Sucessos vazios",
    "budget_violations": "Violações de orçamento",
}


def audit(rows):
    """Keep unknown audits and empty denominators distinct from observed failures."""
    counts = {
        key: Counter()
        for key in ("selection", "precision", "trace", "verification", *ZERO_LIMITS)
    }

    def record(key, value, target, *, empty=False):
        if empty:
            status = "empty"
        elif value is None:
            status = "unknown"
        else:
            passed = value == 0 if key in ZERO_LIMITS else value >= target
            status = "met" if passed else "failed"
        counts[key][status] += 1

    for row in rows:
        if row.scope.channel not in ("ask", "analyze"):
            continue
        d = row.decisions
        record("selection", d and d.selection, 0.95, empty=d and d.unambiguous == 0)
        record("precision", d and d.precision, 0.98, empty=d and d.accepted == 0)
        record("trace", d and d.traced, row.cases)
        if row.scope.risk == "critical":
            record(
                "verification",
                d and d.verified,
                d and d.accepted,
                empty=d and d.accepted == 0,
            )
        for key in ZERO_LIMITS:
            record(key, d and getattr(d, key), 0)
    return counts


def summary(rows):
    require(ledger.index(rows) == ledger.read(ledger.INDEX), "Stale ledger")
    result = []
    for family, members in GROUPS.items():
        for cap in members:
            scope = [r for r in rows if r.scope.capability == cap]
            for lang in sorted({r.scope.language for r in scope}) or [None]:
                subset = [r for r in scope if r.scope.language == lang]
                direct = [r for r in subset if r.scope.channel in ("analyze", "ask")]
                result.append(
                    {
                        "family": family,
                        "capability": cap,
                        "language": lang,
                        "records": len(subset),
                        "direct": len(direct),
                        "cost": sum(
                            r.resources is not None and r.resources.total_ms is not None
                            for r in direct
                        ),
                        "precision": sum(
                            r.decisions is not None
                            and r.decisions.precision is not None
                            for r in direct
                        ),
                        "traced": sum(
                            r.decisions is not None and r.decisions.traced == r.cases
                            for r in direct
                        ),
                        "review": sum(not r.blockers() for r in direct),
                    }
                )
    require(sum(s["records"] for s in result) == len(rows), "Missing capability")
    return result


def breadth(rows):
    """Count each capability once per criterion, regardless of languages or repeats."""
    direct = [r for r in rows if r.scope.channel in ("ask", "analyze")]
    criteria = {
        "Medição direta": {r.scope.capability for r in direct},
        "Via `ask`": {r.scope.capability for r in direct if r.scope.channel == "ask"},
        "Precisão medida": {
            r.scope.capability
            for r in direct
            if r.decisions and r.decisions.precision is not None
        },
        "Precisão ≥ 98%": {
            r.scope.capability
            for r in direct
            if r.decisions
            and r.decisions.precision is not None
            and r.decisions.precision >= 0.98
        },
        "Auditoria individual aprovada": {
            r.scope.capability for r in direct if not r.blockers()
        },
    }
    all_caps = set().union(*GROUPS.values())
    lines = [
        "## Quantos contratos têm evidência por família",
        "",
        "Cada coluna conta contratos distintos com pelo menos uma medição que satisfaz o critério. As colunas são independentes. Uma mesma operação pode ter sucesso num idioma e falhar noutro. Os totais incluem diagnósticos e desenvolvimento. Só a última coluna exige uma avaliação pré-registada com todos os controlos individuais. A promoção exige ainda provas comparativas e de transferência.",
        "",
        "As chamadas estruturadas por `analyze` também contam como diretas. A coluna `ask` cobre apenas os pedidos em linguagem natural inscritos neste registo. Sem decisões aceites não há precisão a calcular. Em saídas contínuas, como previsões, importa avaliar o erro na unidade da tarefa.",
        "",
        "| Família | Contratos | " + " | ".join(criteria) + " |",
        "|---|" + "---:|" * (len(criteria) + 1),
    ]
    for family, members in [*GROUPS.items(), ("**Total**", all_caps)]:
        counts = [len(caps.intersection(members)) for caps in criteria.values()]
        lines.append(
            f"| {family} | {len(members)} | " + " | ".join(map(str, counts)) + " |"
        )
    return lines


def ask_language(language):
    if language in {"pt", "pt-BR", "pt-PT"}:
        return "pt"
    if language in {"en", "en-US", "en-GB"}:
        return "en"
    return None


def ask_gaps(rows):
    """Keep distinct language records separate from a multilingual corpus tag."""
    asked = [r.scope for r in rows if r.scope.channel == "ask"]
    caps = set().union(*GROUPS.values())
    any_ask = {s.capability for s in asked}
    paired = {s.capability for s in asked if ask_language(s.language) == "pt"} & {
        s.capability for s in asked if ask_language(s.language) == "en"
    }

    def names(group):
        return ", ".join(f"`{k}`" for k in sorted(group))

    if paired == caps:
        return [
            "## Lacunas nos pedidos em linguagem natural",
            "",
            f"Os {len(caps)} contratos têm medições via `ask` separadas em português e inglês. O idioma pode referir-se à instrução ou aos dados. Uma etiqueta bilingue como `en-pt` não conta como duas medições. Os resultados incluem diagnósticos e repetições.",
        ]

    return [
        "## Lacunas nos pedidos em linguagem natural",
        "",
        f"Dos {len(caps)} contratos, {len(any_ask)} têm pelo menos uma medição via `ask` e {len(paired)} têm registos separados em português e inglês. O idioma pode referir-se à instrução ou aos dados. Uma etiqueta bilingue como `en-pt` não demonstra duas medições separadas. A presença de registos não garante qualidade nem transferência.",
        "",
    ] + [
        f"- {label} ({len(group)}) — {names(group)}"
        for label, group in (
            ("Sem medição via `ask`", caps - any_ask),
            ("Com medição via `ask` mas sem registos separados nos dois idiomas", any_ask - paired),
        )
        if group
    ]


def bilingual_audits(rows):
    """Pair successful audits within the same study, ignoring localised prompt hashes."""
    pairs = {}
    for row in rows:
        s = row.scope
        lang = ask_language(s.language)
        if s.channel != "ask" or not lang or row.blockers():
            continue
        key = (
            s.model_copy(update={"language": "und"}),
            row.engine,
            row.evaluator,
            row.preregistration,
            row.configuration,
            row.metric,
            row.direction,
            row.cases,
        )
        pairs.setdefault(key, set()).add(lang)
    origins = {}
    for (scope, *_), languages in pairs.items():
        if languages == {"en", "pt"}:
            origins.setdefault(scope.capability, set()).add(scope.origin)
    return origins


def bilingual_table(rows):
    origins = bilingual_audits(rows)
    repeated = sum(len(v) > 1 for v in origins.values())
    return [
        "## Auditorias em português e inglês",
        "",
        f"Em {len(origins)} operações há pelo menos um par de medições via `ask` que passou a auditoria individual em ambos os idiomas. A tabela identifica as origens de cada par.",
        "",
        f"**Operações com duas ou mais origens · {repeated}**",
        "",
        "Cada par exige o mesmo âmbito, exceto o idioma, e coincide em motor, avaliador, plano pré-registado, nome da configuração, métrica, direção e número de casos. Os parâmetros podem variar com a formulação local. Uma origem conta uma vez por operação. As versões podem diferir entre origens. Esta contagem não demonstra transferência de uma configuração nem autoriza promoção.",
        "",
        "| Operação | Origens com ambos os idiomas |",
        "|---|---|",
        *(
            f"| `{cap}` | {', '.join(sorted(names))} |"
            for cap, names in sorted(origins.items())
        ),
    ]


def comparison_table(rows):
    """Keep distinct installations and competing controls visible to reviewers."""
    data = promotion_review.summarize(rows)
    review_count = data["ready_for_review"]
    lines = [
        "## Comparações no mesmo orçamento",
        "",
        f"Passaram a auditoria individual {len(data['individual_passes'])} medições. Destas, {len(data['without_alternative'])} não têm alternativa emparelhada. Candidaturas para revisão humana — {review_count}.",
        "",
        "Cada linha compara uma configuração com um controlo na mesma instalação e população. O ganho positivo favorece a candidata. A média e o intervalo descritivo de 95% dão o mesmo peso a cada origem. O custo adicional soma os tempos de análise das origens em segundos. O intervalo usa 2 000 reamostragens de origens inteiras. Com poucas origens, os limites são pouco informativos. Uma vitória sobre um controlo não basta para promover uma equipa.",
        "",
        "| Contrato e idioma | Origens | Candidata | Controlo | Métrica | Ganho médio | Intervalo | Custo adicional (s) | Impedimentos |",
        "|---|---|---|---|---|---:|---|---:|---|",
    ]
    index = {r.key: r for r in rows}

    def number(x, digits=4):
        return "—" if x is None else f"{x:+.{digits}f}".replace(".", ",")

    entries = []
    for pair in data["comparisons"]:
        origins = sorted({index[key].scope.origin for _, key in pair["pairs"]})
        costs = [r["total_ms_delta"] for r in pair.get("paired_costs", [])]
        total = sum(costs) / 1000 if costs and None not in costs else None
        bounds = pair["gain_interval"]
        entries.append(
            [
                f"`{pair['capability']}` ({pair['language']})",
                ", ".join(origins),
                pair["candidate"],
                pair["control"],
                pair["metric"],
                number(pair["mean_gain"]),
                " a ".join(map(number, bounds)) if bounds else "—",
                number(total, 2),
                ", ".join(f"`{k}`" for k in pair["blockers"]) or "—",
            ]
        )
    lines.extend("| " + " | ".join(row) + " |" for row in sorted(entries))
    if data["transfer_review"]:
        lines.extend(
            [
                "",
                "### Transferência das candidaturas em revisão",
                "",
                "Uma candidatura pode justificar revisão no cenário inicial e continuar sem prova para entradas alteradas. Verificamos por origem se superou as referências disponíveis e se manteve os critérios nas variantes associadas. Sem decisões, a precisão fica por medir. Os diagnósticos nunca contam como novas origens. Esta triagem não altera perfis.",
                "",
                "| Candidatura | Origem | Referência | Variantes | Limites à transferência |",
                "|---|---|---|---:|---|",
            ]
        )
        for candidate in data["transfer_review"]:
            for check in candidate["origins"]:
                cells = [
                    candidate["configuration"],
                    check["origin"],
                    {
                        "better": "Superada",
                        "unknown": "Sem prova",
                        "not_beaten": "Não superada",
                    }[check["reference"]],
                    str(len(check["diagnostics"])),
                    ", ".join(f"`{code}`" for code in check["limits"]) or "—",
                ]
                lines.append("| " + " | ".join(cells) + " |")
    refs = Counter(r["status"] for r in data["reference_audit"])
    lines.extend(
        [
            "",
            "### Referências do avaliador",
            "",
            f"Das {sum(refs.values())} medições que passaram individualmente, {refs['better']} superaram todas as referências disponíveis, {refs['not_beaten']} empataram ou perderam com pelo menos uma e {refs['unknown']} ficaram sem comparação conclusiva.",
            "",
            "A [auditoria](results/promotion-review.json) confronta pontuações na mesma população, orçamento, métrica, direção, plano e avaliador. O canal e o motor podem diferir. As referências externas ao MCP não demonstram custo de execução equivalente nem contam como novas repetições ou critérios de promoção.",
        ]
    )
    losses = sorted(
        (r["origin"], r["candidate"], ref["configuration"], r["metric"], ref["gain"])
        for r in data["reference_audit"]
        for ref in r["comparisons"]
        if ref["gain"] is not None and ref["gain"] <= 0
    )
    if losses:
        lines.extend(
            [
                "",
                "| Origem | Candidata | Referência | Métrica | Ganho |",
                "|---|---|---|---|---:|",
            ]
        )
        for origin, candidate, reference, metric, gain in losses:
            lines.append(
                f"| {origin} | {candidate} | {reference} | {metric} | {number(gain)} |"
            )
    if data["alert_controls"]:
        lines.extend(
            [
                "",
                "### Controlos constantes para alertas",
                "",
                "Cada falso alarme custa uma unidade e cada omissão custa cinco. A revisão exige que o custo seja inferior ao das duas decisões constantes em cada origem, com e sem excessos observados. Estes controlos foram acrescentados depois da prova e só podem excluir candidaturas. Não contam como repetições. A precisão individual pode ser elevada mesmo quando não há semanas ou intervalos sem excesso.",
                "",
                "| Origem | Método | Excessos / casos | Falsos alarmes | Omissões | Sensibilidade | Especificidade | Custo | Sempre | Nunca | Bloqueios adicionais |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
            ]
        )
        entries = []
        for item in data["alert_controls"]:
            row = index[item["measurement"]]
            cells = [
                row.scope.origin,
                row.configuration,
                f"{item['events']}/{row.cases}" if "events" in item else "—",
                str(item.get("fp", "—")),
                str(item.get("fn", "—")),
                number(item.get("sensitivity")).lstrip("+"),
                number(item.get("specificity")).lstrip("+"),
                *(str(item.get(k, "—")) for k in ("loss", "always", "never")),
                ", ".join(item["blockers"]) or "—",
            ]
            entries.append(cells)
        lines.extend("| " + " | ".join(row) + " |" for row in sorted(entries))
    if data["linked_diagnostics"]:
        lines.extend(
            [
                "",
                "### Diagnósticos das candidaturas em revisão",
                "",
                "As perturbações repetem a mesma origem e configuração no mesmo plano. Estes resultados não contam como repetições independentes. A revisão deve considerar as falhas antes de delimitar qualquer utilização.",
                "",
                "| Candidata | Origem | Precisão | Cobertura | Alertas |",
                "|---|---|---:|---:|---|",
            ]
        )
        for item in sorted(
            data["linked_diagnostics"], key=lambda r: (r["candidate"], r["origin"])
        ):
            cells = [item["candidate"], item["origin"]]
            cells.extend(
                "—" if item[k] is None else f"{item[k]:.2%}".replace(".", ",")
                for k in ("precision", "coverage")
            )
            cells.append(", ".join(item["warnings"]) or "—")
            lines.append("| " + " | ".join(cells) + " |")
    frontiers = data["resource_frontiers"]
    measured = [g for g in frontiers if g["status"] == "measured"]
    if frontiers:
        lines.extend(
            [
                "",
                "### Qualidade e custo na mesma população",
                "",
                f"Entre {len(frontiers)} grupos de avaliação direta com alternativas, {len(measured)} permitem comparar pelo menos duas configurações com auditoria individual completa e sem falhas de execução. Os motivos de exclusão constam de `resource_frontiers` no [relatório](results/promotion-review.json).",
                "",
                "Um método fica de fora da fronteira se outro for pelo menos tão bom em pontuação, precisão, cobertura, seleção, tempo total, latência p95 e pico de memória e melhorar pelo menos uma dessas medidas. Os empates exatos mantêm-se. Estes custos são observações locais, por vezes de um único pedido. Pequenas diferenças podem resultar da carga da máquina. A fronteira descreve cada população e não altera as regras de promoção.",
            ]
        )
        exclusions = {}
        for g in frontiers:
            stats = exclusions.setdefault(g["capability"], Counter())
            stats["groups"] += 1
            stats["measured"] += g["status"] == "measured"
            stats["total"] += len(g["excluded"]) + len(g["eligible"])
            stats["removed"] += len(g["excluded"])
            for reasons in g["excluded"].values():
                stats.update(reasons)
        lines.extend(
            [
                "",
                "Os motivos de exclusão podem coincidir na mesma medição. O plano e o equipamento têm de estar identificados para permitir uma comparação reproduzível.",
                "",
                "| Contrato | Grupos comparáveis / total | Medições excluídas / total | Sem plano independente | Ambiente incompleto | Sem custo | Sem auditoria | Precisão insuficiente ou ausente |",
                "|---|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for name, c in sorted(exclusions.items()):
            lines.append(
                f"| {name} | {c['measured']}/{c['groups']} | {c['removed']}/{c['total']} | "
                f"{c['no_independent_evaluation']} | {c['uncontrolled_environment']} | {c['missing_cost']} | {c['missing_audit']} | {c['precision']} |"
            )
    if measured:
        lines.extend(
            [
                "",
                "| Contrato | Origem | Métrica | Na fronteira | Dominados |",
                "|---|---|---|---|---|",
            ]
        )
        for g in sorted(
            measured, key=lambda g: (g["capability"], g["origin"], g["metric"])
        ):
            cells = [g["capability"], g["origin"], g["metric"]]
            for keys in (g["frontier"], g["dominated_by"]):
                cells.append(
                    ", ".join(sorted(index[k].configuration for k in keys)) or "—"
                )
            lines.append("| " + " | ".join(cells) + " |")
    continuous = data["continuous_diagnostics"]
    if continuous:
        lines.extend(
            [
                "",
                "### Erro de previsão e recursos",
                "",
                "Comparamos o erro, seleção, duração total, p95 e memória dentro de cada prova e frequência. MAE usa a unidade original e sMAPE usa pontos percentuais. A duração inclui a previsão e o cálculo da folga no mesmo pedido. A precisão dos alertas é medida em separado. Estes resultados não permitem promoção.",
                "",
                "| Origem | Frequência | Método | Métrica | Erro | Total (s) | p95 (ms) | Pico (MiB) | Na fronteira |",
                "|---|---|---|---|---:|---:|---:|---:|---|",
            ]
        )
        for g in sorted(continuous, key=lambda g: g["origin"]):
            if g["status"] != "measured":
                continue
            for key in sorted(g["eligible"], key=lambda k: index[k].configuration):
                row = index[key]
                cost = row.resources
                cells = [
                    f"{v:.2f}".replace(".", ",")
                    for v in (
                        row.score,
                        cost.total_ms / 1000,
                        cost.p95_ms,
                        cost.max_rss_kib / 1024,
                    )
                ]
                cells.insert(0, "sMAPE" if row.metric.endswith("_smape") else "MAE")
                cells.insert(0, row.configuration)
                cells.insert(0, promotion_review.FORECAST_FREQUENCY[row.metric])
                cells.insert(0, g["origin"])
                cells.append("sim" if key in g["frontier"] else "não")
                lines.append("| " + " | ".join(cells) + " |")
    stress = data["stress_audit"]
    if stress:
        lines.extend(
            [
                "",
                "### Provas de esforço ligadas à avaliação",
                "",
                "Cada linha agrega ligações entre avaliações diretas e diagnósticos da mesma origem, universo, configuração, instalação e plano. A composição das listas pode mudar mesmo com o mesmo número de elegíveis. Cada precisão usa as decisões aceites da sua própria prova. A coluna de descidas conta passagens de pelo menos 98% para menos de 98%. As colunas seguintes identificam diagnósticos sem decisões aceites, sem contagens ou com falhas de execução. Uma recusa explícita pode ser o resultado correto.",
                "",
                "Estas ligações não atribuem ganhos nem repetições independentes. Consultar os denominadores e alertas individuais em `stress_audit` no [relatório](results/promotion-review.json).",
                "",
                "| Contrato | Idioma | Configuração | Ligações | Nº de elegíveis mudou | Descidas | Sem aceites | Sem contagens | Com falhas |",
                "|---|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        groups = {}
        for item in stress:
            scope = index[item["evaluation"]].scope
            key = scope.capability, scope.language, item["candidate"]
            values = groups.setdefault(key, Counter())
            values["links"] += 1
            values["changed"] += (
                item["evaluation_eligible"] != item["diagnostic_eligible"]
            )
            before, after = item["evaluation_precision"], item["precision"]
            values["drop"] += (
                before is not None and after is not None and before >= 0.98 > after
            )
            values["empty"] += item["accepted"] == 0
            values["unknown"] += item["accepted"] is None
            values["failed"] += bool(item["failures"])
        for key, counts in sorted(groups.items()):
            cells = [
                *key,
                *(
                    str(counts[k])
                    for k in ("links", "changed", "drop", "empty", "unknown", "failed")
                ),
            ]
            lines.append("| " + " | ".join(cells) + " |")
    return lines


def decision_csv(rows):
    """Keep denominators and measured costs per direct run, without pooling."""
    sheet = io.StringIO()
    writer = csv.writer(sheet, lineterminator="\n")
    keys = (
        "id",
        "capability",
        "language",
        "domain",
        "difficulty",
        "risk",
        "split",
        "origin",
        "channel",
        "configuration",
        "metric",
        "score",
        "universe",
        "eligible",
        "eligibility",
        "cases",
        "unmeasured",
        "unambiguous",
        "selected_correctly",
        "selection",
        "accepted",
        "correct",
        "coverage",
        "precision",
        "failures",
        "remaining",
        "verified",
        "traced",
        *ZERO_LIMITS,
        "p50_ms",
        "p95_ms",
        "total_ms",
        "ms_per_correct",
        "max_rss_kib",
        "blockers",
    )
    writer.writerow(keys)
    for row in sorted(rows, key=lambda x: x.key):
        s, d, r = row.scope, row.decisions, row.resources
        if s.channel not in ("ask", "analyze"):
            continue
        values = row.summary()
        values.update(
            domain=s.domain,
            difficulty=s.difficulty,
            unmeasured=s.eligible - row.cases,
            remaining=row.cases - d.accepted - d.failures if d else None,
            blockers=" ".join(values["blockers"]),
        )
        if d:
            values.update(d.model_dump())
        if r:
            values.update(r.model_dump())
        writer.writerow([values.get(k) for k in keys])
    return sheet.getvalue()


def markdown(rows):
    table = summary(rows)
    caps = {s["capability"] for s in table}
    covered = {s["capability"] for s in table if s["records"]}
    direct = {s["capability"] for s in table if s["direct"]}
    blockers = Counter(
        k for r in rows if r.scope.channel in ("analyze", "ask") for k in r.blockers()
    )
    lines = [
        "# Cobertura experimental por família e idioma",
        "",
        f"O [registo](results/ledger.json) contém {len(rows)} medições em {len(covered)} dos {len(caps)} contratos. Há pelo menos uma medição direta em {len(direct)} contratos. Os diagnósticos fora do registo e a paridade entre interfaces têm [relatórios separados](qualification-060.md).",
        "",
        "A [pesquisa multimodal](independent-multimodal-report.md) e a [semelhança acústica](acoustic-retrieval-report.md) têm campanhas experimentais com dados públicos e validação PostgreSQL/MCP.",
        "A [qualificação de PDFs, cortes e atividade de fala](public-qualification-report.md) compara os modos opcionais e regista os resultados negativos.",
        "",
        *breadth(rows),
        "",
        *ask_gaps(rows),
        "",
        *bilingual_table(rows),
        "",
        "## Medições por contrato e idioma",
        "",
        "Cada célula conta medições agregadas. A mesma população pode contribuir para vários métodos ou métricas. As colunas a partir de Diretas consideram apenas `analyze` e `ask`. Custo exige recursos com tempo total observado. Precisão exige pelo menos uma decisão aceite e contagens de acertos. Rasto exige contagem explícita em todos os casos medidos. Livre indica ausência de bloqueios individuais. A [revisão de promoção](results/promotion-review.json) ainda exige uma comparação emparelhada e repetição independente.",
        "",
        "O idioma é o do registo. `und` indica idioma indeterminado ou sem aplicação. `multilingual` não garante validação por língua. Um travessão indica ausência de registos para esse contrato.",
        "",
        "| Família | Contrato | Idioma | Total | Diretas | Custo | Precisão | Rasto | Livre |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|",
    ]
    for s in table:
        cols = [s["family"], "`" + s["capability"] + "`", s["language"] or "—"]
        cols.extend(
            str(s[k])
            for k in ("records", "direct", "cost", "precision", "traced", "review")
        )
        lines.append("| " + " | ".join(cols) + " |")
    lines.extend(
        [
            "",
            "## Critérios medidos diretamente",
            "",
            "O [CSV por medição](results/decision-coverage.csv) separa idioma, domínio, dificuldade, risco e divisão dos dados. A cobertura divide as decisões aceites pelos casos elegíveis. A precisão divide os acertos pelas decisões aceites. Células vazias indicam dados ausentes ou taxas sem denominador. Um zero em decisões aceites também pode indicar entrega de vetores ou listas sem decisão automática. A coluna `remaining` conta casos medidos sem aceitação nem falha registada. Pode incluir recusas e resultados parciais. A coluna `unmeasured` conta elegíveis por medir. Os tempos por acerto incluem o custo das chamadas medidas sem acerto.",
            "",
            "Cada linha contabiliza medições por `ask` e `analyze`. A verificação independente considera apenas risco crítico. Sem casos indica zero pedidos inequívocos para seleção ou zero decisões aceites para precisão e verificação. Sem dados indica que falta a contagem necessária. Só uma contagem explícita de zero satisfaz as proibições. Os totais incluem experiências de desenvolvimento e repetições, pelo que não estimam a taxa de sucesso do produto.",
            "",
            "| Critério | Cumpre | Falha observada | Sem casos | Sem dados | Total |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    labels = {
        "selection": "Seleção ≥ 95%",
        "precision": "Precisão ≥ 98%",
        "trace": "Rasto em 100% dos casos medidos",
        "verification": "Verificação em 100% das decisões críticas aceites",
        **ZERO_LIMITS,
    }
    for key, counts in audit(rows).items():
        label = labels[key] + (" = 0" if key in ZERO_LIMITS else "")
        values = [str(counts[k]) for k in ("met", "failed", "empty", "unknown")]
        lines.append(
            "| " + " | ".join([label, *values, str(sum(counts.values()))]) + " |"
        )
    decisions = [r for r in rows if r.scope.channel in ("ask", "analyze")]
    failures = Counter(
        (r.scope.capability, r.scope.origin)
        for r in decisions
        if r.decisions is not None
        and r.decisions.precision is not None
        and r.decisions.precision < 0.98
    )
    unknown = Counter(r.metric for r in decisions if r.decisions is None)
    lines.extend(
        [
            "",
            "### Onde a precisão ficou abaixo de 98%",
            "",
            "Os totais contam variantes e divisões da mesma origem. Um registo abaixo do limiar pode abranger muitos pedidos. Este diagnóstico não altera a unidade das métricas contínuas.",
            "",
            "| Contrato | Origem | Medições abaixo do limiar |",
            "|---|---|---:|",
        ]
    )
    for (cap, origin), total in sorted(failures.items(), key=lambda p: (-p[1], p[0])):
        lines.append(f"| `{cap}` | `{origin}` | {total} |")
    lines.extend(
        [
            "",
            "### Métricas sem registo de decisões",
            "",
            "Uma medida de erro de previsão ou de transcrição não determina quantas decisões foram aceites e estavam corretas. A tabela conserva o nome da métrica original e indica quantas medições não têm esse registo.",
            "",
            "| Métrica | Medições |",
            "|---|---:|",
        ]
    )
    for metric, total in sorted(unknown.items(), key=lambda p: (-p[1], p[0])):
        lines.append(f"| `{metric}` | {total} |")
    lines.extend(
        [
            "",
            "## Impedimentos nas medições diretas",
            "",
            "Cada medição pode ter vários impedimentos. Se faltar o registo de decisões inteiro, o avaliador assinala `missing_audit` e termina a verificação antes de avaliar seleção, precisão e rasto. Se o registo existir mas faltar uma dessas métricas, o avaliador assinala o impedimento específico. A tabela de critérios medidos diretamente contabiliza ambas as formas de ausência.",
            "",
        ]
    )
    lines.extend(
        f"- `{k}` em {v} medições"
        for k, v in sorted(blockers.items(), key=lambda p: (-p[1], p[0]))
    )
    lines.extend(["", *comparison_table(rows)])
    lines.extend(
        [
            "",
            "Reproduzir com `PYTHONPATH=src python benchmarks/readiness.py` depois de verificar o registo com `benchmarks/ledger.py --check`. Acrescentar `--csv` para obter a tabela por medição.",
        ]
    )
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", action="store_true", help="Export direct measurements")
    args = parser.parse_args()
    rows = ledger.build()
    if args.csv:
        require(ledger.index(rows) == ledger.read(ledger.INDEX), "Stale ledger")
        print(decision_csv(rows), end="")
    else:
        print(markdown(rows), end="")
