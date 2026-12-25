"""Compact, read-only view of the HPC ledger."""

from datetime import timedelta
from html import escape
from math import ceil

from model_pool_mcp.compute.contracts import utcnow
from model_pool_mcp.compute.phases import observed_t4_usage
from model_pool_mcp.compute.recovery import scope, unresolved
from scripts.hpc_batch import worker_active
from scripts.hpc_usage import usage

PROVIDERS = {
    "google-colab": ("Google Colab", "colab"),
    "modal": ("Modal", "modal"),
    "kaggle": ("Kaggle", "kaggle"),
}
TASK_NAMES = {
    "t4-vector-similarity-v1": "Comparação de vetores",
    "torch-fp32-bmm-capacity-v1": "Teste matricial",
    "jax-matmul-4096": "Teste matricial",
    "synthetic-t4-binary-classification": "Classificação",
}
PAGE_SIZE = 10
TASK_DAYS = 30

STYLE = """
:root{color-scheme:light;--text:#192439;--muted:#58667b;--line:#e4e9f1;--page:#f4f6fb;--card:#fff}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--text);font:15px/1.5 system-ui,sans-serif}
main{max-width:1120px;padding:48px clamp(18px,4vw,48px) 60px;margin:auto}
header,.tasks-heading,.card-heading,.metric,.pages{display:flex;align-items:center;justify-content:space-between;gap:14px}
header{margin-bottom:26px}h1,h2,h3,p{margin:0}h1{font-size:clamp(28px,4vw,42px);line-height:1.13;letter-spacing:-.045em}
h2{font-size:22px;letter-spacing:-.025em}h3{font-size:18px;letter-spacing:-.015em}
.muted,small{color:var(--muted)}small{font-size:13px}.refresh,.pages a{background:#fff;border:1px solid var(--line);border-radius:8px;
padding:7px 13px;color:#334366;text-decoration:none;font-weight:600;white-space:nowrap}a:focus-visible,summary:focus-visible{outline:2px solid #4744a3;outline-offset:3px}
.providers{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,290px),1fr));gap:16px;margin-bottom:32px}
.card,.tasks{background:var(--card);border:1px solid var(--line);border-radius:16px;box-shadow:0 6px 24px #17284b08}
.card{padding:21px;--accent:#99621e;--fill:#e9a648;--soft:#fff6e6}.modal{--accent:#5147a7;--fill:#796bd2;--soft:#f0edff}
.kaggle{--accent:#15618a;--fill:#339acc;--soft:#e6f5ff}.card-heading{justify-content:flex-start}.mark{width:12px;height:12px;border-radius:50%;background:var(--fill);box-shadow:0 0 0 6px var(--soft);margin:0 5px}
.ring{display:grid;place-items:center;width:157px;height:157px;border-radius:50%;margin:23px auto 20px;
background:conic-gradient(var(--fill) 0 var(--used),var(--soft) var(--used) 100%)}
.ring-core{display:flex;flex-direction:column;align-items:center;justify-content:center;width:133px;height:133px;border-radius:50%;background:#fff;text-align:center}
.ring strong{font-size:27px;font-weight:730;letter-spacing:-.045em;line-height:1.1}.ring small{margin-top:5px}
.unknown .ring{background:#eef1f6}
.metrics{display:grid;gap:8px}.metric{font-variant-numeric:tabular-nums}.metric span{color:var(--muted)}
.metric b{font-weight:680;white-space:nowrap}.basis{margin-top:12px;padding-top:11px;border-top:1px solid var(--line);color:var(--muted);font-size:13px}
.tasks{overflow:hidden}.tasks-heading{padding:17px 20px}.scroll{overflow-x:auto}table{width:100%;border-collapse:collapse;text-align:left;white-space:nowrap}
th,td{border-top:1px solid var(--line);padding:11px 20px}th{background:#f8faff;color:var(--muted);font-size:12px;font-weight:650}td{font-variant-numeric:tabular-nums}
.task-name{font-weight:650}.task-id{font:12px ui-monospace,monospace;color:var(--muted);overflow-wrap:anywhere}.task-id summary{cursor:pointer;width:max-content}
.status{display:inline-block;padding:3px 8px;border-radius:6px;font-size:12px;font-weight:650;background:#edf0f7;color:#39465c}
.done{background:#e6f5ee;color:#165d40}.warn{background:#fff1dc;color:#82500e}.failed{background:#fceced;color:#8f3343}
.pages{padding:13px 20px;border-top:1px solid var(--line)}.empty{padding:8px 20px 20px;color:var(--muted)}
@media(max-width:680px){
main{padding-top:25px}.tasks-heading{align-items:flex-start}
table,tbody{display:block}thead{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%)}
tbody tr{display:grid;grid-template-columns:minmax(0,1fr) auto;gap:4px 12px;padding:12px 16px;border-top:1px solid var(--line)}
td{padding:0;border:0;white-space:normal}td:first-child{grid-area:1/1}td:last-child{grid-area:1/2;justify-self:end}
.task-provider{grid-row:2;grid-column:1/-1}.task-provider div{display:inline}.task-provider small::before{content:' · '}
.task-start{grid-area:3/1}.task-duration{grid-area:3/2;justify-self:end}.task-start,.task-duration{font-size:13px;color:var(--muted)}
.task-duration::before{content:'GPU · '}
}
"""


def _number(value, digits=2):
    return f"{value:.{digits}f}".replace(".", ",")


def _duration(seconds):
    if seconds is None:
        return "—"
    if seconds >= 3600:
        return _number(seconds / 3600) + " h"
    if seconds >= 60:
        return _number(seconds / 60, 1) + " min"
    return _number(seconds, 1) + " s"


def _hours(value):
    return _number(value) + " h" if value is not None else "—"


def _usd(value):
    return _number(value) + " USD" if value is not None else "—"


def _account_card(provider, account, gpu_hours, show_account):
    name, theme = PROVIDERS[provider]
    consumed = remaining = total = None
    estimated = provider in ("google-colab", "modal")
    suffix = "NVIDIA T4" if provider != "kaggle" else "GPU"
    if show_account and account:
        suffix += f" · {account.account[:8]}"
    time_used = _duration(gpu_hours * 3600 if gpu_hours is not None else None)
    if provider == "google-colab" and account and account.local_hours_budget:
        budget = account.local_hours_budget
        total, remaining = budget.limit_hours, budget.estimated_remaining_hours
        consumed = budget.accounted_hours
        metrics = [
            ("Consumido do orçamento", _hours(consumed)),
            ("Tempo de GPU · 7 dias", time_used),
        ]
        if budget.reserved_hours:
            metrics.append(("Reservado", _hours(budget.reserved_hours)))
        basis = f"{_hours(total)} por 7 dias · limite local"
        display = _hours(remaining)
    elif (
        provider == "modal"
        and account
        and account.status == "observed"
        and account.estimated_remaining_credit_usd is not None
    ):
        total = (
            account.usage_limit_cents / 100
            if account.usage_limit_cents is not None
            else 30
        )
        remaining = account.estimated_remaining_credit_usd
        consumed = (
            account.usage_cents / 100 if account.usage_cents is not None else None
        )
        metrics = [
            ("Crédito estimado", _usd(remaining)),
            ("Tempo de GPU · 7 dias", time_used),
        ]
        if account.remaining_credit_cents is not None:
            metrics.append(
                (
                    "Crédito para novas reservas",
                    _usd(account.remaining_credit_cents / 100),
                )
            )
        if consumed is not None:
            metrics.append(("Consumo na última leitura", _usd(consumed)))
        basis = f"{_usd(total)} no ciclo · horas equivalentes na T4"
        display = _hours(account.estimated_remaining_gpu_hours)
    elif provider == "kaggle" and account:
        gpu = next((row for row in account.quota if row.scope == "gpu-weekly"), None)
        if gpu:
            total, consumed, remaining = (
                gpu.limit_hours,
                gpu.used_hours,
                gpu.remaining_hours,
            )
        metrics = [
            ("Consumo oficial", _hours(consumed)),
            ("Tempo de GPU · 7 dias", time_used),
        ]
        basis = "Quota semanal comunicada pelo Kaggle"
        display = _hours(remaining)
    else:
        metrics = [("Tempo de GPU · 7 dias", time_used)]
        basis = "Ainda não há saldo disponível para consulta"
        display = "—"

    if account:
        if account.observed_at:
            metrics.append(
                (
                    "Última leitura",
                    account.observed_at.astimezone().strftime("%d/%m %H:%M"),
                )
            )
        if account.status == "stale":
            metrics.append(("Estado da leitura", "Expirada"))
        elif account.observation_reason == "account-observation-missing":
            metrics.append(("Estado da leitura", "Por verificar"))
        elif account.status == "unavailable":
            metrics.append(("Estado da leitura", "Indisponível para admissão"))
        if provider == "google-colab":
            eligibility = {True: "Elegível", False: "Indisponível", None: "Por confirmar"}
            metrics.append(("T4", eligibility[account.eligible_t4]))

    known = remaining is not None and total is not None
    used = max(0, min(100, 100 * (1 - remaining / total))) if known and total else 0
    legend = (
        "Livre · estimativa"
        if known and estimated
        else "Livre · oficial"
        if known
        else "Saldo desconhecido"
    )
    details = "".join(
        f'<div class="metric"><span>{escape(label)}</span><b>{escape(value)}</b></div>'
        for label, value in metrics
    )
    return (
        f'<article class="card {theme}{" unknown" if not known else ""}">'
        f'<div class="card-heading"><span class="mark" aria-hidden="true"></span>'
        f"<div><h3>{name}</h3><small>{escape(suffix)}</small></div></div>"
        f'<div class="ring" style="--used:{used:.2f}%"><div class="ring-core">'
        f"<strong>{escape(display)}</strong><small>{legend}</small></div></div>"
        f'<div class="metrics">{details}</div><p class="basis">{escape(basis)}</p></article>'
    )


def _status(ledger, receipt):
    if unresolved(receipt):
        if receipt.state != "final" and worker_active(
            ledger, f"dispatch-{receipt.attempt_id}"
        ):
            return "Em curso", ""
        return "Por reconciliar", "warn"
    if receipt.outcome == "completed":
        return "Concluída", "done"
    if receipt.outcome in ("interrupted", "cancelled", "timeout"):
        return "Interrompida", "warn"
    if receipt.outcome == "refused":
        return "Recusada", "warn"
    if receipt.state == "final":
        return "Falhou", "failed"
    if worker_active(ledger, f"dispatch-{receipt.attempt_id}"):
        return "Em curso", ""
    return "Por retomar", "warn"


def _task(ledger, receipt):
    target = scope(receipt)
    provider = (
        PROVIDERS.get(target.provider_id, (target.provider_id, ""))[0]
        if target
        else "—"
    )
    hardware = "NVIDIA T4" if target and target.resource_id == "nvidia-t4" else ""
    task = TASK_NAMES.get(
        receipt.workload.workload_class,
        receipt.workload.capability.replace("-", " ").capitalize(),
    )
    elapsed = (
        (receipt.released_at - receipt.assigned_at).total_seconds()
        if receipt.released_at and receipt.assigned_at
        else None
    )
    status, tone = _status(ledger, receipt)
    when = receipt.created_at.astimezone()
    gpu = f"<div><small>{hardware}</small></div>" if hardware else ""
    return (
        f'<tr role="row"><td role="cell"><div class="task-name">{escape(task)}</div><details class="task-id">'
        f"<summary>{escape(receipt.request_id[:8])}</summary>{escape(receipt.request_id)}</details></td>"
        f'<td role="cell" class="task-provider">{escape(provider)}{gpu}</td>'
        f'<td role="cell" class="task-start"><time datetime="{when.isoformat()}">{when:%d/%m às %H:%M}</time></td>'
        f'<td role="cell" class="task-duration">{_duration(elapsed)}</td>'
        f'<td role="cell"><span class="status {tone}">{status}</span></td></tr>'
    )


def render(ledger, params):
    if params.keys() - {"page"}:
        raise ValueError("Invalid dashboard filter")
    page = int(params.get("page", "1"))
    if page < 1:
        raise ValueError("Invalid page")
    now = utcnow()
    rows, truncated = ledger.read(
        now - timedelta(days=TASK_DAYS), now, {"source": "provider-pilot"}
    )
    cards = []
    pending = []
    for provider in PROVIDERS:
        state = usage(ledger, provider, 7)
        if state.unconfirmed_release_jobs:
            name, _ = PROVIDERS[provider]
            pending.append(f"{name}: {len(state.unconfirmed_release_jobs)}")
        if provider == "kaggle" and not state.accounts:
            continue
        account_rows = state.accounts or (None,)
        for account in account_rows:
            gpu = state.confirmed_lease_hours
            if account is not None:
                provider_rows, usage_truncated = ledger.read(
                    state.since,
                    state.as_of,
                    {
                        "source": "provider-pilot",
                        "provider": provider,
                        "account": account.account,
                        "resource": "nvidia-t4",
                    },
                )
                gpu = (
                    None
                    if usage_truncated
                    else observed_t4_usage(provider_rows, state.since, state.as_of)[
                        "observed_provider_t4_hours"
                    ]
                )
            cards.append(_account_card(provider, account, gpu, len(account_rows) > 1))

    release_notice = (
        '<p class="empty" role="status">Libertações por confirmar · '
        + escape(" · ".join(pending))
        + "</p>"
        if pending
        else ""
    )
    page_count = max(1, ceil(len(rows) / PAGE_SIZE))
    if page > page_count:
        raise ValueError("Invalid page")
    chunk = rows[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]
    if chunk:
        body = (
            '<div class="scroll"><table role="table"><thead role="rowgroup"><tr role="row">'
            '<th scope="col">Tarefa</th><th scope="col">Fornecedor</th><th scope="col">Lançada</th>'
            '<th scope="col">Tempo de GPU</th><th scope="col">Estado</th></tr></thead><tbody role="rowgroup">'
            + "".join(_task(ledger, row) for row in chunk)
            + "</tbody></table></div>"
        )
    else:
        body = '<p class="empty">Ainda não há tarefas neste período.</p>'
    if page_count > 1:
        previous = (
            f'<a href="/?page={page - 1}">Anterior</a>' if page > 1 else "<span></span>"
        )
        following = (
            f'<a href="/?page={page + 1}">Seguinte</a>'
            if page < page_count
            else "<span></span>"
        )
        body += f'<nav class="pages" aria-label="Páginas de tarefas">{previous}<small>{page} / {page_count}</small>{following}</nav>'
    if truncated:
        body += '<p class="empty">A lista foi limitada aos registos mais recentes.</p>'
    return f"""<!doctype html>
<html lang="pt-PT"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Utilização de GPUs · HPC</title><style>{STYLE}</style></head>
<body><main><header><div><h1>Utilização de GPUs</h1><p class="muted">HPC · {now.astimezone():%d/%m às %H:%M}</p></div>
<a class="refresh" href="/?page={page}">Atualizar</a></header>
{release_notice}
<section class="providers" aria-label="Saldo por fornecedor">{"".join(cards)}</section>
<section class="tasks" aria-labelledby="tasks"><div class="tasks-heading"><h2 id="tasks">Tarefas lançadas</h2>
<small>Últimos {TASK_DAYS} dias</small></div>{body}</section></main></body></html>"""
