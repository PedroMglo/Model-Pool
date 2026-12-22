import os
import unittest
from typing import get_args
from unittest.mock import patch

from model_pool_mcp.catalog import candidate, profile
from model_pool_mcp.contracts import Capability, Policy, PoolError, Request
from model_pool_mcp.families import FAMILY, GROUPS, inventory
from model_pool_mcp.service import WorkerMemory, preview, resolve


class Families(unittest.TestCase):
    def setUp(self):
        self.base = candidate("e5-small")
        self.models = [
            {**self.base, "id": name, "estimated_peak_mib": memory}
            for name, memory in (("fast", 500), ("reviewed", 900), ("absent", 400))
        ]
        for context in (
            patch.dict(
                os.environ,
                MODEL_POOL_RESERVE_MIB="0",
                MODEL_POOL_MAX_ESTIMATED_MIB="1500",
            ),
            patch("model_pool_mcp.service.available_mib", return_value=2000),
            patch("model_pool_mcp.service.catalog", return_value=self.models),
            patch(
                "model_pool_mcp.service.installed",
                side_effect=lambda model: (
                    None if model["id"] == "absent" else {"revision": "a" * 40}
                ),
            ),
            patch(
                "model_pool_mcp.service.profile",
                side_effect=lambda model, *args: {
                    "status": "qualified"
                    if model["id"] == "reviewed"
                    else "experimental",
                    "latency_ms": 10,
                    "samples": 100,
                },
            ),
        ):
            context.start()
            self.addCleanup(context.stop)

    def test_inventory(self):
        self.assertEqual(set(FAMILY), set(get_args(Capability)))
        self.assertEqual(len(FAMILY), sum(map(len, GROUPS.values())))
        providers = inventory(
            [{**self.base, "installed": True, "requires": ["missing"]}]
        )
        self.assertFalse(providers["retrieval"]["embed"]["ready"])

    def test_shadow_never_changes_execution(self):
        req = Request(
            capabilities=["embed"],
            inputs={"texts": ["hello"], "embedding_role": "query"},
            language="pt",
        )
        with patch("model_pool_mcp.service._run_step") as worker:
            node = preview(req)["planning"]["graph"][0]
            worker.assert_not_called()
        self.assertEqual(node["family"], "retrieval")
        self.assertEqual(node["provider"]["id"], "fast")
        self.assertEqual(node["comparison"]["shadow_provider"], "reviewed")
        self.assertIn(
            {"id": "absent", "reason": "unavailable"}, node["comparison"]["rejected"]
        )
        self.assertEqual(
            resolve("embed", "pt", policy=Policy(minimum_quality="qualified"))[0]["id"],
            "reviewed",
        )
        diagnostics = {}
        resolve("embed", "pt", comparison=diagnostics, policy=Policy(max_mib=600))
        self.assertIsNone(diagnostics["shadow_provider"])

    def test_unavailable_and_language(self):
        self.models[0]["languages"] = ["en"]
        self.models[1]["locale"] = "pt-PT"
        reasons = []
        with self.assertRaises(PoolError) as err:
            resolve("embed", "pt", rejected=reasons)
        self.assertEqual(err.exception.code, "model_unavailable")
        self.assertEqual(
            {row["reason"] for row in reasons}, {"language", "locale", "unavailable"}
        )

    def test_no_inherited_quality(self):
        self.assertEqual(
            profile({**self.base, "status": "qualified"}, "embed", "pt", "0" * 40)[
                "status"
            ],
            "experimental",
        )

    def test_video_budget_releases_vision_before_speech(self):
        memory = WorkerMemory()
        self.assertEqual(memory.admit("ocr", self.models[0]), 1012)
        self.assertEqual(memory.admit("transcribe", self.models[1]), 1412)
        self.assertEqual(memory.committed("detect_objects"), 1012)
        self.assertEqual(memory.peak, 1412)
        self.assertEqual(memory.admit("detect_objects", self.models[2]), 1412)
        self.assertEqual(memory.committed("transcribe"), 512)

    def test_preview_combines_models_and_container(self):
        self.models[:] = [
            {**self.base, "id": cap, "capabilities": [cap], "estimated_peak_mib": mib}
            for cap, mib in (("ocr", 500), ("transcribe", 900), ("detect_objects", 600))
        ]
        req = Request(
            capabilities=["analyze_video"],
            inputs={"file_type": "mp4", "file_b64": "AAAA"},
            policy={"max_mib": 1500},
        )
        graph = preview(req)["planning"]["graph"]
        tracks = {r["capability"]: r for r in graph if r["id"].startswith("video:")}
        self.assertEqual(tracks["ocr"]["combined_peak_mib"], 1012)
        self.assertEqual(tracks["transcribe"]["combined_peak_mib"], 1412)
        self.assertEqual(tracks["detect_objects"]["unavailable"], "resource_budget")
        self.assertEqual(
            tracks["detect_objects"]["comparison"]["rejected"][0]["reason"],
            "combined_budget",
        )

    def test_exclusion_applies_at_admission(self):
        with self.assertRaises(PoolError) as err:
            resolve("embed", "en", policy=Policy(exclude=["embed"]))
        self.assertEqual(err.exception.code, "excluded")

    def test_aggregate_cost_uses_whole_request(self):
        from model_pool_mcp.families import review_cost

        graph = [
            {
                "id": name,
                "capability": "embed",
                "condition": "required",
                "comparison": {
                    "admissible": [{"id": "measured", "observed_latency_ms": 520}],
                    "shadow_provider": "measured",
                },
            }
            for name in ("left", "right")
        ]
        graph.extend(
            [
                {"id": "align", "capability": "align", "condition": "required"},
                {"id": "fallback", "capability": "rerank", "condition": "uncertain"},
            ]
        )
        result = review_cost(graph, {"budget_seconds": 1, "max_steps": 2})
        self.assertEqual(result["measured_model_ms"], 1040)
        self.assertEqual(result["remaining_steps"], 0)
        self.assertEqual(result["blockers"], ["step_budget", "deadline"])
        self.assertEqual(result["conditional"], ["fallback"])
        self.assertEqual(result["unmeasured"], ["align"])
        graph[0]["capability"] = "extract_entities"
        result = review_cost(graph, {"budget_seconds": 2, "max_steps": 6}, 3)
        self.assertEqual(result["measured_model_ms"], 2080)
        self.assertEqual(result["required_steps"], 5)
        self.assertEqual(result["remaining_steps"], 1)

    def test_cost_order_only_in_preview(self):
        req = Request(
            capabilities=["embed"],
            inputs={"texts": ["bom dia"], "embedding_role": "query"},
            language="pt",
        )

        def timing(m, *_):
            return {
                "status": "preferred" if m["id"] == "fast" else "qualified",
                "latency_ms": 600 if m["id"] == "fast" else 300,
                "samples": 40,
            }

        with patch("model_pool_mcp.service.profile", side_effect=timing):
            plan = preview(req)["planning"]
            active = plan["cost_review"]["selected"]
            self.assertEqual(active["profiled_ms"], 600)
            self.assertEqual(active["participants"][0]["provider"], "fast")
            self.assertEqual(plan["cost_review"]["measured_model_ms"], 300)
            self.assertEqual(plan["graph"][0]["provider"]["id"], "fast")
            self.assertEqual(
                plan["graph"][0]["comparison"]["shadow_provider"], "reviewed"
            )
            self.assertEqual(resolve("embed", "pt")[0]["id"], "fast")
            req.policy.minimum_quality = "preferred"
            self.assertEqual(
                preview(req)["planning"]["cost_review"]["measured_model_ms"], 600
            )
        with patch(
            "model_pool_mcp.service.profile",
            return_value={"status": "qualified", "latency_ms": 0, "samples": 50},
        ):
            plan = preview(req)["planning"]
            self.assertIsNone(plan["cost_review"]["measured_model_ms"])
            self.assertEqual(
                plan["cost_review"]["blockers"], ["missing_qualified_provider"]
            )

    def test_selected_missing_or_unavailable(self):
        req = Request(
            capabilities=["embed"],
            inputs={"texts": ["hello"], "embedding_role": "query"},
        )
        for ms, samples in ((None, 1), (0, 1), (7, 0), (7, -1), (True, 1), (7, True)):
            with (
                self.subTest(ms=ms, samples=samples),
                patch(
                    "model_pool_mcp.service.profile",
                    return_value={
                        "status": "qualified",
                        "latency_ms": ms,
                        "samples": samples,
                    },
                ),
            ):
                cost = preview(req)["planning"]["cost_review"]
                self.assertIsNone(cost["measured_model_ms"])
                self.assertIsNone(cost["selected"]["profiled_ms"])
                self.assertEqual(cost["selected"]["missing_profile"], ["embed"])
        req.policy.max_mib = 300
        active = preview(req)["planning"]["cost_review"]["selected"]
        self.assertEqual(active["unavailable"], {"embed": "resource_budget"})
        self.assertEqual(active["missing_profile"], [])
        self.assertIsNone(active["profiled_ms"])

    def test_selected_revision_batches_and_partial_deadline(self):
        from model_pool_mcp.families import review_cost

        graph = [
            {
                "id": f"embed:{i}",
                "source": i,
                "capability": "embed",
                "condition": "required",
                "provider": {"id": "a", "revision": revision},
                "comparison": {
                    "admissible": [
                        {
                            "id": "a",
                            "revision": "current",
                            "samples": 2,
                            "status": "experimental",
                            "observed_latency_ms": 510,
                        }
                    ]
                },
            }
            for i, revision in enumerate(("current", "other"))
        ]
        cost = review_cost(
            graph,
            {"budget_seconds": 1, "max_steps": 32},
            alignment={"batches": [9, 8], "loads_per_encoder": [2, 1]},
        )
        active = cost["selected"]
        self.assertEqual(cost["required_steps"], 17)
        self.assertIsNone(cost["measured_model_ms"])
        self.assertEqual(active["profiled_ms"], 1020)
        self.assertTrue(active["deadline_risk"])
        self.assertEqual(active["missing_profile"], ["embed:1"])
        self.assertEqual(active["participants"][0]["units"], 2)
        self.assertEqual(active["participants"][0]["status"], "experimental")

    def chain(self):
        main, independent = self.models[:2]
        main["requires"] = ["parent"]
        self.models.extend(
            {**self.base, "id": name, "capabilities": [], "requires": deps}
            for name, deps in (("parent", ["leaf"]), ("leaf", []))
        )
        return main, independent

    def snapshot(self):
        return inventory(
            [{**m, "installed": m["id"] != "absent"} for m in self.models]
        )["retrieval"]["embed"]["ready"]

    def test_dependency_faults_fall_back_before_admission(self):
        self.chain()
        parent, leaf = self.models[-2:]
        for fault in (
            "uninstalled",
            "unknown",
            "disabled",
            "cycle",
            "self",
            "unsupported",
        ):
            with self.subTest(fault=fault), patch.dict(parent), patch.dict(leaf):
                if fault in ("uninstalled", "unknown"):
                    parent["requires"] = [
                        "absent" if fault == "uninstalled" else "missing"
                    ]
                elif fault == "disabled":
                    leaf["status"] = "disabled"
                elif fault == "unsupported":
                    leaf["installable"] = False
                else:
                    leaf["requires"] = ["leaf" if fault == "self" else "parent"]
                self.assertEqual(self.snapshot(), ["reviewed"])
                denied = []
                diagnostics = {}
                result, _ = resolve(
                    "embed", "pt", rejected=denied, comparison=diagnostics
                )
                self.assertEqual(result["id"], "reviewed")
                self.assertIn({"id": "fast", "reason": "unavailable"}, denied)
                self.assertEqual(
                    [x["id"] for x in diagnostics["admissible"]], ["reviewed"]
                )
                with self.assertRaises(PoolError) as err:
                    resolve("embed", "pt", provider_id="fast")
                self.assertEqual(err.exception.code, "model_unavailable")

    def test_dependency_closure_and_budget(self):
        main, _ = self.chain()
        main["requires"].append("leaf")
        comparison = {}
        model, _ = resolve("embed", "pt", comparison=comparison)
        self.assertEqual(model["requires"], ["leaf", "parent"])
        self.assertEqual(main["requires"], ["parent", "leaf"])
        self.assertEqual(comparison["admissible"][0]["dependencies"], model["requires"])
        self.assertEqual(self.snapshot(), ["fast", "reviewed"])
        self.models[-1]["status"] = "disabled"
        with self.assertRaises(PoolError) as err:
            resolve("embed", "pt", policy=Policy(max_mib=700))
        self.assertEqual(err.exception.code, "resource_budget")

    def test_provision_closure(self):
        from model_pool_mcp.provision import expand

        self.chain()
        with patch("model_pool_mcp.provision.catalog", return_value=self.models):
            self.assertEqual(expand(["fast", "leaf"]), ["leaf", "parent", "fast"])
            self.models[-1]["requires"] = ["parent"]
            with self.assertRaises(PoolError) as err:
                expand(["fast"])
            self.assertEqual(err.exception.code, "invalid_config")

    def test_denial_cost_is_measured_before_start(self):
        from model_pool_mcp.service import execute

        for changes, code in [
            ({"max_mib": 300}, "resource_budget"),
            ({"minimum_quality": "preferred"}, "quality_threshold"),
            ({"exclude_models": ["fast", "reviewed", "absent"]}, "model_excluded"),
            ({"exclude_models": ["fast", "reviewed"]}, "model_unavailable"),
        ]:
            with (
                self.subTest(code=code),
                patch("model_pool_mcp.service.subprocess.Popen") as worker,
            ):
                req = Request(
                    capabilities=["embed"],
                    inputs={"texts": ["ola"], "embedding_role": "query"},
                    language="pt",
                    policy=changes,
                )
                out = execute(req)
                self.assertEqual(out["error"]["code"], code)
                self.assertEqual(out["execution"]["models_loaded"], 0)
                self.assertEqual(out["execution"]["steps_used"], 1)
                worker.assert_not_called()

    def test_worker_error_code_is_not_proof_of_zero_cost(self):
        from model_pool_mcp.service import execute

        for code in ("model_unavailable", "quality_threshold", "model_excluded"):
            req = Request(
                capabilities=["embed"],
                inputs={"texts": ["ola"], "embedding_role": "query"},
                language="pt",
            )
            with (
                self.subTest(code=code),
                patch(
                    "model_pool_mcp.service._run_step",
                    side_effect=PoolError(code, "worker"),
                ),
            ):
                out = execute(req)
                self.assertEqual(out["error"]["code"], code)
                self.assertIsNone(out["execution"]["models_loaded"])

    def test_partial_admission_keeps_earlier_cost(self):
        from model_pool_mcp import service
        from model_pool_mcp.service import execute

        req = Request(
            capabilities=["embed", "extract_entities"],
            inputs={"texts": ["ola"], "embedding_role": "query", "labels": ["person"]},
            language="pt",
            allow_partial=True,
        )
        real = service._run_step

        def step(cap, *args, **kwargs):
            if cap == "embed":
                return {
                    "capability": cap,
                    "provenance": {"model": "fast"},
                    "result": {"vectors": [[1.0, 2.0]], "representation_id": "test"},
                }
            return real(cap, *args, **kwargs)

        with patch("model_pool_mcp.service._run_step", side_effect=step):
            out = execute(req)
            self.assertEqual(out["status"], "partial", out.get("error"))
            self.assertEqual(out["execution"]["models_loaded"], 1)
            self.assertEqual(out["execution"]["steps_used"], 2)
