"""An exclusion can only reduce the admitted set, including in an escalation."""

import os
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import Policy, PoolError, Request
from model_pool_mcp.references import grant
from model_pool_mcp.search import _cascade_pairs
from model_pool_mcp.service import execute, preview, resolve

E5 = "e5-small"
MINI = "paraphrase-minilm"


class Cascade(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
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
                "model_pool_mcp.service.installed", return_value={"revision": "e" * 40}
            ),
        ):
            context.start()
            self.addCleanup(context.stop)
        self.refs = []
        for i in range(2):
            path = Path(folder.name) / f"{i}.txt"
            path.write_text(f"{i} a\n{i} b\n{i} c")
            self.refs.append(grant(path)["file_ref"])

    def req(self, **policy):
        return Request(
            capabilities=["align"],
            file_refs=self.refs,
            inputs={"alignment_mode": "cascade"},
            policy=policy,
        )

    def test_denial_only(self):
        with self.assertRaises(ValueError):
            Policy(exclude_models=["../my-model"])
        p = Policy(exclude_models=[E5])
        self.assertEqual(resolve("embed", "multilingual", policy=p)[0]["id"], MINI)
        with (
            patch.dict(os.environ, MODEL_POOL_MINILM_RESEARCH="0"),
            self.assertRaises(PoolError) as err,
        ):
            resolve("embed", "multilingual", policy=p)
        self.assertEqual(err.exception.code, "model_excluded")
        with self.assertRaises(PoolError) as err:
            resolve("embed", "multilingual", policy=p, provider_id=E5)
        self.assertEqual(err.exception.code, "model_excluded")
        with self.assertRaises(PoolError) as err:
            resolve(
                "embed",
                "multilingual",
                policy=Policy(exclude_models=[E5], minimum_quality="qualified"),
            )
        self.assertEqual(err.exception.code, "quality_threshold")

    def test_dependency_exclusion_before_loading(self):
        models = [
            {
                "id": "main",
                "languages": ["en"],
                "capabilities": ["embed"],
                "installable": True,
                "requires": ["child"],
            },
            {"id": "child", "installable": False, "requires": ["shared"]},
        ]
        with (
            patch("model_pool_mcp.service.catalog", return_value=models),
            patch("model_pool_mcp.service.installed") as installed,
        ):
            for name in ("child", "shared"):
                why = []
                with self.assertRaises(PoolError) as err:
                    resolve(
                        "embed",
                        "en",
                        policy=Policy(exclude_models=[name]),
                        rejected=why,
                    )
                self.assertEqual(err.exception.code, "model_excluded")
                self.assertEqual(why, [{"id": "main", "reason": "excluded_dependency"}])
            installed.assert_not_called()

    def test_no_load_on_denied_reciprocal_provider(self):
        req = Request(
            capabilities=["align"],
            file_refs=self.refs,
            inputs={},
            policy={"exclude_models": [E5, MINI]},
        )
        out = execute(req)
        self.assertEqual(out["error"]["code"], "model_excluded")
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertFalse(out.get("result"))

    def test_graph(self):
        req = self.req(exclude_models=[E5])
        nodes = [
            n for n in preview(req)["planning"]["graph"] if n["capability"] == "embed"
        ]
        self.assertEqual([n["provider"]["id"] for n in nodes[:2]], [MINI, MINI])
        for node in nodes[2:]:
            self.assertEqual(node["unavailable"], "model_excluded")
            self.assertEqual(node["condition"], "unresolved_pairs")
            self.assertIn("embed:0", node["depends_on"])
            self.assertIn("embed:1", node["depends_on"])

    def test_failed_admission(self):
        with patch("model_pool_mcp.service._run_step") as worker:
            for policy, code in [
                ({"exclude_models": [E5, MINI]}, "model_excluded"),
                ({"exclude": ["embed"]}, "excluded"),
                ({"risk": "critical"}, "independent_verification_unavailable"),
                ({"minimum_quality": "qualified"}, "quality_threshold"),
                ({"max_steps": 2}, "step_budget"),
            ]:
                with self.subTest(policy=policy):
                    out = execute(self.req(**policy))
                    self.assertEqual(out["error"]["code"], code)
                    self.assertFalse(out.get("result"))
            worker.assert_not_called()

    @staticmethod
    def encode(cap, req, options, *, ambiguous=True, **kwargs):
        encoder = options["encoder"]
        vectors = [[1, 0, 0], [0, 1, 0], [0, 0, 1]]
        if ambiguous and encoder == E5 and req.inputs.texts[0] == "1 a":
            vectors = [[1, 0, 0], [0, 1, 1], [0, 1, 1]]
        return {
            "capability": cap,
            "result": {"representation_id": encoder, "vectors": vectors},
        }

    def test_conditional_recovery(self):
        for policy, reason, calls, pairs in [
            ({}, "reviewed", 4, 3),
            ({"max_steps": 4}, "step_budget", 2, 1),
            ({"exclude_models": [MINI]}, "model_excluded", 2, 1),
            ({"exclude_models": [E5]}, "all_anchored", 2, 3),
        ]:
            with (
                self.subTest(policy=policy),
                patch(
                    "model_pool_mcp.service._run_step", side_effect=self.encode
                ) as worker,
            ):
                req = self.req(**policy)
                cost = preview(req)["planning"]["cost_review"]
                review = cost["with_review"]
                self.assertEqual(review["steps"], 5)
                self.assertEqual(review["fits_steps"], reason != "step_budget")
                if reason in ("step_budget", "model_excluded"):
                    self.assertEqual(review["blockers"], [reason])
                    self.assertNotIn(reason, cost["blockers"])
                if "exclude_models" in policy:
                    self.assertEqual(
                        review["unavailable"],
                        {"second:0": "model_excluded", "second:1": "model_excluded"},
                    )
                    self.assertEqual(cost["selected"]["unavailable"], {})
                worker.assert_not_called()
                out = execute(req)
                self.assertEqual(out["status"], "ok", out.get("error"))
                self.assertEqual(worker.call_count, calls)
                self.assertEqual(out["result"]["review"]["reason"], reason)
                self.assertEqual(
                    out["result"]["review"]["added"], 2 if calls == 4 else 0
                )
                self.assertEqual(len(out["result"]["alignments"]), pairs)
                self.assertEqual(len(out["evidence"][-1]["depends_on"]), calls)
                self.assertEqual(out["execution"]["steps_used"], calls + 1)

    def test_secondary_failure_is_not_an_anchor_success(self):
        def fail(cap, req, options, **kwargs):
            if options["encoder"] == MINI:
                raise PoolError("timeout", "Stop")
            return self.encode(cap, req, options)

        with patch("model_pool_mcp.service._run_step", side_effect=fail):
            out = execute(self.req())
            self.assertEqual(out["error"]["code"], "timeout")
            self.assertFalse(out.get("result"))

    def test_conflict_and_ties(self):
        a = [[1, 0, 0], [0, 1, 0], [0, 0, 0]]
        b = [[0, 1, 0], [1, 0, 0], [0, 0, 0]]
        self.assertEqual(_cascade_pairs(a, b, a), (set(), set(), 2))
        equal = [[1, 1], [1, 1]]
        self.assertEqual(_cascade_pairs(equal, equal, equal), (set(), set(), 0))

    def test_all_two_by_two_orders_and_conflicts(self):
        # A separate oracle uses the only competing row and column in a 2x2
        # table. It does not call either of the production ranking helpers.
        def strict(m):
            return {
                (i, j)
                for i, j in product(range(2), repeat=2)
                if m[i][j] >= 0.5 and m[i][j] - max(m[1 - i][j], m[i][1 - j]) >= 0.02
            }

        def swapped(m):
            return [row[::-1] for row in m]

        options = [(row[:2], row[2:]) for row in product((0, 0.5, 1), repeat=4)]
        for a, b in product(options, repeat=2):
            mean = [
                [(x + y) / 2 for x, y in zip(l, r, strict=True)]
                for l, r in zip(a, b, strict=True)
            ]
            anchors, added, conflicts = _cascade_pairs(a, b, mean)
            first, second = strict(a), strict(b)
            blocked = {
                (i, j) for i, j in first if (1 - i, j) in second or (i, 1 - j) in second
            }
            self.assertEqual(anchors, first - blocked)
            self.assertEqual(conflicts, len(blocked))
            self.assertFalse(added & first)
            matches = first | added
            self.assertEqual(len(matches), len({i for i, _ in matches}))
            self.assertEqual(len(matches), len({j for _, j in matches}))
            for i, j in added:
                self.assertGreaterEqual(mean[i][j], 0.5)
                self.assertNotIn((1 - i, j), second)
                self.assertNotIn((i, 1 - j), second)
            self.assertEqual(
                _cascade_pairs(swapped(a), swapped(b), swapped(mean)),
                (
                    {(i, 1 - j) for i, j in anchors},
                    {(i, 1 - j) for i, j in added},
                    conflicts,
                ),
            )

    def test_incompatible_review_aborts(self):
        def incompatible(cap, req, options, **kwargs):
            output = self.encode(cap, req, options)
            output["result"]["representation_id"] = "same-model"
            return output

        with patch("model_pool_mcp.service._run_step", side_effect=incompatible):
            out = execute(self.req())
            self.assertEqual(out["error"]["code"], "incompatible_model")
            self.assertFalse(out.get("result"))

    def test_assignment_review(self):
        for policy, reason, count in [
            ({}, "reviewed", 4),
            ({"max_steps": 4}, "step_budget", 2),
            ({"exclude_models": [MINI]}, "model_excluded", 2),
            ({"exclude_models": [E5]}, "all_anchored", 2),
            ({"risk": "critical"}, "independent_verification_unavailable", 0),
        ]:
            req = Request(
                capabilities=["align"],
                file_refs=self.refs,
                inputs={"alignment_mode": "assignment"},
                policy=policy,
            )
            with (
                self.subTest(policy=policy),
                patch(
                    "model_pool_mcp.service._run_step", side_effect=self.encode
                ) as worker,
            ):
                if count:
                    graph = preview(req)["planning"]["graph"]
                    self.assertEqual(
                        sum(n["condition"] == "unresolved_pairs" for n in graph), 2
                    )
                out = execute(req)
                self.assertEqual(worker.call_count, count)
                if not count:
                    self.assertEqual(out["error"]["code"], reason)
                    continue
                result = out["result"]
                self.assertEqual(result["review"]["reason"], reason)
                self.assertEqual(result["method"], "assignment")
                hits = result["alignments"]
                self.assertEqual(
                    len(hits), 3 if reason in ("all_anchored", "reviewed") else 1
                )
                for hit in hits:
                    self.assertEqual(
                        hit.get("exchange_loss_micros", 0) > 0, hit["stage"] == "review"
                    )
