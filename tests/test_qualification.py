import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from model_pool_mcp.qualification import (
    Budget,
    Decisions,
    Experiment,
    Resources,
    Scope,
    SelectionLimits,
    compare,
    report,
    review,
    seal,
    select,
    select_for_transfer,
    select_with_stress,
)
from model_pool_mcp.tradeoff import TradeoffLimits, tradeoff, tradeoff_report


def experiment(origin="one", name="candidate", **changes):
    scope = Scope(
        protocol=seal("test"),
        dataset=seal(origin),
        partition=seal([origin, "test"]),
        origin=origin,
        split="evaluation",
        capability="verify_claim",
        language="pt",
        domain="claims",
        difficulty="2",
        risk="critical",
        hardware=seal("cpu"),
        budget=Budget(seconds=2, case_seconds=10, mib=512, threads=1, steps=3),
        channel="analyze",
        eligible=120,
        universe=150,
    )
    decisions = Decisions(
        accepted=100,
        correct=98,
        verified=100,
        unambiguous=100,
        selected_correctly=95,
        traced=120,
        failures=0,
        forbidden_operations=0,
        deterministic_model_calls=0,
        exact_generation=0,
        downloads=0,
        leaks=0,
        empty_successes=0,
        budget_violations=0,
    )
    resources = Resources(p50_ms=10.0, p95_ms=25.0, max_rss_kib=100, total_ms=1960.0)
    return Experiment(
        **{
            "scope": scope,
            "configuration": name,
            "configuration_sha256": seal(name),
            "engine": seal("engine"),
            "evaluator": seal("evaluator"),
            "evidence": seal([origin, name]),
            "metric": "accuracy",
            "direction": "max",
            "score": 0.98 if name == "candidate" else 0.96,
            "cases": 120,
            "decisions": decisions,
            "resources": resources,
            "preregistration": seal(origin),
            **changes,
        }
    )


def pair(origin):
    return experiment(origin, "control"), experiment(origin)


class Qualification(unittest.TestCase):
    def test_local_report(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = []
            for row in (*pair("a"), *pair("b")):
                path = Path(temp) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(path)
            self.assertTrue(report(paths)["review"]["ready_for_review"])
            self.assertNotIn("review", report(paths[:1]))
            with self.assertRaises(ValueError):
                report(paths[:3])
            with self.assertRaises(ValueError):
                report(paths * 2)
            paths[0].write_text("private")
            with self.assertRaisesRegex(ValueError, "^Invalid experiment record$"):
                report(paths)

    def test_independent_repeat_for_same_target(self):
        a, b = pair("a")
        self.assertAlmostEqual(compare(a, b), 0.02)
        self.assertFalse(review([(a, b)])["ready_for_review"])
        self.assertTrue(review([(a, b), pair("b")])["ready_for_review"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            review([(a, b), (a, b)])
        low = experiment(score=0.93)
        self.assertIn(
            "no_gain", review([(experiment(name="control"), low)])["blockers"]
        )
        self.assertLess(
            compare(
                experiment(name="control", direction="min"), experiment(direction="min")
            ),
            0,
        )

    def test_reject_mixed_populations_and_budgets(self):
        a, b = pair("a")
        for patch in (
            {"language": "en"},
            {"risk": "standard"},
            {"channel": "ask"},
            {"partition": seal("other")},
            {"budget": None},
            {"budget": b.scope.budget.model_copy(update={"mib": 2048})},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                compare(a, experiment("a", scope=b.scope.model_copy(update=patch)))
        with self.assertRaises(ValueError):
            compare(b, b)

    def test_comparison_audits_both_sides(self):
        baseline, upgraded = pair("a")
        for field in ("downloads", "leaks", "forbidden_operations", "empty_successes"):
            bad = baseline.model_copy(
                update={"decisions": baseline.decisions.model_copy(update={field: 1})}
            )
            audit = review([(bad, upgraded), pair("b")])
            self.assertFalse(audit["ready_for_review"])
            self.assertIn(f"control_{field}", audit["blockers"])
        changed = baseline.decisions.model_copy(update={"unambiguous": 101})
        audit = review([(baseline.model_copy(update={"decisions": changed}), upgraded)])
        self.assertIn("selection_population_mismatch", audit["blockers"])
        for key, value in (
            ("seconds", 1201),
            ("mib", 65537),
            ("steps", 65),
            ("threads", 17),
        ):
            budget = baseline.scope.budget.model_copy(
                update={key: value, "case_seconds": 2000}
            )
            scope = baseline.scope.model_copy(update={"budget": budget})
            self.assertIn("budget_ceiling", experiment(scope=scope).blockers())

    def test_cost_differences_keep_unknowns(self):
        baseline, upgraded = pair("a")
        lower = upgraded.resources.model_copy(
            update={"total_ms": 980.0, "max_rss_kib": 120}
        )
        audit = review([(baseline, upgraded.model_copy(update={"resources": lower}))])
        cost = audit["paired_costs"][0]
        self.assertEqual(cost["total_ms_delta"], -980)
        self.assertEqual(cost["ms_per_correct_delta"], -10)
        self.assertEqual(cost["peak_kib_delta"], 20)
        audit = review([(baseline, upgraded.model_copy(update={"resources": None}))])
        self.assertIsNone(audit["paired_costs"][0]["ms_per_correct_delta"])

    def test_precision_denominator_and_cost(self):
        row = experiment()
        self.assertEqual(row.summary()["precision"], 0.98)
        self.assertEqual(row.summary()["ms_per_correct"], 20)
        self.assertEqual(row.summary()["eligibility"], 0.8)
        self.assertEqual(row.summary()["coverage"], 100 / 120)
        empty = experiment(
            decisions=row.decisions.model_copy(
                update={"accepted": 0, "correct": 0, "verified": 0}
            )
        )
        self.assertIsNone(empty.summary()["precision"])
        self.assertIn("precision", empty.blockers())
        self.assertIn("missing_audit", experiment(decisions=None).blockers())

    def test_fails_closed(self):
        row = experiment()
        for key, bad in (
            ("leaks", 1),
            ("downloads", 1),
            ("verified", 99),
            ("traced", 119),
            ("selected_correctly", 94),
            ("correct", 97),
            ("exact_generation", 1),
            ("empty_successes", 1),
            ("budget_violations", 1),
            ("deterministic_model_calls", 1),
            ("forbidden_operations", 1),
        ):
            with self.subTest(key=key):
                self.assertTrue(
                    experiment(
                        decisions=row.decisions.model_copy(update={key: bad})
                    ).blockers()
                )
        for patch in ({"split": "dev"}, {"channel": "component"}, {"hardware": None}):
            self.assertTrue(
                experiment(scope=row.scope.model_copy(update=patch)).blockers()
            )
        for change in (
            {"cases": 99},
            {"score": float("inf")},
            {"prompt": "private"},
            {"configuration": "file:///home/user"},
        ):
            with self.assertRaises(ValidationError):
                experiment(**change)

    def test_execution_failure_is_not_an_abstention(self):
        for index, code in enumerate(
            ("control_execution_failure", "execution_failure")
        ):
            pairs = [pair("a"), pair("b")]
            changed = list(pairs[0])
            d = changed[index].decisions.model_copy(update={"failures": 1})
            changed[index] = changed[index].model_copy(update={"decisions": d})
            self.assertEqual(changed[index].decisions.precision, 0.98)
            audit = review([tuple(changed), pairs[1]])
            self.assertFalse(audit["ready_for_review"])
            self.assertIn(code, audit["blockers"])
            self.assertTrue(review(pairs)["ready_for_review"])

    def test_cross_origin_evaluator_drift(self):
        second = tuple(
            r.model_copy(update={"evaluator": seal("changed")}) for r in pair("b")
        )
        self.assertAlmostEqual(compare(*second), 0.02)
        report = review([pair("a"), second])
        self.assertFalse(report["ready_for_review"])
        self.assertIn("mixed_evaluators", report["blockers"])
        self.assertEqual(report["gains"], [None, None])

    def test_impossible_elapsed_time(self):
        with self.assertRaises(ValidationError):
            Resources(p50_ms=10, p95_ms=25, total_ms=24, max_rss_kib=100)
        control, candidate = pair("a")
        empty = Resources(p50_ms=0, p95_ms=0, total_ms=0, max_rss_kib=100)
        for side in ("control", "candidate"):
            bad = [
                r.model_copy(update={"resources": empty})
                if r.configuration == side
                else r
                for r in (control, candidate)
            ]
            check = review([tuple(bad), pair("b")])
            self.assertFalse(check["ready_for_review"])
            self.assertIn(
                "missing_control_cost" if side == "control" else "missing_cost",
                check["blockers"],
            )


class OfflineSelection(unittest.TestCase):
    def setUp(self):
        self.limits = SelectionLimits(minimum_coverage=0.8, score_limit=0.96)
        self.rows = []
        for origin in ("a", "b"):
            control, candidate = pair(origin)
            self.rows.extend(
                [
                    control,
                    candidate.model_copy(
                        update={
                            "resources": candidate.resources.model_copy(
                                update={"total_ms": 2000.0}
                            )
                        }
                    ),
                ]
            )

    def diagnostics(self):
        return [
            row.model_copy(
                update={
                    "scope": row.scope.model_copy(
                        update={
                            "split": "diagnostic",
                            "partition": seal(["stress", row.scope.origin]),
                        }
                    ),
                    "evidence": seal(["stress", row.key]),
                }
            )
            for row in self.rows
        ]

    def losses(self):
        return [
            row.model_copy(
                update={
                    "direction": "min",
                    "metric": "mean_loss",
                    "score": 0.5 if row.configuration == "control" else 0.25,
                }
            )
            for row in self.rows + self.diagnostics()
        ]

    def transfer_rows(self):
        self.rows.extend(pair("c"))
        return self.rows + self.diagnostics()

    def test_transfer_stable_with_local_cost_regret(self):
        rows = self.transfer_rows()
        rows[4] = rows[4].model_copy(
            update={
                "resources": rows[4].resources.model_copy(update={"total_ms": 1975.0})
            }
        )
        result = select_for_transfer(rows, self.limits)
        self.assertEqual(result, select_for_transfer(reversed(rows), self.limits))
        self.assertEqual(result["choice"], "control")
        self.assertFalse(result["promotion"])
        self.assertEqual(set(result["transfer"]), {"a", "b", "c"})
        fold = result["transfer"]["c"]
        self.assertEqual(fold["choice"], "control")
        self.assertEqual(fold["fastest_eligible"], "candidate")
        self.assertEqual(fold["excess_ms"], 15)
        self.assertEqual(fold["outcome"], "pass")
        self.assertEqual(result["options"]["control"]["total_ms"], 5895)
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / (r.key + ".json") for r in rows]
            for path, row in zip(paths, rows, strict=True):
                path.write_text(row.model_dump_json())
            actual = report(paths, selection=self.limits.model_dump(), transfer=True)
            self.assertEqual(result, actual["selection"])

    def test_transfer_hides_the_diagnostic_too(self):
        rows = self.transfer_rows()
        held = rows[10]
        rows[10] = held.model_copy(
            update={"decisions": held.decisions.model_copy(update={"verified": 99})}
        )
        result = select_for_transfer(rows, self.limits)
        self.assertEqual(result["stress_choice"], "candidate")
        self.assertIsNone(result["choice"])
        self.assertEqual(result["reason"], "transfer_failure")
        fold = result["transfer"]["c"]
        self.assertEqual(fold["choice"], "control")
        self.assertEqual(fold["outcome"], "fail")
        self.assertEqual(fold["issues"], ["stress.verification"])
        self.assertIsNone(fold["excess_ms"])

    def test_transfer_rejects_reversals_with_passing_methods(self):
        rows = self.transfer_rows()
        rows[4] = rows[4].model_copy(
            update={
                "resources": rows[4].resources.model_copy(update={"total_ms": 2030.0})
            }
        )
        result = select_for_transfer(rows, self.limits)
        self.assertEqual(result["stress_choice"], "control")
        self.assertEqual(result["reason"], "unstable_choice")
        self.assertIsNone(result["choice"])
        self.assertTrue(
            all(f["outcome"] == "pass" for f in result["transfer"].values())
        )

    def test_transfer_needs_three_origins_and_complete_pairs(self):
        result = select_for_transfer(self.rows + self.diagnostics(), self.limits)
        self.assertEqual(result["reason"], "insufficient_transfer_origins")
        self.assertIsNone(result["choice"])
        self.assertEqual(result["transfer"], {})
        rows = self.transfer_rows()
        for bad in [rows[:-1], rows + [rows[-1]]]:
            with self.assertRaises(ValueError):
                select_for_transfer(bad, self.limits)

    def test_transfer_keeps_abstentions_and_missing_cost_visible(self):
        rows = self.transfer_rows()
        for i in (0, 1, 3):
            rows[i] = rows[i].model_copy(update={"resources": None})
        result = select_for_transfer(rows, self.limits)
        self.assertIsNone(result["choice"])
        self.assertIsNone(result["stress_choice"])
        self.assertEqual(result["reason"], "no_eligible_configuration")
        self.assertIsNone(result["transfer"]["a"]["held_ms"])
        self.assertEqual(result["transfer"]["a"]["outcome"], "fail")
        self.assertEqual(result["transfer"]["b"]["outcome"], "missed")
        self.assertIsNone(result["transfer"]["b"]["choice"])
        for i in (2, 4, 5):
            rows[i] = rows[i].model_copy(update={"resources": None})
        result = select_for_transfer(rows, self.limits)
        self.assertTrue(
            all(f["outcome"] == "defer" for f in result["transfer"].values())
        )

    def priced(self, price=2):
        return TradeoffLimits(
            **self.limits.model_dump(),
            mean_loss_metric="mean_loss",
            ms_per_loss_unit=price,
        )

    def test_tradeoff_counts_only_original_workload(self):
        rows = self.losses()
        result = tradeoff(rows, self.priced())
        self.assertEqual(result, tradeoff(reversed(rows), self.priced()))
        self.assertFalse(result["promotion"])
        self.assertEqual(result["choice"], "candidate")
        self.assertEqual(result["fastest_choice"], "control")
        option = result["options"]["candidate"]
        self.assertEqual(option["net_ms"], 40)
        self.assertEqual(
            option["vs_fastest"]["a"]["diagnostic"],
            {
                "loss_saved": 30,
                "extra_ms": 40,
                "net_ms": 20,
                "acceptable": True,
                "cases": 120,
            },
        )
        self.assertEqual(tradeoff(rows, self.priced(1))["choice"], "control")
        self.assertEqual(tradeoff(rows, self.priced(40 / 30))["choice"], "control")

    def test_tradeoff_checks_every_origin_and_diagnostic(self):
        for i in (1, 7):
            rows = self.losses()
            rows[i] = rows[i].model_copy(update={"score": 0.375})
            result = tradeoff(rows, self.priced())
            option = result["options"]["candidate"]
            self.assertGreater(option["net_ms"], 0)
            self.assertEqual(result["choice"], "control")
            self.assertEqual(
                option["tradeoff_veto"], {rows[i].scope.origin: [rows[i].scope.split]}
            )

    def test_tradeoff_no_replication_or_missing_audit(self):
        rows = self.losses()
        single = tradeoff(rows[:2] + rows[4:6], self.priced())
        self.assertIsNone(single["choice"])
        self.assertEqual(single["reason"], "no_replication")
        rows[7] = rows[7].model_copy(update={"decisions": None})
        result = tradeoff(rows, self.priced(5000))
        self.assertEqual(result["choice"], "control")
        self.assertNotIn("vs_fastest", result["options"]["candidate"])

    def test_tradeoff_rejects_bad_price_or_metric(self):
        for price in (-1, 0, True, "1", float("inf")):
            with self.assertRaises(ValidationError):
                self.priced(price)
        rows = self.losses()
        for patch in ({"score": -1}, {"metric": "average_cost"}, {"direction": "max"}):
            with self.assertRaises(ValueError):
                tradeoff([r.model_copy(update=patch) for r in rows], self.priced())
        with self.assertRaises(ValueError):
            tradeoff(rows, self.priced(1e308))

    def test_tradeoff_report_is_bound_to_records(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for row in self.losses():
                path = Path(folder) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(path)
            limits = self.priced().model_dump()
            result = tradeoff_report(paths, limits)
            self.assertEqual(result["selection"]["choice"], "candidate")
            with self.assertRaises(ValueError):
                tradeoff_report(paths + paths[:1], limits)
            paths[-1].write_bytes(paths[0].read_bytes())
            with self.assertRaises(ValueError):
                tradeoff_report(paths, limits)

    def test_stress_veto_and_fallback(self):
        extra = self.diagnostics()
        for i in [0, 1]:
            d = extra[i].decisions.model_copy(update={"correct": 97})
            extra[i] = extra[i].model_copy(update={"decisions": d})
            rows = self.rows + extra
            result = select_with_stress(rows, self.limits)
            self.assertEqual(result, select_with_stress(reversed(rows), self.limits))
            self.assertEqual(result["evaluation_choice"], "control")
            self.assertEqual(result["choice"], "candidate" if i == 0 else None)
            self.assertEqual(result["reason"], None if i == 0 else "stress_veto")
            self.assertEqual(
                result["options"]["control"]["rejected"], {"a": ["stress.precision"]}
            )
            self.assertFalse(result["promotion"])
            self.assertEqual(
                result["options"]["control"]["stress_records"]["a"], extra[0].key
            )

    def test_stress_does_not_create_replication_or_lower_evaluation_cost(self):
        extra = self.diagnostics()
        resources = extra[0].resources.model_copy(update={"total_ms": 200000.0})
        extra[0] = extra[0].model_copy(update={"resources": resources})
        out = select_with_stress(self.rows[:2] + extra[:2], self.limits)
        self.assertEqual(out["reason"], "no_replication")
        self.assertIsNone(out["choice"])
        out = select_with_stress(self.rows + extra, self.limits)
        self.assertEqual(out["choice"], "control")
        self.assertEqual(out["options"]["control"]["total_ms"], 3920)
        self.assertEqual(out["options"]["control"]["stress_total_ms"], 201960)
        rejected = [r.model_copy(update={"score": 0.0}) for r in self.rows]
        out = select_with_stress(rejected + extra, self.limits)
        self.assertIsNone(out["choice"])
        self.assertEqual(out["reason"], "no_eligible_configuration")

    def test_stress_checks_each_partition(self):
        extra = self.diagnostics()
        first = extra[0]
        limits = SelectionLimits(
            minimum_coverage=0.8, score_limit=0.96, max_p95_ms=30, max_peak_mib=1
        )
        for patch, reason in (
            ({"score": 0.95}, "score_limit"),
            ({"resources": None}, "missing_cost"),
            (
                {"resources": first.resources.model_copy(update={"p95_ms": 31})},
                "latency_limit",
            ),
            (
                {"resources": first.resources.model_copy(update={"max_rss_kib": 1025})},
                "memory_limit",
            ),
            (
                {"decisions": first.decisions.model_copy(update={"verified": 99})},
                "verification",
            ),
            (
                {"decisions": first.decisions.model_copy(update={"traced": 119})},
                "trace",
            ),
            (
                {"decisions": first.decisions.model_copy(update={"leaks": None})},
                "missing_audit",
            ),
            (
                {"decisions": first.decisions.model_copy(update={"downloads": 1})},
                "downloads",
            ),
            (
                {
                    "decisions": first.decisions.model_copy(
                        update={"correct": 90, "accepted": 90, "verified": 90}
                    )
                },
                "coverage_limit",
            ),
        ):
            out = select_with_stress(
                self.rows + [first.model_copy(update=patch), *extra[1:]], limits
            )
            self.assertIn(
                "stress." + reason, out["options"]["control"]["rejected"]["a"]
            )
            self.assertEqual(out["choice"], "candidate")

    def test_stress_rejects_unpaired_comparisons(self):
        extra = self.diagnostics()

        def altered(key, value):
            return [r.model_copy(update={key: value}) for r in extra]

        def changed_scope(key, value):
            return [
                extra[i].model_copy(
                    update={"scope": extra[i].scope.model_copy(update={key: value})}
                )
                for i in (0, 1)
            ] + extra[2:]

        for bad in (
            [],
            extra[:-1],
            extra[:2],
            extra + [extra[0]],
            changed_scope("partition", self.rows[2].scope.partition),
            changed_scope("dataset", seal("new source")),
            changed_scope("universe", 151),
            changed_scope("split", "dev"),
            altered("engine", seal("new engine")),
            altered("evaluator", seal("new judge")),
            altered("preregistration", None),
            altered("metric", "loss"),
            [
                extra[0].model_copy(update={"evidence": self.rows[2].evidence}),
                *extra[1:],
            ],
            [
                r.model_copy(update={"configuration_sha256": seal("new")})
                if i % 2
                else r
                for i, r in enumerate(extra)
            ],
        ):
            with self.assertRaises(ValueError):
                select_with_stress(self.rows + bad, self.limits)

    def test_least_cost_satisfying_every_origin(self):
        report = select(self.rows, self.limits)
        self.assertEqual(report, select(reversed(self.rows), self.limits))
        self.assertEqual(report["choice"], "control")
        self.assertEqual(report["mode"], "offline_only")
        self.assertEqual(report["options"]["control"]["total_ms"], 3920)
        self.assertEqual(report["options"]["candidate"]["rejected"], {})
        self.assertEqual(report["target"]["risk"], "critical")
        self.assertNotIn("ready_for_review", report)
        for i in [0, 2]:
            self.rows[i] = self.rows[i].model_copy(update={"score": 0.9})
            self.assertEqual(select(self.rows, self.limits)["choice"], "candidate")
        self.assertEqual(select(self.rows[:2], self.limits)["reason"], "no_replication")

    def test_direction_cost_and_cli_report(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = []
            for row in self.rows:
                row = row.model_copy(update={"direction": "min"})
                path = Path(temp) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(path)
            limits = {
                "minimum_coverage": 0.8,
                "score_limit": 0.96,
                "max_p95_ms": 25,
                "max_peak_mib": 1,
            }
            result = report(paths, selection=limits)
            self.assertNotIn("review", result)
            self.assertEqual(result["selection"]["choice"], "control")
            self.assertIn(
                "score_limit",
                result["selection"]["options"]["candidate"]["rejected"]["a"],
            )
            for k, v in [
                ("minimum_coverage", 0.84),
                ("score_limit", 0.95),
                ("max_p95_ms", 24),
            ]:
                blocked = report(paths, selection={**limits, k: v})["selection"]
                self.assertEqual(blocked["reason"], "no_eligible_configuration")
                self.assertIsNone(blocked["choice"])
            for k, v in [
                ("minimum_coverage", 0),
                ("score_limit", float("nan")),
                ("max_p95_ms", 0),
                ("max_peak_mib", True),
                ("unknown", 1),
            ]:
                with self.assertRaises(ValidationError):
                    report(paths, selection={**limits, k: v})

    def test_critical_safety_and_measurement_veto(self):
        row = self.rows[0]
        for patch, reason in [
            ({"resources": None}, "missing_cost"),
            (
                {"resources": row.resources.model_copy(update={"max_rss_kib": 1025})},
                "memory_limit",
            ),
            ({"decisions": None}, "missing_audit"),
            *[
                ({"decisions": row.decisions.model_copy(update={field: value})}, why)
                for field, value, why in (
                    ("verified", 99, "verification"),
                    ("correct", 97, "precision"),
                    ("leaks", 1, "leaks"),
                    ("traced", 119, "trace"),
                    ("selected_correctly", 94, "selection"),
                )
            ],
        ]:
            with self.subTest(reason=reason):
                result = select(
                    [row.model_copy(update=patch), *self.rows[1:]],
                    SelectionLimits(
                        minimum_coverage=0.8, score_limit=0.96, max_peak_mib=1
                    ),
                )
                self.assertEqual(result["choice"], "candidate")
                self.assertIn(reason, result["options"]["control"]["rejected"]["a"])
        unregistered = [
            r.model_copy(update={"preregistration": None}) for r in self.rows
        ]
        result = select(unregistered, self.limits)
        self.assertIsNone(result["choice"])
        self.assertIn(
            "no_independent_evaluation", result["options"]["control"]["rejected"]["a"]
        )

    def test_missing_audit_cannot_mask_mismatched_selection_counts(self):
        incomplete = [experiment(k, "absent", decisions=None) for k in ("a", "b")]
        rows = [*incomplete, *self.rows]
        result = select(rows, self.limits)
        self.assertEqual(result["choice"], "control")
        self.assertIn("missing_audit", result["options"]["absent"]["rejected"]["a"])
        for n in (101, None):
            d = rows[-1].decisions.model_copy(
                update={
                    "unambiguous": n,
                    "selected_correctly": None if n is None else 99,
                }
            )
            bad = [*rows[:-1], rows[-1].model_copy(update={"decisions": d})]
            with self.assertRaisesRegex(ValueError, "population mismatch"):
                select(reversed(bad), self.limits)

    def test_mixed_or_repeated_observations(self):
        a, b, c, d = self.rows
        for rows in [
            [],
            [a, c],
            [a, a, b, c, d],
            [a, b, c],
            [a, b, c, d.model_copy(update={"preregistration": None})],
            [a, b, c, d.model_copy(update={"configuration_sha256": seal("other")})],
            [a, b, c, d.model_copy(update={"evidence": a.evidence})],
            [
                a,
                b,
                c,
                d.model_copy(
                    update={
                        "decisions": d.decisions.model_copy(update={"unambiguous": 101})
                    }
                ),
            ],
        ]:
            with self.assertRaises(ValueError):
                select(rows, self.limits)
        for update in (
            {"evaluator": seal("other")},
            {"engine": seal("other")},
            {"metric": "loss"},
        ):
            with self.assertRaises(ValueError):
                select(
                    [a, b, c.model_copy(update=update), d.model_copy(update=update)],
                    self.limits,
                )
        for field in ("partition", "dataset", "hardware", "language", "risk", "budget"):
            value = (
                getattr(a.scope, field) if field in ("partition", "dataset") else None
            )
            if field in ("language", "risk"):
                value = "standard"
            with self.assertRaises(ValueError):
                select(
                    [
                        a,
                        b,
                        *[
                            r.model_copy(
                                update={
                                    "scope": r.scope.model_copy(update={field: value})
                                }
                            )
                            for r in (c, d)
                        ],
                    ],
                    self.limits,
                )
