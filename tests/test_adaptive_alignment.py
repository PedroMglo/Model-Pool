"""Cost-sensitive alignment under a fixed calibration and no model downloads."""

import os
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.alignment_policy import required_support, select_pairs, selection
from model_pool_mcp.contracts import AskRequest, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import Trace
from model_pool_mcp.references import grant
from model_pool_mcp.service import execute, preview


class Pricing(unittest.TestCase):
    @staticmethod
    def choose(a, b, p):
        mean = [
            [(u + v) / 2 for u, v in zip(x, y, strict=True)]
            for x, y in zip(a, b, strict=True)
        ]
        return select_pairs(a, b, mean, p, lambda: None)

    def test_strata(self):
        strong = [[1, 0], [0, 1]]
        weak = [[0.63, 0.62], [0.62, 0.63]]
        tied = [[0.62, 0.62], [0.62, 0.62]]
        for a, b, key, cap in [
            (strong, strong, "consensus", 805),
            (strong, tied, "anchor", 68),
            (weak, weak, "assignment", 109),
            (weak, tied, "corroborated", 52),
        ]:
            with self.subTest(key=key):
                self.assertEqual(
                    self.choose(a, b, selection(cap))[0], {(0, 0): key, (1, 1): key}
                )
                self.assertEqual(self.choose(a, b, selection(cap + 1))[0], {})
        self.assertEqual(
            self.choose(strong, strong[::-1], selection(1))[2]["conflicts"], 2
        )
        self.assertEqual(self.choose(tied, weak, selection(1))[0], {})
        with patch("model_pool_mcp.assignment.assignment_gaps") as solver:
            self.assertFalse(
                self.choose(strong, strong, selection(110))[2]["assignment_evaluated"]
            )
            solver.assert_not_called()

    def test_price_never_replaces_a_link(self):
        steps = [selection(p) for p in (1, 53, 69, 110, 806)]
        grids = [(z[:2], z[2:]) for z in product((0.49, 0.62, 0.63), repeat=4)]
        for a, b in product(grids, grids):
            initial = self.choose(a, b, steps[0])[0]
            self.assertEqual(len(initial), len({i for i, j in initial}))
            self.assertEqual(len(initial), len({j for i, j in initial}))
            flipped = self.choose([x[::-1] for x in a], [x[::-1] for x in b], steps[0])[
                0
            ]
            self.assertEqual(flipped, {(i, 1 - j): k for (i, j), k in initial.items()})
            for price in steps[1:]:
                self.assertEqual(
                    self.choose(a, b, price)[0],
                    {p: k for p, k in initial.items() if k in price["eligible"]},
                )

    def test_modified_profile_rejected(self):
        with patch("model_pool_mcp.alignment_policy.files") as files:
            files.return_value.joinpath.return_value.read_bytes.return_value = b"{}"
            with self.assertRaises(PoolError) as err:
                selection(10)
            self.assertEqual(err.exception.code, "invalid_config")

    def test_overlap_floor_and_sparse_lists(self):
        guarded = selection(10, "overlap")
        for n, minimum in ((8, 3), (24, 3), (25, 4), (256, 32)):
            self.assertEqual(required_support(guarded["guard"], n, 10), minimum)
            self.assertEqual(required_support(guarded["guard"], 10, n), minimum)
        grid = [[float(i == j < 3) for j in range(25)] for i in range(4)]
        with (
            patch("model_pool_mcp.assignment.assignment_gaps") as solver,
            self.assertRaises(PoolError) as err,
        ):
            self.choose(grid, grid, guarded)
        solver.assert_not_called()
        self.assertEqual(err.exception.code, "insufficient_alignment_support")
        narrow = [row[:-1] for row in grid]
        accepted, _, review = self.choose(narrow, narrow, guarded)
        self.assertEqual(len(accepted), 3)
        self.assertEqual(
            review["support"], {"required": 3, "observed": 3, "rejected": 0}
        )

    def test_margin_rejects_close_rival_in_either_direction(self):
        strong = [[float(i == j) for j in range(5)] for i in range(5)]
        weak = [[0.56 if i == j else 0.53 for j in range(5)] for i in range(5)]
        for i, j in [(0, 3), (3, 0)]:
            matrix = [row[:] for row in strong]
            matrix[i][j] = 0.995
            baseline = self.choose(matrix, weak, selection(10, "overlap"))[0]
            chosen, _, audit = self.choose(matrix, weak, selection(10, "margin"))
            self.assertEqual(len(baseline), 5)
            self.assertEqual(set(chosen), {(1, 1), (2, 2), (4, 4)})
            self.assertEqual(audit["support"]["margin_rejected"], 2)
            for proof in audit["support"]["separation"]:
                self.assertEqual(proof["primary_margin"], 1)
                self.assertLess(proof["secondary_contrast"], 0.12)

    def test_secondary_can_rescue_a_close_match(self):
        a = [[float(i == j) for j in range(5)] for i in range(5)]
        b = [row[:] for row in a]
        a[0][4] = 0.995
        chosen, _, audit = self.choose(a, b, selection(10, "margin"))
        self.assertEqual(set(chosen), {(i, i) for i in range(5)})
        self.assertEqual(audit["support"]["margin_rejected"], 0)
        proof = audit["support"]["separation"][0]
        self.assertAlmostEqual(proof["primary_margin"], 0.005)
        self.assertEqual(proof["secondary_contrast"], 0.75)
        self.assertEqual(len(self.choose(a, b, selection(805, "margin"))[0]), 3)

    def test_guard_does_not_reassign(self):
        first = [[0.92 if i == j else 0.89 for j in range(5)] for i in range(5)]
        first[3][3] = 0.81
        first[4][4] = 0.81
        other = [[1 if i == j else 0 for j in range(5)] for i in range(5)]
        unguarded = self.choose(first, other, selection(10))[0]
        self.assertEqual(len(unguarded), 5)
        for cost in (1, 10, 53, 69, 110, 805):
            filtered, _, audit = self.choose(first, other, selection(cost, "overlap"))
            self.assertEqual(filtered, {(i, i): "consensus" for i in range(3)})
            self.assertEqual(audit["support"]["rejected"], 2 if cost <= 109 else 0)

    def test_only_complete_encoder_costs(self):
        trace = Trace(None, None, None)
        trace.operations = [
            {
                "capability": "embed",
                "provenance": {"model": "a"},
                "peak_tree_rss_kib": 2,
            }
        ]
        self.assertFalse(trace.alignment_cost("ambiguous_alignment"))
        trace.worker_attempts = 1
        self.assertEqual(
            trace.alignment_cost("ambiguous_alignment"),
            {"models_loaded": 1, "peak_tree_rss_kib": 2},
        )
        self.assertFalse(trace.alignment_cost("invalid_reference"))
        trace.operations[0]["error"] = "timeout"
        self.assertFalse(trace.alignment_cost("ambiguous_alignment"))


class Adaptive(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.rev = dict(selection(10)["encoders"])
        for context in (
            patch.dict(
                os.environ,
                MODEL_POOL_HOME=folder.name,
                XDG_RUNTIME_DIR=folder.name,
                MODEL_POOL_MINILM_RESEARCH="1",
                MODEL_POOL_RESERVE_MIB="0",
            ),
            patch("model_pool_mcp.service.available_mib", return_value=8000),
            patch(
                "model_pool_mcp.service.installed",
                side_effect=lambda m: {"revision": self.rev.get(m["id"], "e" * 40)},
            ),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.refs = []
        for i in range(2):
            path = Path(folder.name) / f"{i}.txt"
            path.write_text(f"{i} a\n{i} b")
            self.refs.append(grant(path)["file_ref"])

    def req(self, price=10, mode="adaptive", guard=None, **policy):
        return Request(
            capabilities=["align"],
            file_refs=self.refs,
            inputs={
                "alignment_mode": mode,
                "alignment_error_cost": price,
                "alignment_guard": guard,
            },
            policy=policy,
        )

    def encode(self, cap, req, options, **kwargs):
        name = options["encoder"]
        source, method = (
            ("intfloat/multilingual-e5-small", "e5-mean-l2-v1")
            if name == "e5-small"
            else (
                "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
                "paraphrase-mean-l2-128-v1",
            )
        )
        return {
            "capability": cap,
            "result": {
                "representation_id": f"{source}@{self.rev[name]}:onnx-fp32:{method}",
                "vectors": [[1, 0], [0, 1]],
            },
        }

    def test_contract(self):
        for price in (True, 0, -1, None, "10", 1.3, 1_000_001):
            with self.assertRaises(ValueError):
                self.req(price)
        with self.assertRaises(ValueError):
            self.req(10, "assignment")
        with self.assertRaises(ValueError):
            self.req(None, "cascade", "overlap")
        with self.assertRaises(ValueError):
            self.req(10, guard="other")

    def text_pair(self, a, b, suffix="txt"):
        self.refs = []
        for i, raw in enumerate((a, b)):
            path = Path(os.environ["MODEL_POOL_HOME"]) / f"preview-{i}.{suffix}"
            path.write_bytes(raw)
            self.refs.append(grant(path)["file_ref"])

    def test_preview_counts_batches_not_workers(self):
        text = b"private example\n" * 90
        self.text_pair(text, text)
        with patch("model_pool_mcp.service._run_step") as worker:
            plan = preview(self.req(guard="margin", max_steps=24))["planning"]
            self.assertNotIn("private example", str(plan))
            cost = plan["cost_review"]
            self.assertEqual(cost["required_steps"], 25)
            self.assertEqual(cost["alignment"]["batches"], [6, 6])
            self.assertIn("step_budget", cost["blockers"])
            self.assertEqual(
                execute(self.req(guard="margin", max_steps=24))["error"]["code"],
                "step_budget",
            )
            for mode in ("cascade", "assignment", "reciprocal"):
                review = preview(self.req(None, mode, max_steps=13))["planning"][
                    "cost_review"
                ]
                self.assertEqual(review["required_steps"], 13)
                self.assertEqual(
                    review["alignment"]["conditional_steps"],
                    0 if mode == "reciprocal" else 12,
                )
                self.assertNotIn("step_budget", review["blockers"])
            worker.assert_not_called()

    def test_preview_sizes_same_chunks_as_execution(self):
        self.text_pair(b"xx\n" * 15 + b"\n" + b"a" * 901, b"B\n" * 16)
        cost = preview(self.req())["planning"]["cost_review"]
        self.assertEqual(cost["alignment"]["passages"], [17, 16])
        self.assertEqual(cost["required_steps"], 7)
        self.text_pair(b"x\n" * 129, b"B\n" * 128)
        self.assertIn(
            "input_limit", preview(self.req())["planning"]["cost_review"]["blockers"]
        )

    def test_budget_prices_each_load_and_both_review_sources(self):
        self.text_pair(b"left\n" * 129, b"right\n" * 3)
        card = {"status": "experimental", "latency_ms": 200, "samples": 5}
        with (
            patch("model_pool_mcp.service.profile", return_value=card),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            for mode in ("cascade", "assignment"):
                for limit in (20, 21):
                    req = self.req(None, mode, max_steps=limit, max_seconds=1)
                    cost = preview(req)["planning"]["cost_review"]
                    self.assertEqual(cost["alignment"]["loads_per_encoder"], [2, 1])
                    self.assertEqual(cost["required_steps"], 11)
                    self.assertEqual(cost["selected"]["profiled_ms"], 600)
                    self.assertFalse(cost["selected"]["deadline_risk"])
                    self.assertNotIn("step_budget", cost["blockers"])
                    team = cost["with_review"]
                    self.assertEqual(team["condition"], "unresolved_pairs")
                    self.assertEqual(team["steps"], 21)
                    self.assertEqual(team["additional_steps"], 10)
                    self.assertEqual(team["fits_steps"], limit == 21)
                    self.assertEqual(
                        team["blockers"], [] if limit == 21 else ["step_budget"]
                    )
                    self.assertEqual(team["profiled_ms"], 1200)
                    self.assertTrue(team["deadline_risk"])
                    self.assertEqual(
                        [x["units"] for x in team["participants"]], [2, 1, 2, 1]
                    )
            cost = preview(self.req(None, "reciprocal"))["planning"]["cost_review"]
            self.assertNotIn("with_review", cost)
            self.assertEqual(cost["selected"]["profiled_ms"], 600)
            worker.assert_not_called()

    def test_preview_does_not_extract_or_disclose(self):
        for suffix, expected in [("pdf", "after_extraction"), ("txt", "unavailable")]:
            self.text_pair(b"\xff", b"\xff", suffix)
            with patch("model_pool_mcp.service._run_step") as worker:
                plan = preview(self.req())["planning"]
                self.assertEqual(plan["cost_review"]["alignment"]["sizing"], expected)
                cost = preview(self.req(None, "cascade"))["planning"]["cost_review"]
                team = cost["with_review"]
                self.assertIsNone(team["steps"])
                self.assertIsNone(team["additional_steps"])
                self.assertIsNone(team["fits_steps"])
                if suffix == "txt":
                    self.assertIn("invalid_input", team["blockers"])
                worker.assert_not_called()

    def test_insufficient_passages_skip_inference(self):
        req = self.req(guard="overlap")
        cost = preview(req)["planning"]["cost_review"]
        self.assertIn("insufficient_alignment_support", cost["blockers"])
        with patch("model_pool_mcp.service._run_step") as worker:
            self.assertEqual(
                preview(req)["planning"]["alignment_selection"],
                selection(10, "overlap"),
            )
            out = execute(req)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["error"]["code"], "insufficient_alignment_support")
            worker.assert_not_called()

    def test_abstention_parity(self):
        def duplicate(*args, **kwargs):
            data = self.encode(*args, **kwargs)
            data["result"]["vectors"] = [[1, 0], [1, 0]]
            data.update(provenance={"model": "private-marker"}, peak_tree_rss_kib=100)
            return data

        req = self.req()
        with patch("model_pool_mcp.service._run_step", side_effect=duplicate):
            for prompt in ("Alinha as passagens", "Align the passages"):
                out = ask(
                    AskRequest(
                        instruction=prompt,
                        file_refs=self.refs,
                        inputs=req.inputs,
                        presentation="diagnostic",
                    )
                )
                self.assertEqual(out["error"]["code"], "ambiguous_alignment")
                self.assertNotIn("private-marker", str(out))
                self.assertNotIn("evidence", out)

                def costs(response):
                    usage = response["execution"].copy()
                    elapsed = usage.pop("elapsed_ms")
                    self.assertIs(type(elapsed), int)
                    self.assertGreaterEqual(elapsed, 0)
                    return usage

                self.assertEqual(costs(out), costs(execute(req)))

    def test_refusals(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for opts, code in [
                ({"price": 806}, "ambiguous_alignment"),
                ({"max_steps": 4}, "step_budget"),
                ({"risk": "critical"}, "independent_verification_unavailable"),
                ({"minimum_quality": "qualified"}, "quality_threshold"),
                *(({"exclude_models": [k]}, "model_excluded") for k in self.rev),
            ]:
                out = execute(self.req(**opts))
                self.assertEqual(out["error"]["code"], code)
                self.assertFalse(out.get("result"))
            self.rev["paraphrase-minilm"] = "e" * 40
            self.assertEqual(execute(self.req())["error"]["code"], "incompatible_model")
            worker.assert_not_called()

    def test_preview_and_trace(self):
        with patch(
            "model_pool_mcp.service._run_step", side_effect=self.encode
        ) as worker:
            req = self.req(805)
            plan = preview(req)["planning"]["alignment_selection"]
            self.assertEqual(plan["eligible"], ["consensus"])
            worker.assert_not_called()
            out = execute(req)
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(out["result"]["selection"], plan)
            self.assertEqual(worker.call_count, 4)
            self.assertEqual(len(out["evidence"][-1]["depends_on"]), 4)
            self.assertEqual(out["execution"]["steps_used"], 5)
            self.assertEqual(out["result"]["review"]["accepted"], {"consensus": 2})

    def test_drift_and_ties(self):
        for code in ("incompatible_model", "ambiguous_alignment"):

            def changed(*args, code=code, **kwargs):
                data = self.encode(*args, **kwargs)
                if code == "incompatible_model":
                    data["result"]["representation_id"] += ":other"
                else:
                    data["result"]["vectors"] = [[1, 0], [1, 0]]
                return data

            with patch("model_pool_mcp.service._run_step", side_effect=changed):
                out = execute(self.req())
                self.assertEqual(out["error"]["code"], code)
                self.assertFalse(out.get("result"))

    def grouped(self, size=4, minimum=3, mode="reciprocal", **policy):
        return Request(
            capabilities=["align"],
            file_refs=self.refs,
            inputs={
                "alignment_mode": mode,
                "alignment_records": {"size": size, "minimum": minimum},
            },
            policy=policy,
        )

    def test_record_contract(self):
        for size, minimum in ((1, 1), (4, 2), (4, 5), (2, True), ("4", 3), (129, 100)):
            with self.assertRaises(ValueError):
                self.grouped(size, minimum)
        for mode in ("assignment", "cascade", "dual_cosine"):
            with self.assertRaises(ValueError):
                self.grouped(mode=mode)
        with patch("model_pool_mcp.service._run_step") as worker:
            self.assertEqual(
                execute(self.grouped(minimum_quality="qualified"))["error"]["code"],
                "quality_threshold",
            )
            self.text_pair(b"a\nb", b"a\nb", "md")
            self.assertEqual(
                execute(self.grouped(2, 2))["error"]["code"], "unsupported_combination"
            )
            worker.assert_not_called()

    def test_record_boundaries(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for raw in (
                b"a\nb\nc",
                b"a\n\nb\nc",
                b"a\nb\nc\n   \nd",
                b"a\nb\nc\n" + b"d" * 901,
            ):
                self.text_pair(raw, b"d\na\nb\nc")
                req = self.grouped()
                review = preview(req)["planning"]["cost_review"]
                self.assertIn("invalid_input", review["blockers"])
                self.assertEqual(execute(req)["error"]["code"], "invalid_input")
            worker.assert_not_called()

    def record_encoder(self, cap, req, options, **kwargs):
        encoder = options["encoder"]
        if encoder:
            row = self.encode(cap, req, options, **kwargs)
        else:
            row = {"capability": cap, "result": {"representation_id": "one"}}
        row["result"]["vectors"] = [
            [int(x == s) for x in "abcdefgh"] for s in req.inputs.texts
        ]
        return row

    def test_field_votes_and_trace(self):
        self.text_pair(b"a\nb\nc\nd\ne\nf\ng\nh\n", b"h\ng\nf\nd\nc\nb\na\ne")
        with patch(
            "model_pool_mcp.service._run_step", side_effect=self.record_encoder
        ) as worker:
            for mode, workers in [("reciprocal", 2), ("consensus", 4)]:
                req = self.grouped(mode=mode)
                plan = preview(req)["planning"]
                self.assertEqual(plan["alignment_records"], {"minimum": 3, "size": 4})
                self.assertEqual(plan["cost_review"]["alignment"]["records"], [2, 2])
                worker.assert_not_called()
                out = execute(req)
                self.assertEqual(out["status"], "ok", out.get("error"))
                result = out["result"]
                self.assertEqual(
                    result["records"]["links"],
                    [
                        {
                            "source_index": 0,
                            "target_index": 1,
                            "support": 3,
                            "line_pairs": [[1, 7], [2, 6], [3, 5]],
                        },
                        {
                            "source_index": 1,
                            "target_index": 0,
                            "support": 3,
                            "line_pairs": [[6, 3], [7, 2], [8, 1]],
                        },
                    ],
                )
                self.assertEqual(result["records"]["unmatched"], [0, 0])
                self.assertEqual(result["unmatched"], [2, 2])
                self.assertEqual(len(result["alignments"]), 6)
                for hit in result["alignments"]:
                    self.assertEqual(hit["source"]["text"], hit["target"]["text"])
                self.assertEqual(out["execution"]["steps_used"], workers + 1)
                self.assertEqual(worker.call_count, workers)
                self.assertEqual(len(out["evidence"][-1]["depends_on"]), workers)
                worker.reset_mock()
            default = execute(self.req(None, "reciprocal"))["result"]
            self.assertNotIn("records", default)
            self.assertEqual(len(default["alignments"]), 8)

    def test_record_abstention(self):
        self.text_pair(b"a\nb\nc\nd\ne\nf\ng\nh", b"h\ng\nf\nd\nc\nb\na\ne")
        with patch("model_pool_mcp.service._run_step", side_effect=self.record_encoder):
            out = execute(self.grouped(minimum=4))
        self.assertEqual(out["status"], "abstain")
        self.assertEqual(out["error"]["code"], "insufficient_alignment_support")
        self.assertFalse(out.get("result"))
        self.assertEqual(out["execution"]["steps_used"], 3)

    def test_records_in_both_languages(self):
        self.text_pair(b"a\nb\nc\nd", b"c\nd\nb\na")
        with patch("model_pool_mcp.service._run_step", side_effect=self.record_encoder):
            for prompt, label in [
                ("Alinha as passagens", "Registos"),
                ("Align the passages", "Records"),
            ]:
                answer = ask(
                    AskRequest(
                        instruction=prompt,
                        file_refs=self.refs,
                        inputs=self.grouped(2, 2).inputs,
                        presentation="normal",
                    )
                )
                self.assertEqual(answer["status"], "ok", answer.get("error"))
                self.assertIn(label + " 1 ↔ 2 (2/2", answer["answer"])
                self.assertNotIn("source_index", answer["answer"])

    def numbered_encoder(self, cap, req, options, **kwargs):
        texts = [*req.inputs.texts, *options["additional_passages"]]
        return {
            "capability": cap,
            "result": {
                "representation_id": options["encoder"] or "one",
                "vectors": [
                    [int(k == int(text)) for k in range(140)] for text in texts
                ],
            },
        }

    def numbered_pair(self, a, z):
        self.text_pair(*["\n".join(map(str, col)).encode() for col in (a, z)])

    def test_records_across_worker_loads(self):
        # Record size 5 deliberately straddles the 128-passage worker boundary.
        a = list(range(135))
        self.numbered_pair(a, a[130:] + a[:130])
        for mode, workers in [("reciprocal", 4), ("consensus", 8)]:
            req = self.grouped(5, 5, mode, max_steps=workers * 9 // 2 + 1)
            with patch(
                "model_pool_mcp.service._run_step", side_effect=self.numbered_encoder
            ) as worker:
                plan = preview(req)["planning"]["cost_review"]
                self.assertEqual(plan["alignment"]["loads_per_encoder"], [2, 2])
                self.assertEqual(plan["alignment"]["records"], [27, 27])
                self.assertEqual(plan["required_steps"], req.policy.max_steps)
                worker.assert_not_called()
                result = execute(req)
                self.assertEqual(result["status"], "ok", result.get("error"))
                self.assertEqual(worker.call_count, workers)
                self.assertEqual(
                    result["execution"]["steps_used"], req.policy.max_steps
                )
                trace = result["evidence"][-1]
                deps = trace["depends_on"]
                self.assertEqual(len(set(deps)), workers)
                locs = [e["location"] for e in result["evidence"] if e["id"] in deps]
                self.assertEqual(
                    [(v["first_line"], v["passages"]) for v in locs],
                    [(1, 128), (129, 7)] * (workers // 2),
                )
                out = result["result"]
                self.assertEqual(out["records"]["unmatched"], [0, 0])
                self.assertEqual(
                    [
                        (h["source_index"], h["target_index"])
                        for h in out["records"]["links"]
                    ],
                    [(i, (i + 1) % 27) for i in range(27)],
                )
                self.assertEqual(
                    out["records"]["links"][25]["line_pairs"],
                    [[i, i + 5] for i in range(126, 131)],
                )

    def test_records_column_competition_across_loads(self):
        # A duplicate in the second worker invalidates the first worker's match.
        a = list(range(130))
        self.numbered_pair([*a[:-1], 0], a)
        with patch(
            "model_pool_mcp.service._run_step", side_effect=self.numbered_encoder
        ):
            out = execute(self.grouped(2, 2))["result"]
        self.assertEqual(out["tied_best"], [0, 2])
        self.assertEqual(out["records"]["unmatched"], [2, 2])
        self.assertEqual(
            [x["source_index"] for x in out["records"]["links"]], list(range(1, 64))
        )

    def test_records_still_bounded(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            self.numbered_pair(range(256), range(256))
            for req, code in [
                (self.grouped(2, 2, "consensus"), "step_budget"),
                (self.grouped(2, 2, max_steps=32), "step_budget"),
                (self.req(None, "reciprocal"), "input_limit"),
            ]:
                self.assertIn(code, preview(req)["planning"]["cost_review"]["blockers"])
                self.assertEqual(execute(req)["error"]["code"], code)
            self.numbered_pair(range(258), range(128))
            self.assertEqual(
                execute(self.grouped(2, 2))["error"]["code"], "passage_limit"
            )
            worker.assert_not_called()

    def test_column_summary_equals_full_scores(self):
        from model_pool_mcp.search import _best_passage, _ColumnBest

        for n in (1, 2, 3, 4):
            for scores in product(
                (-1.0, 0.48, 0.5, 0.5 + 1e-13, 0.519, 0.521), repeat=n
            ):
                col = _ColumnBest()
                for i, x in enumerate(scores):
                    col.add(i, x)
                for strict in (True, False):
                    self.assertEqual(col.winner(strict), _best_passage(scores, strict))

    def test_record_cost_per_load(self):
        from model_pool_mcp.families import review_cost

        graph = [
            {
                "id": f"embed:{i}",
                "source": i,
                "capability": "embed",
                "condition": "required",
                "comparison": {
                    "shadow_provider": "a",
                    "admissible": [{"id": "a", "observed_latency_ms": 500}],
                },
            }
            for i in (0, 1)
        ]
        out = review_cost(
            graph,
            {"budget_seconds": 1, "max_steps": 64},
            alignment={"batches": [9, 8], "loads_per_encoder": [2, 1]},
        )
        self.assertEqual(out["required_steps"], 17)
        self.assertEqual(out["measured_model_ms"], 1500)
        self.assertEqual(out["blockers"], ["deadline"])
        self.assertEqual([r["calls"] for r in out["participants"]], [2, 1])
