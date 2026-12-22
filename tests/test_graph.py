"""Contract and failure-path checks. Corpus metrics live in scripts/graph_review.py."""

import json
import os
import subprocess
import tempfile
import threading
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.code_analysis import lint_python
from model_pool_mcp.contracts import AskRequest, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.policy import freeze
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import discover, execute, execution_slot, preview


class Graph(unittest.TestCase):
    def setUp(self):
        self.original_home = os.environ.get(
            "MODEL_POOL_HOME", os.path.expanduser("~/.local/share/model-pool-mcp")
        )
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(
            os.environ, {"MODEL_POOL_HOME": tmp.name, "XDG_RUNTIME_DIR": tmp.name}
        )
        env.start()
        self.addCleanup(env.stop)

    def test_ruff_status_and_private_filename(self):
        diag = {"filename": "/private/source/input.py", "message": "unused name"}
        with (
            patch(
                "model_pool_mcp.code_analysis.sys.executable", str(self.root / "python")
            ),
            patch(
                "model_pool_mcp.code_analysis.shutil.which", return_value=None
            ) as binary,
            patch("model_pool_mcp.code_analysis.subprocess.run") as run,
        ):
            self.assertEqual(lint_python("pass"), {"ruff_status": "unavailable"})
            run.assert_not_called()
            binary.return_value = "ruff"
            for exit_code, stdout in [
                (2, "[]"),
                (0, "null"),
                (0, "[{}]"),
                (1, "[]"),
                (1, "invalid"),
                (1, "[{}]"),
                (0, json.dumps([diag])),
            ]:
                run.return_value = subprocess.CompletedProcess([], exit_code, stdout)
                self.assertEqual(lint_python("pass"), {"ruff_status": "failed"})
            for count in (0, 1, 200, 201):
                run.return_value = subprocess.CompletedProcess(
                    [], int(count > 0), json.dumps([diag] * count)
                )
                out = lint_python("pass")
                self.assertEqual(
                    out["ruff_status"], "truncated" if count > 200 else "complete"
                )
                self.assertEqual(len(out["ruff_diagnostics"]), min(200, count))
                self.assertNotIn("/private/", str(out))
            run.side_effect = subprocess.TimeoutExpired("ruff", 10)
            self.assertEqual(lint_python("pass"), {"ruff_status": "failed"})

    def test_inspection_cost_and_exclusions(self):
        code = {"code": "def a(): pass", "code_language": "python"}
        for q, data, steps in [
            (
                "Compare functions of these Python modules",
                {**code, "text": "def b(): pass"},
                ["inspect_python", "inspect_python", "compare"],
            ),
            ("Run lint on this Python code", code, ["inspect_python", "inspect_code"]),
            (
                "Verifica os diagnósticos deste módulo Python",
                code,
                ["inspect_python", "inspect_code"],
            ),
        ]:
            with self.subTest(q=q), patch("model_pool_mcp.service._run_step") as worker:
                req = AskRequest(
                    instruction=q, inputs=data, policy={"max_steps": len(steps) - 1}
                )
                plan = ask(req.model_copy(update={"preview": True}))["plan"]
                self.assertEqual([x["capability"] for x in plan["graph"]], steps)
                self.assertEqual(plan["cost_review"]["required_steps"], len(steps))
                self.assertIn("step_budget", plan["cost_review"]["blockers"])
                self.assertEqual(ask(req)["error"]["code"], "step_budget")
                req.policy.exclude = [steps[1]]
                self.assertEqual(ask(req)["error"]["code"], "excluded")
                worker.assert_not_called()

    def test_explicit_diagnostics_need_actual_lint_result(self):
        req = AskRequest(
            instruction="Run lint on this Python code",
            inputs={"code": "pass", "code_language": "python"},
        )
        for extra, error in [
            ({}, "invalid_output"),
            ({"ruff_status": "failed"}, "invalid_output"),
            ({"ruff_status": "unavailable"}, "dependency_missing"),
            ({"ruff_status": "complete", "ruff_diagnostics": []}, None),
            (
                {
                    "ruff_status": "truncated",
                    "ruff_diagnostics": [{"message": "issue"}] * 200,
                },
                "truncated",
            ),
        ]:
            with patch(
                "model_pool_mcp.service._run_step",
                side_effect=[
                    {
                        "capability": "inspect_python",
                        "result": {"syntax_valid": True, "symbols": [], "imports": []},
                    },
                    {
                        "capability": "inspect_code",
                        "result": {"symbols": [], "has_error": False, **extra},
                    },
                ],
            ):
                out = ask(req)
                if error == "truncated":
                    self.assertEqual(out["status"], "partial")
                    self.assertIn("200", out["answer"])
                elif error:
                    self.assertEqual(out["error"]["code"], error)
                    self.assertFalse(out.get("result"))
                else:
                    self.assertEqual(out["status"], "ok")
                    self.assertIn("Ruff", out["answer"])
                    self.assertEqual(len(out["result_evidence"]["code"]), 2)

    def test_preview_equivalence_and_shared_forecast(self):
        values = [i + 3 * (i % 4) for i in range(120)]
        inputs = {"values": values, "horizon": 10, "period": 4, "capacity": 125}
        q = "Forecast, report outliers and headroom"
        req = Request(prompt=q, inputs=inputs)
        with patch("model_pool_mcp.service._run_step") as worker:
            plan = preview(req)["planning"]["graph"]
            self.assertEqual(
                plan,
                ask(AskRequest(instruction=q, inputs=inputs, preview=True))["plan"][
                    "graph"
                ],
            )
            worker.assert_not_called()
        self.assertEqual(
            next(n for n in plan if n["id"] == "capacity_plan")["depends_on"],
            ("forecast",),
        )
        out = execute(req)
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["execution"]["steps"].count("forecast"), 1)
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(
            out["result"]["capacity_plan"]["headroom"],
            [125 - x for x in out["result"]["forecast"]["forecast"]],
        )
        self.assertTrue(all(out["result_evidence"].values()))

    def test_shared_speech_plan(self):
        inputs = {"file_type": "wav", "file_b64": "AAAA", "query": "não"}
        for goals in (["transcribe", "literal"], ["literal", "transcribe"]):
            request = Request(capabilities=goals, inputs=inputs, language="pt")
            plan = preview(request)["planning"]["graph"]
            self.assertEqual([n["id"] for n in plan], ["transcribe", "literal"])
            self.assertEqual(plan[-1]["depends_on"], ("transcribe",))
        for prompt in (
            "Transcreve o áudio e procura a expressão literal 'não' na fala",
            "Transcribe the audio and find the literal expression 'não' in the spoken transcript",
        ):
            request = AskRequest(instruction=prompt, inputs=inputs, preview=True)
            plan = ask(request)["plan"]["graph"]
            self.assertEqual([n["id"] for n in plan], ["transcribe", "literal"])
            self.assertEqual(plan[-1]["depends_on"], ("transcribe",))

    def test_revocable_multi_source(self):
        refs = []
        for i in range(2):
            f = self.root / f"{i}.txt"
            f.write_text(f"Key: value{i}\nOwner: Shared")
            refs.append(grant(f)["file_ref"])
        req = Request(
            capabilities=["compare", "fields", "literal"],
            file_refs=refs,
            inputs={"query": "Shared"},
            policy={"include_intermediate": True},
        )
        out = execute(req)
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["result"]["compare"]["count"], 1)
        self.assertEqual(out["result"]["literal"]["count"], 2)
        self.assertEqual([e["source"] for e in out["evidence"][:2]], [0, 1])
        for item in out["evidence"][2:]:
            self.assertEqual(item["depends_on"], ["e0", "e1"])
            self.assertIsNone(item["source"])
            self.assertEqual(item["location"]["sources"], [0, 1])
        for ref in refs:
            self.assertNotIn(ref, str(out))
        revoke(refs[1])
        self.assertEqual(execute(req)["error"]["code"], "invalid_reference")
        out = execute(Request(capabilities=["count"], file_ref=refs[0], inputs={}))
        self.assertNotIn("value1", str(out))
        self.assertTrue(all("value" not in e for e in out["evidence"]))

    def test_compare_files_and_inline_agree_at_line_boundaries(self):
        for i, (left, right, added) in enumerate(
            [
                ("same\n", "same", []),
                ("same", "same\r\n", []),
                ("a\nb", "a\nb\n\n", [""]),
                ("a\r\nb\r\n", "a\nb\nc", ["c"]),
                ("x\n" * 5000, "x\n" * 4999 + "x", []),
            ]
        ):
            with self.subTest(case=i):
                refs = []
                for j, text in enumerate((left, right)):
                    path = self.root / f"{i}-{j}.txt"
                    path.write_bytes(text.encode())
                    refs.append(grant(path)["file_ref"])
                direct = execute(
                    Request(capabilities=["compare"], inputs={"texts": [left, right]})
                )
                files = ask(
                    AskRequest(
                        instruction="Compara os ficheiros",
                        file_refs=refs,
                        inputs={},
                        presentation="diagnostic",
                    )
                )
                self.assertEqual(direct["status"], "ok", direct.get("error"))
                self.assertEqual(files["status"], "ok", files.get("error"))
                self.assertEqual(files["result"], direct["result"])
                self.assertEqual(files["result"]["count"], int(bool(added)))
                if added:
                    (change,) = files["result"]["changes"]
                    self.assertEqual(change["kind"], "insert")
                    self.assertEqual(change["after"], {"line": 3, "lines": added})

    def test_compare_files_still_rejects_too_many_lines(self):
        refs = []
        for i in (5000, 5001):
            path = self.root / f"{i}.txt"
            path.write_text("x\n" * i)
            refs.append(grant(path)["file_ref"])
        out = execute(Request(capabilities=["compare"], file_refs=refs, inputs={}))
        self.assertEqual(out["error"]["code"], "input_limit")

    def test_derived_denials_and_budget(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for cap, dep, data in [
                (
                    "verify_claim",
                    "rerank",
                    {"claim": "c", "query": "q", "passages": ["x"]},
                ),
                (
                    "capacity_plan",
                    "forecast",
                    {"values": [1, 2, 3, 4, 5], "capacity": 5},
                ),
                ("fields", "ocr", {"file_type": "png", "file_b64": "AAAA"}),
                ("analyze_document", "ocr", {"file_type": "pdf", "file_b64": "AAAA"}),
            ]:
                result = execute(
                    Request(capabilities=[cap], inputs=data, policy={"exclude": [dep]})
                )
                self.assertEqual(result["error"]["code"], "excluded")
            worker.assert_not_called()
        req = Request(
            capabilities=["inspect_python"],
            inputs={"code": "pass"},
            policy={"max_mib": 8},
        )
        self.assertEqual(execute(req)["error"]["code"], "resource_budget")
        req = Request(
            capabilities=["stats", "anomalies"],
            inputs={"values": [1, 2, 3, 4, 5]},
            policy={"max_steps": 1},
        )
        self.assertEqual(execute(req)["error"]["code"], "step_budget")

    def test_profile_busy_and_cancel(self):
        req = Request(
            capabilities=["count"], inputs={"text": "private"}, policy=freeze()
        )
        self.assertEqual(execute(req)["status"], "ok")
        with execution_slot():
            self.assertEqual(execute(req)["error"]["code"], "busy")
            self.assertEqual(preview(req)["status"], "preview")
        cancelled = threading.Event()
        cancelled.set()
        self.assertEqual(
            execute(req, cancelled=cancelled)["error"]["code"], "cancelled"
        )
        with patch.dict(os.environ, {"MODEL_POOL_THREADS": "7"}):
            self.assertEqual(execute(req)["error"]["code"], "profile_mismatch")
        self.assertEqual(execute(req)["status"], "ok")

    @unittest.skipUnless(find_spec("sympy"), "math profile")
    def test_critical_certificate(self):
        req = Request(
            capabilities=["solve_linear"],
            inputs={"matrix": [[3, 1], [1, -1]], "values": [11, 1]},
            policy={"risk": "critical"},
        )
        out = execute(req)
        self.assertEqual(out["status"], "ok", out)
        self.assertTrue(out["result"]["verification"]["verified"])
        self.assertEqual(out["evidence"][-1]["depends_on"], ["e0"])
        with patch(
            "model_pool_mcp.service._run_step",
            return_value={
                "capability": "solve_linear",
                "result": {"rational_values": ["0", "0"]},
            },
        ):
            self.assertEqual(execute(req)["status"], "abstain")
        req = Request(
            capabilities=["classify"],
            inputs={"text": "x", "labels": ["y"]},
            policy={"risk": "critical"},
        )
        self.assertEqual(execute(req)["status"], "abstain")

    @patch("model_pool_mcp.service.resolve")
    def test_ambiguity_escalates_once(self, _resolve):
        req = Request(
            capabilities=["verify_claim"],
            inputs={"claim": "C", "query": "Q", "passages": ["a", "b", "c"]},
        )

        def run(cap, req, **kwargs):
            if cap == "rerank":
                return {
                    "capability": cap,
                    "result": {"ranking": [{"index": i} for i in range(3)]},
                }
            return {
                "capability": cap,
                "result": {
                    "relation": "neutral"
                    if req.inputs.evidence == "a"
                    else "entailment",
                    "scores": {"neutral": 0.51, "entailment": 0.49},
                },
            }

        with patch("model_pool_mcp.service._run_step", side_effect=run) as worker:
            out = execute(req)
            self.assertEqual(out["status"], "abstain")
            self.assertIsNone(out["execution"]["models_loaded"])
            self.assertEqual(worker.call_count, 3)

    @patch("model_pool_mcp.service.resolve")
    def test_strict_conflict_accounts_for_complete_reviews_without_passages(self, _resolve):
        req = Request(
            capabilities=["verify_claim"],
            inputs={
                "claim": "claim-private",
                "query": "query-private",
                "passages": ["first-private", "second-private"],
            },
        )

        def run(cap, req, **kwargs):
            if cap == "rerank":
                result = {"ranking": [{"index": 0}, {"index": 1}]}
            else:
                first = req.inputs.evidence == "first-private"
                result = {
                    "relation": "neutral" if first else "entailment",
                    "scores": {
                        "neutral": 0.8 if first else 0.1,
                        "entailment": 0.1 if first else 0.8,
                        "contradiction": 0.1,
                    },
                }
            return {
                "capability": cap,
                "result": result,
                "peak_tree_rss_kib": 333 if cap == "rerank" else 222,
                "provenance": {"model": "a-model"},
            }

        with patch("model_pool_mcp.service._run_step", side_effect=run):
            out = execute(req)
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "conflict")
        x = out["execution"]
        self.assertEqual(x["steps"], ["rerank", "verify_claim", "verify_claim"])
        self.assertEqual(x["steps"], out["failure_trace"]["charged_steps"])
        self.assertEqual(x["models_loaded"], 3)
        self.assertEqual(x["peak_tree_rss_kib"], 333)
        self.assertNotIn("-private", str(out))
        for field in ("operations", "evidence", "result", "result_evidence"):
            self.assertNotIn(field, out)

    def test_alignment_uses_two_sources_and_one_embedding_space(self):
        refs = []
        for i in range(2):
            path = self.root / f"{i}.txt"
            path.write_text(f"Common\nOnly {i}")
            refs.append(grant(path)["file_ref"])

        def encode(cap, req, **kwargs):
            self.assertEqual(cap, "embed")
            return {
                "capability": cap,
                "result": {
                    "representation_id": "shared",
                    "vectors": [[1.0, 0.0], [0.0, 1.0]],
                },
            }

        with patch("model_pool_mcp.service._run_step", side_effect=encode):
            out = execute(
                Request(capabilities=["align", "compare"], file_refs=refs, inputs={})
            )
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(len(out["result"]["align"]["alignments"]), 2)
        derived = next(e for e in out["evidence"] if e["capability"] == "align")
        self.assertIsNone(derived["source"])
        self.assertEqual(derived["location"]["sources"], [0, 1])
        self.assertNotIn("result", out["operations"][0])
        self.assertEqual(out["result"]["compare"]["count"], 1)

    def test_alignment_admits_all_batches_before_embedding(self):
        refs = []
        for i in range(2):
            path = self.root / f"{i}.txt"
            path.write_text("row\n" * 17)
            refs.append(grant(path)["file_ref"])
        req = Request(
            capabilities=["align"], file_refs=refs, inputs={}, policy={"max_steps": 4}
        )
        with patch("model_pool_mcp.service._run_step") as worker:
            out = execute(req)
        worker.assert_not_called()
        self.assertEqual(out["error"]["code"], "step_budget")

    def paired_files(self, size=2):
        refs = []
        for i in range(2):
            path = self.root / f"{i}.txt"
            path.write_text("\n".join(f"Item {i} {j}" for j in range(size)))
            refs.append(grant(path)["file_ref"])
        return refs

    def test_alignment_agreement_and_ablation(self):
        refs = self.paired_files()
        request = Request(
            capabilities=["align"],
            file_refs=refs,
            inputs={"alignment_mode": "consensus"},
        )
        self.assertIn("consensus", discover()["contracts"]["align"]["alignment_mode"])
        encoders = [
            n
            for n in preview(request)["planning"]["graph"]
            if n["capability"] == "embed"
        ]
        self.assertEqual(len(encoders), 4)
        with patch("model_pool_mcp.service._run_step") as worker:
            missing = execute(request)
            self.assertNotEqual(missing["status"], "ok")
            worker.assert_not_called()
        disagree = False

        def encode(cap, req, options, **kwargs):
            name = options["encoder"]
            rows = [[1, 0], [0, 1]]
            if (
                disagree
                and name == "paraphrase-minilm"
                and req.inputs.texts[0] == "Item 1 0"
            ):
                rows = [[0.6, 0.8], [0.8, 0.6]]
            return {
                "capability": cap,
                "result": {"representation_id": name, "vectors": rows},
            }

        with (
            patch("model_pool_mcp.service.resolve", return_value=({}, {})),
            patch("model_pool_mcp.service._run_step", side_effect=encode),
        ):
            out = execute(request)
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(len(out["result"]["alignments"]), 2)
            self.assertEqual(len(out["evidence"][-1]["depends_on"]), 4)
            self.assertEqual(out["evidence"][-1]["location"]["sources"], [0, 1])
            disagree = True
            self.assertEqual(execute(request)["error"]["code"], "ambiguous_alignment")
            mean = execute(
                Request(
                    capabilities=["align"],
                    file_refs=refs,
                    inputs={"alignment_mode": "dual_cosine"},
                )
            )
            self.assertEqual(mean["result"]["alignments"][0]["cosine"], 0.8)

    def test_alignment_shared_load_still_charges_batches(self):
        req = Request(
            capabilities=["align"], file_refs=self.paired_files(17), inputs={}
        )

        def encode(cap, req, options, **kwargs):
            self.assertEqual(len(options["additional_passages"]), 1)
            return {
                "capability": cap,
                "result": {
                    "representation_id": "shared",
                    "vectors": [[1, 0]] + [[0, 1]] * 16,
                },
            }

        with patch("model_pool_mcp.service._run_step", side_effect=encode) as worker:
            out = execute(req)
        self.assertEqual(worker.call_count, 2)
        self.assertEqual(out["execution"]["steps_used"], 5)
        self.assertEqual(out["result"]["unmatched"], [16, 16])
        self.assertEqual(out["evidence"][-2]["location"]["passages"], 17)

    def test_alignment_no_positional_tiebreak(self):
        refs = []
        for i in range(2):
            path = self.root / f"{i}.txt"
            path.write_text("shared\nagain\nagain")
            refs.append(grant(path)["file_ref"])
        req = Request(capabilities=["align"], file_refs=refs, inputs={})

        def encode(vectors):
            return {
                "capability": "embed",
                "result": {"representation_id": "shared", "vectors": vectors},
            }

        for rows, outcome in [
            ([[2, 0], [0, 1], [0, 5]], "ok"),
            ([[1, 0], [1, 0], [1, 0]], "ambiguous_alignment"),
            ([[2, 0], [0, 0], [1, 0]], "invalid_output"),
            ([[1, 0], [1], [1, 0]], "incompatible_model"),
        ]:
            with (
                self.subTest(rows=rows),
                patch(
                    "model_pool_mcp.service._run_step",
                    side_effect=lambda *a, vectors=rows, **k: encode(vectors),
                ),
            ):
                out = execute(req)
                if outcome == "ok":
                    result = out["result"]
                    self.assertEqual(result["tied_best"], [2, 2])
                    self.assertEqual(result["unmatched"], [2, 2])
                    self.assertEqual(len(result["alignments"]), 1)
                    self.assertEqual(result["alignments"][0]["cosine"], 1)
                else:
                    self.assertEqual(out["error"]["code"], outcome)
                    self.assertNotIn("result", out)
                    if outcome == "ambiguous_alignment":
                        self.assertEqual(out["status"], "abstain")

    def test_multi_source_verification_reserves_slots(self):
        refs = []
        for i in range(2):
            path = self.root / f"source-{i}.txt"
            path.write_text(
                "\n".join(f"Current delivery window {i} {j}" for j in range(3))
            )
            refs.append(grant(path)["file_ref"])
        req = Request(
            capabilities=["verify_claim"],
            file_refs=refs,
            inputs={
                "claim": "Current delivery window",
                "query": "Current delivery window",
            },
        )
        self.assertEqual(preview(req)["planning"]["evidence_mode"], "contrast")

        def fake(cap, req, **kw):
            if cap == "rerank":
                return {
                    "capability": cap,
                    "result": {"ranking": [{"index": i} for i in range(6)]},
                }
            self.assertEqual(cap, "verify_claim")
            opts = kw["options"]
            self.assertEqual(opts["contrast_sources"], 2)
            self.assertEqual(
                [x["index"] for x in opts["contrast_locations"]], [0, 3, 1]
            )
            return {
                "capability": cap,
                "result": {
                    "abstention": "insufficient_evidence",
                    "reviews": [],
                    "unconfirmed_sources": [1],
                },
            }

        with patch("model_pool_mcp.service._run_step", side_effect=fake):
            out = execute(req)
        self.assertEqual(out["status"], "abstain")
        for e in out["evidence"][-2:]:
            self.assertIsNone(e["source"])
            self.assertEqual(e["location"]["sources"], [0, 1])

    def test_discovery(self):
        self.assertEqual(discover()["contracts"]["verify_claim"]["output"], "relation")
        with self.assertRaises(ValueError):
            Request(inputs={}, policy={"code": "pass"})

    @unittest.skipUnless(os.getenv("MODEL_POOL_LIVE") == "1", "requires full profile")
    def test_alignment(self):
        from scripts.make_test_documents import make_documents

        make_documents(self.root)
        files = [
            grant(self.root / name)["file_ref"]
            for name in ("native.pdf", "scanned.pdf")
        ]
        home = self.original_home
        with patch.dict(os.environ, {"MODEL_POOL_HOME": home}):
            out = execute(
                Request(capabilities=["align", "compare"], file_refs=files, inputs={})
            )
        self.assertEqual(out["status"], "ok", out.get("error"))
        self.assertEqual(out["execution"]["steps"].count("read_page"), 2)
        self.assertGreater(len(out["result"]["align"]["alignments"]), 0)
        self.assertEqual(
            len(
                next(e for e in out["evidence"] if e["capability"] == "align")[
                    "depends_on"
                ]
            ),
            2,
        )
