"""Check the README against the installed package and a real local stdio session."""

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from check import HERE, call, require, server

from model_pool_mcp import __version__
from model_pool_mcp.provision import PROFILES, expand
from model_pool_mcp.references import grant, revoke

ROOT = HERE.parent
README = ROOT / "README.md"
GUIDE = ROOT / "docs/capacidades.md"
CAPACITY = ROOT / "examples/extended/capacity.json"
RECIPES = ROOT / "examples/requests.md"


def rows(text, first_column):
    table = text.split(f"| {first_column} |", 1)
    require(len(table) == 2, f"Missing README table: {first_column}")
    for line in table[1].splitlines()[2:]:
        if not line.startswith("|"):
            break
        yield [cell.strip() for cell in line.strip("|").split("|")]


def compare(text, discovery, tools):
    contracts = discovery["contracts"]
    families = discovery["families"]
    seen = set()
    for family, name, inputs, description in rows(text, "Family"):
        name = name.strip("`")
        require(name not in seen and name in contracts, f"Duplicate or unknown: {name}")
        seen.add(name)
        contract = contracts[name]
        require(
            family == contract["family"] and name in families[family],
            f"Wrong family for {name}",
        )
        require(
            inputs == ", ".join(f"`{key}`" for key in contract["inputs"]),
            f"Check primary inputs for {name}",
        )
        require(description, f"Missing description for {name}")
    require(
        seen == set(contracts), f"Missing operations: {sorted(set(contracts) - seen)}"
    )
    listed = [name.strip("`") for name, usage in rows(text, "MCP tool") if usage]
    require(sorted(listed) == sorted(tools), "README differs from tools/list")
    require(
        f"**Experimental {__version__}**" in text
        and f"{len(contracts)} operations in {len(families)} families" in text
        and f"{len(tools)} MCP tools" in text
        and f"{len(expand(['full']))} default artifacts" in text,
        "Update README version or catalogue totals",
    )
    profiles = [
        name.strip("`")
        for name, usage in rows(text, "Profile or extra")
        if name.startswith("`") and usage
    ]
    require(sorted(profiles) == sorted([*PROFILES, "full"]), "Installation profiles")
    guide = GUIDE.read_text()
    require(
        "](examples/requests.md#" in text and "](../examples/requests.md)" in guide,
        "Link the request guide",
    )
    check_guide(guide, contracts, families)
    check_audits(text, guide, contracts)
    check_links(text, README)
    check_links(guide, GUIDE)


def check_guide(text, contracts, families):
    labels = re.findall(r"^- \*\*[^\n]+?\*\* \(([^)]+)\)", text, re.MULTILINE)
    names = [name for group in labels for name in re.findall(r"`([a-z_]+)`", group)]
    require(
        sorted(names) == sorted(contracts)
        and f"motor de desenvolvimento {__version__} · {len(contracts)} operações em {len(families)} famílias"
        in text,
        "Portuguese guide differs from the installed catalogue",
    )


def check_audits(text, guide, contracts):
    readiness = (HERE / "readiness.md").read_text()
    seen = set()
    paired = 0
    for label, sources in rows(readiness, "Operação"):
        name = label.strip("`")
        require(name in contracts and name not in seen, "Unexpected audit row")
        seen.add(name)
        paired += len({s.strip() for s in sources.split(",") if s.strip()}) >= 2
    require(
        f"Operações com duas ou mais origens · {paired}**" in readiness
        and f" {paired} of {len(contracts)} operations passed individual audits" in text
        and f" {paired} das {len(contracts)} operações passaram auditorias individuais"
        in guide,
        "Bilingual audit coverage differs from readiness",
    )


def check_links(text, document):
    for link in re.findall(r"\]\(([^)]+)\)", text):
        if "://" in link:
            continue
        file, _, fragment = link.partition("#")
        path = document.parent / file if file else document
        require(path.is_file(), f"Missing target in {document.name}: {file}")
        if fragment:
            headings = re.findall(r"^#+ (.+)$", path.read_text(), re.MULTILINE)
            slugs = {
                re.sub(r"[^\w -]", "", h.lower()).replace(" ", "-") for h in headings
            }
            require(fragment in slugs, f"Broken section in {document.name}: {link}")


def cli(command, *args, data=None):
    process = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", command, *args],
        cwd=ROOT,
        input=data,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    # Never include file grants or command-line arguments in diagnostics.
    require(process.returncode == 0, f"CLI failed: {command}")
    return json.loads(process.stdout)


def verify_run(response, status):
    require(response["status"] == status, f"Expected {status}")
    execution = response["execution"]
    require(
        execution["models_loaded"] == execution["generative_calls"] == 0, "Inference"
    )
    if status == "preview":
        require(not execution["steps"] and response["planning"]["graph"], "Preview")


def capacity_example(text):
    sample = CAPACITY.read_text()
    preview = cli("preview", data=sample)
    verify_run(preview, "preview")
    analysis = cli("analyze", data=sample)
    verify_run(analysis, "ok")
    result = analysis["result"]
    forecast = result["forecast"]["forecast"]
    excess = result["capacity_plan"]["exceeded_steps"]
    expected = ", ".join(f"{value:g}" for value in forecast)
    require(
        forecast
        and f"**{expected}**" in text
        and f"**{excess}**" in text
        and set(result) == set(json.loads(sample)["capabilities"])
        and set(analysis["result_evidence"]["forecast"])
        & set(analysis["result_evidence"]["capacity_plan"]),
        "Check forecast, capacity and shared evidence in the quick start",
    )


def check_plan(preview, plan, label):
    verify_run(preview, "preview")
    actual = [(n["capability"], n["condition"]) for n in preview["planning"]["graph"]]
    expected = []
    for step in plan.split():
        name, _, condition = step.partition(":")
        expected.append((name, condition or "required"))
    require(actual == expected, f"Unexpected plan for {label}: {actual}")


async def check_examples(session, text):
    # Keep expected plans independent of the requests, including fallback edges.
    plans = {
        "verify.json": "verify_claim",
        "compose.json": "verify_claim rerank",
        "extended/anomalies.json": "detect_anomalies",
        "extended/bayesian.json": "estimate_rate",
        "extended/critical-rate.json": "estimate_rate integer_binomial_tails",
        "extended/capacity-cost.json": "forecast capacity_plan",
        "extended/capacity.json": "stats anomalies forecast capacity_plan",
        "extended/claim-pairs.json": "verify_claim",
        "extended/code-embedding.json": "embed_code",
        "extended/code.json": "inspect_code",
        "extended/constraints.json": "check_constraints",
        "extended/contrast.json": "rerank verify_claim:distinct_with_lexical_anchor",
        "extended/decision.json": "optimize_selection",
        "extended/entities.json": "extract_entities",
        "extended/evidence.json": "rerank verify_claim verify_claim:uncertain_and_second_passage",
        "extended/forecast.json": "forecast",
        "extended/intent.json": "classify_intent",
        "extended/math.json": "solve_linear",
        "extended/online.json": "anomalies",
        "extended/phase-peak.json": "forecast capacity_plan",
        "extended/text-recount.json": "count character_scan literal substring_recount",
    }
    linked = set(re.findall(r"\]\(examples/([^)]+\.json)\)", text))
    require(linked == set(plans) | {"mcp-client.json"}, "Check linked example coverage")
    client = json.loads((ROOT / "examples/mcp-client.json").read_text())
    entry = client["mcpServers"]["model-pool"]
    command = Path(entry["command"])
    require(
        command.is_absolute()
        and command.parts[-3:] == (".venv", "bin", "model-pool-mcp")
        and entry["args"] == [],
        "Check the example stdio launcher",
    )
    requested = set()
    for filename, plan in plans.items():
        request = json.loads((ROOT / "examples" / filename).read_text())
        requested.update(request.get("capabilities", []))
        preview = await call(session, "preview", {"request": request})
        check_plan(preview, plan, filename)
        if filename == "extended/claim-pairs.json":
            require(
                preview["planning"]["claim_pair_count"]
                == preview["planning"]["cost_review"]["required_steps"]
                == request["policy"]["max_steps"]
                == 2,
                "Check the direct claim batch budget",
            )
        if filename == "extended/critical-rate.json":
            require(
                request["inputs"]["values"] == [1, 0, 1, 1]
                and preview["planning"]["cost_review"]["required_steps"]
                == request["policy"]["max_steps"]
                == 2
                and "posterior mean is 4/6" in text
                and "contracts.estimate_rate.critical_values" in text,
                "Check the critical rate example",
            )
            if find_spec("scipy"):
                answer = await call(session, "analyze", {"request": request})
                verify_run(answer, "ok")
                proof = answer["result"]["verification"]
                require(
                    proof["verified"] is True
                    and proof["method"] == "integer_binomial_tails"
                    and proof["mean_ratio"] == [4, 6]
                    and answer["result"]["mean"] == 4 / 6
                    and answer["evidence"][1]["value"] == proof,
                    "Check the critical rate result",
                )
        if filename == "extended/text-recount.json":
            answer = await call(session, "analyze", {"request": request})
            verify_run(answer, "ok")
            require(
                answer["result"]["count"]["words"] == 4
                and answer["result"]["literal"]["count"] == 2
                and [
                    item["method"]
                    for item in answer["execution"]["critical_checks"]
                    if item["verified"]
                ]
                == ["character_scan", "substring_recount"],
                "Check the critical text proofs",
            )
    return len(plans), requested


async def check_recipes(session, text, covered, contracts):
    check_links(text, RECIPES)
    samples = re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)
    plans = {
        "semantic": "rerank",
        "read_page": "read_page ocr:empty_text_layer",
        "analyze_video": "analyze_video ocr:available_track transcribe:available_track detect_objects:available_track",
        "align": "text text embed embed align",
    }
    # Keep the examples usable in the minimal installation. Binary files are
    # only stand-ins for planning, never sent to a decoder or a model.
    filenames = {
        "CLIP_MP4": "clip.mp4",
        "PHOTO_PNG": "photo.png",
        "SCAN_PNG": "scan.png",
        "REPORT_PDF": "report.pdf",
        "SPEECH_WAV": "speech.wav",
        "PRICES_CSV": "prices.csv",
        "BOOK_XLSX": "inventory.xlsx",
        "LEFT_TXT": "left.txt",
        "RIGHT_TXT": "right.txt",
    }
    checks = {
        "fields": lambda r: (
            [(p["field"], p["value"]) for p in r["fields"]]
            == [("Order", "A12"), ("City", "Porto")]
        ),
        "invoice": lambda r: (
            r["arithmetic_checked"]
            and r["currency"] == "EUR"
            and r["total"] == "123.00"
        ),
        "compare": lambda r: r["count"] == 1 and r["changes"][0]["kind"] == "replace",
        "inspect_python": lambda r: (
            r["syntax_valid"] and r["symbols"][0]["name"] == "area"
        ),
        "rows": lambda r: (
            r["records"] == [2, 3, 1]
            and [p["price"] for p in r["rows"]] == ["2", "7", "12"]
        ),
    }
    seen = set()
    with tempfile.TemporaryDirectory() as tmp:
        refs = {}
        try:
            for label, name in filenames.items():
                source = Path(tmp) / name
                source.write_text(
                    "rows,price\n1,12\n3,2\n2,7\n" if label == "PRICES_CSV" else name
                )
                refs[label] = grant(source)["file_ref"]
            for raw in samples:
                request = json.loads(raw)
                (goal,) = request["capabilities"]
                require(goal not in seen and goal in contracts, "Check recipe names")
                seen.add(goal)
                if "file_ref" in request:
                    request["file_ref"] = refs[request["file_ref"]]
                if "file_refs" in request:
                    request["file_refs"] = [refs[k] for k in request["file_refs"]]
                args = {"request": request}
                preview = await call(session, "preview", args)
                check_plan(preview, plans.get(goal, goal), goal)
                if goal in checks:
                    answer = await call(session, "analyze", args)
                    verify_run(answer, "ok")
                    require(
                        checks[goal](answer["result"]),
                        f"Check recipe result for {goal}",
                    )
        finally:
            for ref in refs.values():
                revoke(ref)
    require(
        seen | covered == set(contracts) and checks.keys() <= seen,
        "Incomplete recipe coverage",
    )
    return len(samples)


async def exercise():
    text = README.read_text()
    capacity_example(text)
    ask, wrapped = [
        json.loads(s) for s in re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)
    ]
    async with server() as (session, version):
        names = [tool.name for tool in (await session.list_tools()).tools]
        discovery = await call(session, "capabilities", {})
        compare(text, discovery, names)
        examples_root = ROOT / "examples"
        token = grant(examples_root / "knowledge-sample.csv")["file_ref"]
        try:
            reply = await call(session, "ask_sources_v1", {"request": {
                "sources": [{"file_ref": token}], "strategy": "lexical",
                "question": "Onde consulto o arquivo de fotografia?",
            }})
            require(
                not reply["abstained"]
                and reply["hits"][0]["candidate"]["source"]["locator"] == "record=1&lines=2-3"
                and reply["execution"]["generative_calls"] == 0,
                "Source question must preserve the original multiline record",
            )
        finally:
            revoke(token)
        for filename, stage in (
            ("knowledge-links.json", "reference_expansion"),
            ("knowledge-quantities.json", "quantities"),
        ):
            request = json.loads((examples_root / filename).read_text())
            reply = await call(session, "knowledge_v1", request)
            require(reply["status"] == "ok" and not reply["abstained"], filename)
            outcome = reply["stages"][stage]
            if stage == "reference_expansion":
                require(outcome["paths"][0]["candidate_ids"] == ["atlas"], filename)
            else:
                require(outcome["comparisons"][0]["status"] == "equal", filename)
        partial = await call(
            session,
            "analyze",
            {
                "request": {
                    "prompt": "Count words and classify the text",
                    "inputs": {"text": "silver sentinel"},
                    "allow_partial": True,
                }
            },
        )
        trace = partial["failure_trace"]
        require(
            "Count words and classify the text" in text
            and partial["status"] == "partial"
            and partial["result"]["words"] == 2
            and trace["phase"] == "planning"
            and trace["code"] == "labels"
            and trace["charged_steps"] == ["count"]
            and partial["execution"]["models_loaded"] == 0,
            "Partial request trace",
        )
        examples, covered = await check_examples(session, text)
        recipes = await check_recipes(
            session, RECIPES.read_text(), covered, discovery["contracts"]
        )
        verify_run(await call(session, "preview", wrapped), "preview")
        for tool, args in (("ask", ask), ("analyze", wrapped)):
            response = await call(session, tool, args)
            verify_run(response, "ok")
            require(response["result"]["words"] == 3, f"Word count via {tool}")
        token = cli("grant", "README.md", "--ttl", "300")["file_ref"]
        args = {"instruction": "Count words", "file_ref": token}
        try:
            response = await call(session, "ask", args)
            verify_run(response, "ok")
            require(response["result"]["words"] == len(text.split()), "Granted file")
        finally:
            require(cli("revoke", token)["status"] == "revoked", "Revocation failed")
        denied = await call(session, "ask", args)
        require(
            denied["status"] in {"abstain", "error"} and not denied.get("result"),
            "Accepted revoked grant",
        )
        return {
            "version": __version__,
            "protocol": version,
            "families": len(discovery["families"]),
            "operations": len(discovery["contracts"]),
            "tools": len(names),
            "request_previews": examples,
            "recipe_previews": recipes,
            "checks": [
                "catalogue",
                "profiles",
                "Portuguese guide",
                "stdio configuration",
                "links",
                "capacity",
                "linked request plans",
                "all operations explicitly requested",
                "fields, invoice, compare, Python and CSV results",
                "critical text proofs",
                "critical rate plan and result when SciPy is installed",
                "claim pair budget",
                "preview",
                "ask",
                "analyze",
                "grant",
                "revoke",
                "bilingual audit coverage",
                "linked evidence and versioned quantities",
                "partial request trace",
                "one question over granted sources",
            ],
        }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        print(
            json.dumps(asyncio.run(asyncio.wait_for(exercise(), timeout=90)), indent=2)
        )
