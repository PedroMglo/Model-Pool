"""Rebuild a local content-addressed ledger from published, aggregate evidence."""

import argparse
import json
import statistics
from pathlib import Path

from additional_records import (
    api_search,
    archive_budget,
    article_candidates,
    article_context,
    audited_tables,
    bilingual_questions,
    bitext_alignment,
    brazil_speech,
    bulletin,
    catalogue_transfer,
    centered_lines,
    channel_transfer,
    clinc_support,
    code_retrieval,
    conditioned_ranges,
    coraa_speech,
    critical_selection,
    crossner,
    density_alignment,
    detection,
    development_payments,
    document_availability,
    duplicate_questions,
    encoders,
    energy_transfer,
    european_forecasts,
    example_search,
    faquad_retrieval,
    gift,
    gift_gaps,
    global_retrieval,
    household_transfer,
    image_index,
    image_ties,
    intent_examples,
    invoice_examples,
    localization,
    m4,
    manifest_audit,
    manual_blocks,
    massive_intent,
    mgab,
    missing_support,
    mobility,
    monthly_forecasts,
    no_match_replay,
    ocw_lecture,
    olm,
    open_boxes,
    open_images,
    overlap,
    package_reviews,
    passage_confirmation,
    passage_routes,
    portuguese_entities,
    pt_similarity,
    rankings,
    report_audit,
    science_retrieval,
    scifact,
    seasonal_pairs,
    service_requests,
    spatial,
    speech,
    spoken_requests,
    subject_alignment,
    support_retrieval,
    symbol_inventory,
    timed_speech,
    timeline,
    title_indexes,
    title_retrieval,
    tourism,
    unit_alignment,
    validation_entities,
    yearbook,
    yearbook_transfer,
)
from ami_center_records import records as ami_center_records
from anchor_records import records as anchor_records
from api_pair_records import records as api_pair_records
from audio_records import records as audio_records
from av_records import records as av_records
from balance_records import records as balance_records
from catalog_records import records as catalog_records
from check import HERE, LOCK, digest, require, verify
from claim_records import records as claim_records
from desk_help_records import records as desk_help_records
from document_ask_records import records as document_ask_records
from gaming_records import records as gaming_records
from intent_records import records as intent_records
from interface_records import records as interface_records
from line_records import records as line_records
from link_records import records as link_records
from math_records import records as math_records
from meter_records import records as meter_records
from minds_audio_records import records as minds_audio_records
from nano_records import records as nano_records
from natural_records import records as natural_records
from nlu_records import records as nlu_records
from orphan_records import records as orphan_records
from page_scope_records import records as page_scope_records
from parameter_records import records as parameter_records
from pcm_records import records as pcm_records
from python_records import records as python_records
from registry_records import records as registry_records
from revision_records import records as revision_records
from schema_records import records as schema_records
from shortlist_records import records as shortlist_records
from snips_records import records as snips_records
from support_records import records as support_records
from topic_records import records as topic_records
from transcript_records import records as transcript_records
from typography_records import records as typography_records
from zone_records import records as zone_records

from model_pool_mcp.qualification import (
    Budget,
    Decisions,
    Experiment,
    Resources,
    Scope,
    read_record,
    seal,
)

RESULTS = HERE / "results"
LOCAL = HERE.parent / "artifacts/benchmarks/experiments"
INDEX = RESULTS / "ledger.json"


def read(path):
    return json.loads(path.read_text())


def record(
    path,
    receipt,
    scope,
    name,
    metric,
    score,
    *,
    cases=None,
    resources=None,
    decisions=None,
):
    require(receipt["lock"] == LOCK, "Different protocol")
    return Experiment(
        scope=scope,
        engine=receipt["engine"],
        evaluator=receipt["evaluator"],
        evidence=digest(path),
        configuration=name,
        configuration_sha256=seal([receipt["engine"], receipt["evaluator"], name]),
        metric=metric,
        direction="max",
        score=score,
        cases=cases if cases is not None else scope.eligible,
        resources=resources,
        decisions=decisions,
    )


def population(
    origin,
    split,
    dataset,
    partition,
    domain,
    difficulty,
    capability,
    universe,
    eligible,
    channel,
    budget=None,
    risk="standard",
):
    return Scope(
        protocol=LOCK,
        origin=origin,
        split=split,
        dataset=dataset,
        partition=partition,
        domain=domain,
        difficulty=difficulty,
        capability=capability,
        universe=universe,
        eligible=eligible,
        channel=channel,
        budget=budget,
        risk=risk,
        hardware=None,
        language="und",
    )


def electricity():
    path = RESULTS / "quantitative.json"
    data = read(path)
    inventory = HERE / "uci-files.json"
    files = read(inventory)
    for split in ("dev", "evaluation"):
        row = data[split]
        receipt = row["receipt"]
        require(receipt["inventory"] == digest(inventory), "Q01 inventory")
        for key in ("summary", "stdio_first_origin"):
            stdio = key == "stdio_first_origin"
            scope = population(
                "uci-electricity",
                split,
                files["sha256"],
                seal(
                    [
                        files["splits"][split],
                        key,
                        sorted(row["excluded_no_calibration"]),
                    ]
                ),
                "electricity",
                "2-4",
                "capacity_plan",
                row["clients"] * 1460,
                row["origins"],
                "analyze" if stdio else "component",
                Budget(seconds=30, mib=1024, steps=4, threads=1) if stdio else None,
            )
            for name, result in row[key].items():
                resources = (
                    Resources(
                        **{k: result[k] for k in ("p50_ms", "p95_ms", "max_rss_kib")}
                    )
                    if stdio
                    else None
                )
                yield record(
                    path,
                    receipt,
                    scope,
                    name,
                    "alert_f1",
                    result["f1"],
                    cases=row["eligible"] if stdio else row["origins"],
                    resources=resources,
                )


def rolling():
    path = RESULTS / "q01-rolling.json"
    data = read(path)
    inventory = HERE / "uci-files.json"
    files = read(inventory)
    receipt = data["receipt"]
    require(receipt["inventory"] == digest(inventory), "Q01 replay inventory")
    for split in ("dev", "evaluation"):
        row = data[split]
        scope = population(
            "uci-electricity",
            "replay",
            files["sha256"],
            seal([files["splits"][split], sorted(row["excluded_no_calibration"])]),
            "electricity",
            "2-4",
            "capacity_plan",
            row["clients"] * 1460,
            row["origins"],
            "component",
        )
        for field in ("point", "upper"):
            for name, result in row[field].items():
                yield record(
                    path, receipt, scope, name, field + "_alert_f1", result["f1"]
                )


def telemetry():
    path = RESULTS / "q02-online.json"
    data = read(path)
    inventory = HERE / "nab-files.json"
    files = read(inventory)
    receipt = data["receipt"]
    require(receipt["inventory"] == digest(inventory), "Q02 inventory")
    for split, scores in data["summary"].items():
        sources = {k: v for k, v in files.items() if v["split"] == split}
        n = sum(v["count"] for v in sources.values())
        for name, result in scores.items():
            direct = name == "online"
            scope = population(
                "nab",
                split,
                digest(inventory),
                seal(sources),
                "telemetry",
                "2-4",
                "anomalies",
                n,
                n - 288 * len(sources),
                "analyze"
                if direct
                else "reference"
                if name in ("tukey", "mad")
                else "component",
                Budget(seconds=30, mib=1024, steps=1, threads=1) if direct else None,
            )
            yield record(path, receipt, scope, name, "event_f1", result["f1"])


def selection():
    path = RESULTS / "q07-selection.json"
    data = read(path)
    receipt, result = data["receipt"], data["summary"]
    n = result["cases"]
    for stdio in (False, True):
        sample = [g["stdio"] for g in data["groups"].values()]
        scope = population(
            "kplib",
            "replay",
            receipt["inventory"],
            seal([receipt["inventory"], [r["id"] for r in sample] if stdio else "all"]),
            "knapsack",
            "1-3",
            "optimize_selection",
            n + sum(data["excluded"].values()),
            n,
            "analyze" if stdio else "component",
            Budget(seconds=30, mib=2048, threads=1, steps=2) if stdio else None,
            "critical",
        )
        if stdio:
            accepted = sum(r["status"] == "ok" for r in sample)
            runs = [r["execution"] for r in sample]
            times = [r["elapsed_ms"] for r in runs]
            yield record(
                path,
                receipt,
                scope,
                "solver_dp",
                "verified_optimum",
                accepted / len(sample),
                cases=len(sample),
                decisions=Decisions(
                    accepted=accepted,
                    correct=accepted,
                    verified=accepted,
                    failures=len(sample) - accepted,
                    deterministic_model_calls=sum(r["models_loaded"] for r in runs),
                    exact_generation=sum(r["generative_calls"] for r in runs),
                ),
                resources=Resources(
                    p50_ms=statistics.median(times),
                    p95_ms=statistics.quantiles(times, n=100, method="inclusive")[94],
                    total_ms=sum(times),
                    max_rss_kib=max(r["peak_tree_rss_kib"] for r in runs),
                ),
            )
        else:
            for name, key in (("greedy", "greedy_exact"), ("solver_dp", "verified")):
                verified = result["verified"]
                yield record(
                    path,
                    receipt,
                    scope,
                    name,
                    "verified_optimum",
                    result[key] / n,
                    decisions=Decisions(
                        accepted=verified,
                        correct=verified,
                        verified=verified,
                        failures=n - verified,
                    )
                    if name == "solver_dp"
                    else None,
                )


def build():
    verify()
    rows = [*electricity(), *rolling(), *telemetry(), *selection()]
    if (RESULTS / "zone-lineproof.json").is_file():
        rows.extend(zone_records())
    if (RESULTS / "revision-check.json").is_file():
        rows.extend(revision_records())
    if (RESULTS / "python-review.json").is_file():
        rows.extend(python_records())
    if (RESULTS / "catalog-equationcheck.json").is_file():
        rows.extend(catalog_records())
    if (RESULTS / "interface-pack.json").is_file():
        rows.extend(interface_records())
    if (RESULTS / "page-pagelimits.json").is_file():
        rows.extend(page_scope_records())
    if (RESULTS / "typography.json").is_file():
        rows.extend(typography_records())
    if (RESULTS / "q01-household.json").is_file():
        rows.extend(household_transfer())
    if (RESULTS / "q01-appliances.json").is_file():
        rows.extend(household_transfer(appliances=True))
    if (RESULTS / "extra-glue-pt.json").is_file():
        rows.extend(pt_similarity())
    if (RESULTS / "bitext.json").is_file():
        rows.extend(bitext_alignment())
    if (RESULTS / "eac.json").is_file():
        rows.extend(bitext_alignment(eac=True))
    for name in ("wheel-inventory", "airport"):
        if (RESULTS / f"{name}.json").is_file():
            rows.extend(audited_tables(name))
    if (RESULTS / "timeline-cycles.json").is_file():
        rows.extend(timeline())
    if (RESULTS / "symbols.json").is_file():
        rows.extend(symbol_inventory())
    if (RESULTS / "ocw.json").is_file():
        rows.extend(ocw_lecture())
    if (RESULTS / "massive.json").is_file():
        rows.extend(massive_intent())
    if (RESULTS / "route-intentroute.json").is_file():
        rows.extend(intent_records())
    if (RESULTS / "claim-claimscope.json").is_file():
        rows.extend(claim_records())
    if (RESULTS / "desk-help.json").is_file():
        rows.extend(desk_help_records())
    if (RESULTS / "line-lookup.json").is_file():
        rows.extend(line_records())
    if (RESULTS / "ami-center.json").is_file():
        rows.extend(ami_center_records())
    if (RESULTS / "shortlist.json").is_file():
        rows.extend(shortlist_records())
    if (RESULTS / "intent-examples.json").is_file():
        rows.extend(intent_examples())
    if (RESULTS / "localization.json").is_file():
        rows.extend(localization())
    if (RESULTS / "cascade.json").is_file():
        rows.extend(localization(cascade=True))
    if (RESULTS / "energy-transfer.json").is_file():
        rows.extend(energy_transfer())
    if (RESULTS / "mobility.json").is_file():
        rows.extend(mobility())
    if (RESULTS / "bulletin.json").is_file():
        rows.extend(bulletin())
    if (RESULTS / "yearbook.json").is_file():
        rows.extend(yearbook())
    if (RESULTS / "yearbook-transfer.json").is_file():
        rows.extend(yearbook_transfer())
    if (RESULTS / "spatial.json").is_file():
        rows.extend(spatial())
    if (RESULTS / "report-audit.json").is_file():
        rows.extend(report_audit())
    if (RESULTS / "manifest-audit.json").is_file():
        rows.extend(manifest_audit())
    if (RESULTS / "invoice.json").is_file():
        rows.extend(invoice_examples())
    if (RESULTS / "image-index.json").is_file():
        rows.extend(image_index())
    if (RESULTS / "image-ties.json").is_file():
        rows.extend(image_ties())
    if (RESULTS / "open-image.json").is_file():
        rows.extend(open_images())
    if (RESULTS / "open-boxes.json").is_file():
        rows.extend(open_boxes())
    if (RESULTS / "no-match.json").is_file():
        rows.extend(no_match_replay())
    if (RESULTS / "api-search.json").is_file():
        rows.extend(api_search())
    if (RESULTS / "archive-budget.json").is_file():
        rows.extend(archive_budget())
    if (RESULTS / "assignment.json").is_file():
        rows.extend(localization(assignment=True))
        rows.extend(localization(assignment=True, stress=True))
    if (RESULTS / "link-cost.json").is_file():
        rows.extend(localization(assignment=True, priced=True))
        rows.extend(localization(assignment=True, priced=True, stress=True))
    for study in ("adaptive", "distractors"):
        if (RESULTS / f"{study}.json").is_file():
            for stress in (False, True):
                rows.extend(
                    localization(
                        assignment=True,
                        priced=True,
                        adaptive=True,
                        stress=stress,
                        distractors=study == "distractors",
                    )
                )
    if (RESULTS / "overlap.json").is_file():
        rows.extend(overlap())
        rows.extend(overlap(disjoint=True))
    if (RESULTS / "certainty.json").is_file():
        rows.extend(overlap(margin=True))
        rows.extend(overlap(margin=True, disjoint=True))
    if (RESULTS / "belebele.json").is_file():
        rows.extend(bilingual_questions())
    if (RESULTS / "manual.json").is_file():
        rows.extend(manual_blocks())
    for variant in ("channels", "transfer", "motion", "ltdb", "mitdb", "svdb"):
        if (RESULTS / f"q03-{variant}.json").is_file():
            rows.extend(channel_transfer(variant))
    if (RESULTS / "q03-mgab.json").is_file():
        rows.extend(mgab())
    for frequency in ("weekly", "daily", "yearly", "quarterly", "monthly"):
        if (RESULTS / f"q04-{frequency}.json").is_file():
            rows.extend(m4(frequency))
    for batch in ("single", "grouped", "weather", "replication"):
        if (RESULTS / f"q05-{batch}.json").is_file():
            rows.extend(gift(batch))
    for arm in ("read_page", "ocr", "analyze_document"):
        if (RESULTS / f"d01-{arm.replace('_', '-')}.json").is_file():
            rows.extend(olm(arm))
    if (RESULTS / "q05-gaps.json").is_file():
        rows.extend(gift_gaps())
    if (RESULTS / "m01-falar.json").is_file():
        rows.extend(speech())
    if (RESULTS / "m01-coraa.json").is_file():
        rows.extend(coraa_speech())
    if (RESULTS / "speech-brazil.json").is_file():
        rows.extend(brazil_speech())
    if (RESULTS / "squad-context.json").is_file():
        rows.extend(article_context())
    if (RESULTS / "article-cap.json").is_file():
        rows.extend(article_candidates())
    rows.extend(document_availability())
    rows.extend(rankings())
    rows.extend(code_retrieval())
    if (RESULTS / "m05-asr.json").is_file():
        rows.extend(timed_speech())
    if (RESULTS / "q07-stdio.json").is_file():
        rows.extend(critical_selection())
    if (RESULTS / "q07-package-review.json").is_file():
        rows.extend(package_reviews())
    if (RESULTS / "q07-image-review.json").is_file():
        from additional_records import image_reviews

        rows.extend(image_reviews())
    if (RESULTS / "horizon.json").is_file():
        rows.extend(monthly_forecasts())
    if (RESULTS / "duo.json").is_file():
        rows.extend(seasonal_pairs())
    if (RESULTS / "climate.json").is_file():
        rows.extend(seasonal_pairs("climate"))
    if (RESULTS / "tourism.json").is_file():
        rows.extend(tourism())
    for study in ("history", "history-long"):
        if (RESULTS / f"{study}.json").is_file():
            rows.extend(subject_alignment(study))
    if (RESULTS / "units.json").is_file():
        rows.extend(unit_alignment())
    if (RESULTS / "scale.json").is_file():
        rows.extend(unit_alignment("scale"))
    if (RESULTS / "commerce.json").is_file():
        rows.extend(catalogue_transfer())
    if (RESULTS / "density.json").is_file():
        rows.extend(density_alignment())
    if (RESULTS / "dense.json").is_file():
        rows.extend(centered_lines())
    if (RESULTS / "choice-transfer.json").is_file():
        from choice_records import records

        rows.extend(records())
    if (RESULTS / "audited-pairs.json").is_file():
        from audited_records import records as audited_pairs

        rows.extend(audited_pairs())
    if (RESULTS / "priced-pairs.json").is_file():
        from priced_records import records as priced_pairs

        rows.extend(priced_pairs())
    if (RESULTS / "center-transfer.json").is_file():
        from center_records import records as center_transfer

        rows.extend(center_transfer())
    if (RESULTS / "eu26.json").is_file():
        rows.extend(european_forecasts())
    if (RESULTS / "m02-detect.json").is_file():
        rows.extend(detection())
    rows.extend(development_payments())
    if (RESULTS / "c03-context.json").is_file():
        rows.extend(conditioned_ranges())
    if (RESULTS / "r02-crossner.json").is_file():
        rows.extend(crossner())
    if (RESULTS / "entity-validation.json").is_file():
        rows.extend(validation_entities())
    if (RESULTS / "multinerd-pt.json").is_file():
        rows.extend(portuguese_entities())
    if (RESULTS / "passage.json").is_file():
        rows.extend(passage_routes())
    if (RESULTS / "peer-passages.json").is_file():
        rows.extend(passage_confirmation())
    if (RESULTS / "faquad.json").is_file():
        rows.extend(faquad_retrieval())
    if (RESULTS / "title-retrieval.json").is_file():
        rows.extend(title_retrieval())
    if (RESULTS / "support.json").is_file():
        rows.extend(support_retrieval())
    if (RESULTS / "global.json").is_file():
        rows.extend(global_retrieval())
    if (RESULTS / "sciq.json").is_file():
        rows.extend(science_retrieval())
    if (RESULTS / "cqa.json").is_file():
        rows.extend(duplicate_questions())
    if (RESULTS / "title-index.json").is_file():
        rows.extend(title_indexes())
    if (RESULTS / "math-titles.json").is_file():
        rows.extend(math_records())
    if (RESULTS / "gaming-titles.json").is_file():
        rows.extend(gaming_records())
    if (RESULTS / "nanoquora.json").is_file():
        rows.extend(nano_records())
    if (RESULTS / "audio-info.json").is_file():
        rows.extend(audio_records())
    if (RESULTS / "api-pair.json").is_file():
        rows.extend(api_pair_records())
    if (RESULTS / "orphan.json").is_file():
        rows.extend(orphan_records())
    if (RESULTS / "link-policy.json").is_file():
        rows.extend(link_records())
    if (RESULTS / "meter-replay.json").is_file():
        rows.extend(meter_records())
    if (RESULTS / "header-replay.json").is_file():
        rows.extend(document_ask_records())
    if (RESULTS / "visual-pair.json").is_file():
        rows.extend(av_records())
    if (RESULTS / "parameter.json").is_file():
        rows.extend(parameter_records())
    if (RESULTS / "schema-replay.json").is_file():
        rows.extend(schema_records())
    if (RESULTS / "ner-replay.json").is_file() or (
        RESULTS / "line-replay.json"
    ).is_file():
        rows.extend(natural_records())
    if (RESULTS / "banking.json").is_file():
        rows.extend(example_search())
    if (RESULTS / "banking-missing.json").is_file():
        rows.extend(missing_support())
    if (RESULTS / "clinc.json").is_file():
        rows.extend(clinc_support())
    if (RESULTS / "minds.json").is_file():
        rows.extend(spoken_requests())
    if (RESULTS / "hint.json").is_file():
        rows.extend(service_requests())
    if (RESULTS / "snips.json").is_file():
        rows.extend(snips_records())
    if (RESULTS / "support-transfer.json").is_file():
        rows.extend(support_records())
    if (RESULTS / "nlu-review.json").is_file():
        rows.extend(nlu_records())
    if (RESULTS / "transcript-review.json").is_file():
        rows.extend(transcript_records())
    if (RESULTS / "minds-audio.json").is_file():
        rows.extend(minds_audio_records())
    if (RESULTS / "pcm-queue.json").is_file():
        rows.extend(pcm_records())
    if (RESULTS / "balance-repeat.json").is_file():
        rows.extend(balance_records())
    if (RESULTS / "registry-rate.json").is_file():
        rows.extend(registry_records())
    if (RESULTS / "topic-review.json").is_file():
        rows.extend(topic_records())
    if (RESULTS / "anchor-pairs.json").is_file():
        rows.extend(anchor_records())
    if (RESULTS / "r03-encoders.json").is_file():
        rows.extend(encoders())
    for verification, filename in (
        (False, "r03-retrieval.json"),
        (True, "r03-claims.json"),
    ):
        if (RESULTS / filename).is_file():
            rows.extend(scifact(verification))
    require(len({r.key for r in rows}) == len(rows), "Duplicate experiment")
    return sorted(rows, key=lambda row: row.key)


def check_record(path, row):
    try:
        key = read_record(path).key
    except (ValueError, OSError):
        raise ValueError("Modified evidence") from None
    require(key == row.key, "Modified evidence")


def store(rows, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for row in rows:
        path = folder / f"{row.key}.json"
        try:
            with path.open("x") as stream:
                stream.write(row.model_dump_json(indent=2) + "\n")
        except FileExistsError:
            check_record(path, row)


def index(rows):
    return {
        "protocol": LOCK,
        "importer": digest(Path(__file__)),
        "adapters": digest(HERE / "additional_records.py"),
        "choice_adapter": digest(HERE / "choice_records.py"),
        "audited_pairs_adapter": digest(HERE / "audited_records.py"),
        "priced_pairs_adapter": digest(HERE / "priced_records.py"),
        "center_transfer_adapter": digest(HERE / "center_records.py"),
        "snips_adapter": digest(HERE / "snips_records.py"),
        "support_adapter": digest(HERE / "support_records.py"),
        "intent_adapter": digest(HERE / "intent_records.py"),
        "claim_adapter": digest(HERE / "claim_records.py"),
        "desk_help_adapter": digest(HERE / "desk_help_records.py"),
        "line_adapter": digest(HERE / "line_records.py"),
        "ami_center_adapter": digest(HERE / "ami_center_records.py"),
        "shortlist_adapter": digest(HERE / "shortlist_records.py"),
        "math_titles_adapter": digest(HERE / "math_records.py"),
        "gaming_titles_adapter": digest(HERE / "gaming_records.py"),
        "nano_retrieval_adapter": digest(HERE / "nano_records.py"),
        "audio_adapter": digest(HERE / "audio_records.py"),
        "api_pair_adapter": digest(HERE / "api_pair_records.py"),
        "orphan_adapter": digest(HERE / "orphan_records.py"),
        "link_policy_adapter": digest(HERE / "link_records.py"),
        "meter_adapter": digest(HERE / "meter_records.py"),
        "document_ask_adapter": digest(HERE / "document_ask_records.py"),
        "av_adapter": digest(HERE / "av_records.py"),
        "parameter_adapter": digest(HERE / "parameter_records.py"),
        "schema_adapter": digest(HERE / "schema_records.py"),
        "natural_adapter": digest(HERE / "natural_records.py"),
        "revision_adapter": digest(HERE / "revision_records.py"),
        "python_adapter": digest(HERE / "python_records.py"),
        "catalog_adapter": digest(HERE / "catalog_records.py"),
        "interface_adapter": digest(HERE / "interface_records.py"),
        "page_scope_adapter": digest(HERE / "page_scope_records.py"),
        "typography_adapter": digest(HERE / "typography_records.py"),
        "nlu_adapter": digest(HERE / "nlu_records.py"),
        "transcript_adapter": digest(HERE / "transcript_records.py"),
        "minds_audio_adapter": digest(HERE / "minds_audio_records.py"),
        "pcm_adapter": digest(HERE / "pcm_records.py"),
        "balance_adapter": digest(HERE / "balance_records.py"),
        "registry_adapter": digest(HERE / "registry_records.py"),
        "topic_adapter": digest(HERE / "topic_records.py"),
        "anchor_adapter": digest(HERE / "anchor_records.py"),
        "records": [r.key for r in rows],
        "by_channel": {
            c: sum(r.scope.channel == c for r in rows)
            for c in sorted({r.scope.channel for r in rows})
        },
        "without_blockers": sum(not r.blockers() for r in rows),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    parser.add_argument(
        "--directory", type=Path, help="Local aggregate record directory"
    )
    args = parser.parse_args()
    rows = build()
    result = index(rows)
    if args.check:
        require(read(INDEX) == result, "Ledger changed")
        for row in rows:
            path = (args.directory or LOCAL) / f"{row.key}.json"
            if args.directory or path.exists():
                check_record(path, row)
    else:
        store(rows, args.directory or LOCAL)
    print(json.dumps(result, indent=2))
