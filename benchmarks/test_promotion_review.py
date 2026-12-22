"""One honest loss or ambiguity must survive automated cohort selection."""

import json
import unittest

import promotion_review as screen
import python_records
from additional_records import audited_tables, localization
from check import HERE, digest
from interface_records import records as interface_records
from pcm_records import records as pcm_records
from registry_records import records as registry_records
from revision_records import records as revision_records
from typography_records import records as typography_records

from model_pool_mcp.qualification import seal


def arm(origin, name, score):
    template = next(audited_tables("wheel-inventory"))
    scope = template.scope.model_copy(
        update={
            "origin": origin,
            "dataset": seal([origin, 1]),
            "partition": seal([origin, 2]),
        }
    )
    return template.model_copy(
        update={
            "scope": scope,
            "score": score,
            "configuration": name,
            "configuration_sha256": seal(name),
            "evidence": seal([origin, name]),
        }
    )


class Review(unittest.TestCase):
    def test_python_reviews_need_both_prompts_and_complete_traces(self):
        plan = json.loads(python_records.PLAN.read_bytes())
        original = python_records.REPORT.read_bytes()
        for error in ("language", "worker", "steps", "time", "module"):
            data = json.loads(original)
            case = data["groups"]["h11"][0]
            if error == "language":
                case["rows"][1]["language"] = case["rows"][0]["language"]
            elif error == "worker":
                data["events"]["worker"] -= 1
            elif error == "steps":
                case["rows"][0]["steps"].append("embed")
            elif error == "time":
                case["case_seconds"] = 0
            else:
                case["module"] = data["groups"]["h11"][1]["module"]
            with self.subTest(error=error), self.assertRaises(ValueError):
                python_records.audit(plan, data)

    def test_installed_qualification_cli(self):
        def proof(stage):
            root = HERE / "results"
            record = json.loads((root / f"eligibility-{stage}.json").read_text())
            self.assertEqual(record["adapter"], digest(HERE / "qualification_probe.py"))
            self.assertEqual(record["protocol"], screen.LOCK)
            for name, value in record["helpers"].items():
                self.assertEqual(value, digest(HERE / name))
            self.assertEqual(
                record["isolation"],
                {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
            )
            install = root / f"offline-{stage}.json"
            self.assertEqual(record["installation"], digest(install))
            self.assertEqual(record["files"], 46)
            self.assertEqual(
                record["wheel"],
                json.loads(install.read_text())["installation"]["candidate"]["wheel"],
            )
            return record

        before, after = proof("exactfile"), proof("eligibility")
        self.assertNotEqual(before["wheel"], after["wheel"])
        self.assertEqual(before["inputs"], after["inputs"])
        self.assertEqual(len(set(before["inputs"])), 6)
        report = json.loads(screen.INDEX.read_text())
        (audit,) = [
            c
            for c in report["comparisons"]
            if c["candidate"] == "cascade"
            and c["control"] == "e5-small"
            and c["ready_for_review"]
        ]
        self.assertEqual([k for pair in audit["pairs"] for k in pair], after["inputs"])
        a, b = before["cases"], after["cases"]
        self.assertEqual(a.keys(), b.keys())
        self.assertEqual(len(b), 10)
        for case in (
            "unchanged",
            "missing_cost",
            "failed_threshold",
            "duplicate",
            "modified",
        ):
            self.assertEqual(a[case], b[case])
        self.assertEqual(
            [k for k, v in b.items() if v["status"] == "review"], ["unchanged"]
        )
        self.assertEqual(b["unchanged"]["gains"], audit["gains"])
        for case, reason in (
            ("failed_control", "control_execution_failure"),
            ("failed_candidate", "execution_failure"),
            ("mixed_evaluators", "mixed_evaluators"),
            ("zero_total", "missing_cost"),
        ):
            self.assertEqual(a[case]["status"], "review")
            self.assertEqual(b[case]["status"], "blocked")
            self.assertIn(reason, b[case]["blockers"])
        self.assertEqual(b["mixed_evaluators"]["gains"], [None] * 3)
        self.assertEqual(a["impossible_total"]["status"], "review")
        self.assertEqual(b["impossible_total"], {"status": "rejected"})

    def test_variant_review_cannot_create_or_extend_a_recommendation(self):
        rows = [
            arm(origin, name, score)
            for origin in ("one", "two")
            for name, score in (("single", 0.9), ("team", 1.0))
        ]
        self.assertEqual(screen.summarize(rows[:2])["transfer_review"], [])
        result = screen.summarize(rows)
        (candidate,) = result["transfer_review"]
        self.assertFalse(candidate["supported_on_measured_variants"])
        for r in candidate["origins"]:
            self.assertEqual(r["limits"], ["no_linked_stress", "reference_unknown"])
        extra = []
        for target in rows[1::2]:
            extra.append(
                target.model_copy(
                    update={
                        "scope": target.scope.model_copy(
                            update={"channel": "reference"}
                        ),
                        "configuration": "lexical",
                        "score": 0.92,
                    }
                )
            )
            extra.append(
                target.model_copy(
                    update={
                        "scope": target.scope.model_copy(
                            update={
                                "split": "diagnostic",
                                "partition": seal(["missing", target.key]),
                            }
                        ),
                    }
                )
            )
        (candidate,) = screen.summarize(rows + extra)["transfer_review"]
        self.assertTrue(candidate["supported_on_measured_variants"])
        extra[0] = extra[0].model_copy(update={"score": 1.0})
        extra[-1] = extra[-1].model_copy(
            update={
                "decisions": extra[-1].decisions.model_copy(
                    update={
                        "accepted": 0,
                        "correct": 0,
                        "verified": 0,
                    }
                )
            }
        )
        result = screen.summarize(rows + extra)
        self.assertEqual(result["ready_for_review"], 1)
        (candidate,) = result["transfer_review"]
        self.assertFalse(candidate["supported_on_measured_variants"])
        self.assertEqual(
            {r["origin"]: r["limits"] for r in candidate["origins"]},
            {"one": ["reference_not_beaten"], "two": ["stress_no_decisions"]},
        )

    def test_identical_metric_names_do_not_pool_different_evaluators(self):
        rows = [
            arm(origin, name, score)
            for origin in ("one", "two")
            for name, score in (("single", 0.9), ("team", 1.0))
        ]
        second = [r.model_copy(update={"evaluator": seal("another")}) for r in rows[2:]]
        result = screen.summarize(rows[:2] + second)
        self.assertFalse(result["review_cohorts"])
        for item in result["comparisons"]:
            self.assertIn("mixed_evaluators", item["blockers"])
            self.assertIsNone(item["mean_gain"])
            self.assertIsNone(item["gain_interval"])

    def test_constant_alerts_can_only_veto(self):
        def alert(origin, name, events, misses):
            trial = arm(origin, name, 5 * misses / 130)
            accepted = events - misses
            return trial.model_copy(
                update={
                    "scope": trial.scope.model_copy(
                        update={"capability": "capacity_plan"}
                    ),
                    "metric": "loss_per_horizon_miss_5",
                    "direction": "min",
                    "decisions": trial.decisions.model_copy(
                        update={
                            "accepted": accepted,
                            "correct": accepted,
                            "verified": accepted,
                        }
                    ),
                }
            )

        for events in (0, 60, 125, 129, 130):
            rows = [
                alert(origin, name, events, min(events, misses))
                for origin in ("one", "two")
                for name, misses in (("single", 2), ("team", 1))
            ]
            result = screen.summarize(rows)
            self.assertEqual(result["ready_for_review"], int(events == 60))
            if events:
                team = next(
                    c for c in result["comparisons"] if c["candidate"] == "team"
                )
                self.assertTrue(team["passed_pair"])
                self.assertEqual(
                    "constant_not_beaten" in team["blockers"], events >= 125
                )
            for entry in result["alert_controls"]:
                self.assertEqual(entry["always"], 130 - events)
                self.assertEqual(entry["never"], 5 * events)
                self.assertEqual(entry["sensitivity"] is None, events == 0)
                self.assertEqual(entry["specificity"] is None, events == 130)
                self.assertEqual(
                    "single_alert_class" in entry["blockers"], events in (0, 130)
                )

        row = alert("one", "team", 55, 1)
        with self.assertRaisesRegex(ValueError, "Different alert labels"):
            screen.alert_controls([row, alert("one", "single", 56, 1)])
        for loss in (1, 5.00001, -5, 500):
            with self.assertRaisesRegex(ValueError, "Inconsistent alert counts"):
                screen.alert_controls([row.model_copy(update={"score": loss / 130})])
        for update in ({"score": None}, {"decisions": None}, {"cases": 120}):
            other = row.model_copy(update=update)
            self.assertEqual(
                screen.alert_controls([other])[other.key]["blockers"],
                ["unknown_alert_cost"],
            )

    def test_observed_alert_costs(self):
        from additional_records import energy_transfer, mobility

        rows = [*mobility(), *energy_transfer()]
        checks = screen.alert_controls(rows)
        self.assertEqual(len(checks), 14)
        for row in rows:
            if row.key not in checks:
                continue
            item = checks[row.key]
            city = row.scope.origin
            self.assertEqual(
                item["events"],
                {"steel": 11, "tetouan": 875, "seoul": 41, "capital": 92}[city],
            )
            self.assertEqual(
                "constant_not_beaten" in item["blockers"], city != "tetouan"
            )
            self.assertEqual("single_alert_class" in item["blockers"], city == "seoul")

    def test_published(self):
        report = screen.report()
        self.assertEqual(report, json.loads(screen.INDEX.read_text()))
        self.assertEqual(report["ready_for_review"], 1)
        passes = {r["id"] for r in report["individual_passes"]}
        self.assertEqual(len(passes), len(report["individual_passes"]))
        transfers = set()
        for records, expected in (
            (python_records.records, 8),
            (pcm_records, 4),
            (registry_records, 4),
            (revision_records, 18),
            (interface_records, 9),
            (typography_records, 8),
        ):
            ids = {r.key for r in records() if r.scope.split == "evaluation"}
            self.assertEqual(len(ids), expected)
            self.assertTrue(transfers.isdisjoint(ids))
            transfers.update(ids)
        self.assertTrue(transfers <= passes)
        self.assertEqual(len(passes - transfers), 208)
        self.assertEqual(len(report["comparisons"]), 452)
        margin = next(
            c
            for c in report["comparisons"]
            if c["candidate"] == "margin" and c["control"] == "guarded"
        )
        self.assertEqual(len(margin["gains"]), 3)
        self.assertEqual(sum(v > 0 for v in margin["gains"]), 1)
        self.assertFalse(margin["ready_for_review"])
        padded = {
            r.key
            for r in localization(
                assignment=True, priced=True, adaptive=True, distractors=True
            )
        }
        extras = [
            r
            for r in report["comparisons"]
            if r["candidate"] == "adaptive" and r["pairs"][0][1] in padded
        ]
        self.assertEqual(len(extras), 6)
        winner = next(r for r in extras if r["control"] == "assignment")
        self.assertGreater(min(winner["gains"]), 0)
        self.assertEqual(winner["blockers"], ["precision"])
        self.assertFalse(winner["ready_for_review"])
        calibrated = {
            r.key for r in localization(assignment=True, priced=True, adaptive=True)
        }
        adaptive = [
            r
            for r in report["comparisons"]
            if r["candidate"] == "adaptive" and r["pairs"][0][1] in calibrated
        ]
        self.assertEqual(len(adaptive), 6)
        for r in adaptive:
            self.assertIn("precision", r["blockers"])
            self.assertFalse(r["ready_for_review"])
        self.assertEqual(
            {
                (r["candidate"], r["origin"])
                for r in report["reference_audit"]
                if r["status"] == "not_beaten"
            },
            {("consensus", "findutils"), ("consensus", "diffutils")}
            | {
                (arm, city)
                for city in ("capital", "seoul")
                for arm in ("rolling", "local", "phase", "phase_peak", "capacity_cost")
            },
        )
        first_priced = {r.key for r in localization(assignment=True, priced=True)}
        priced = {
            (c["candidate"], c["control"]): c
            for c in report["comparisons"]
            if c["metric"] == "loss_per_source_10" and c["pairs"][0][1] in first_priced
        }
        self.assertEqual(len(priced), 30)
        for comparison in priced.values():
            self.assertEqual(len(comparison["pairs"]), 3)
            self.assertFalse(comparison["ready_for_review"])
        # A tie in one application and a loss in another prevent promotion.
        self.assertEqual(min(priced["cascade", "e5-small"]["gains"]), 0)
        self.assertLess(min(priced["cascade", "assignment"]["gains"]), 0)
        self.assertIn("coverage_unproven", priced["assignment", "cascade"]["blockers"])
        self.assertEqual(
            priced["cascade", "consensus"]["blockers"], ["other_control_not_beaten"]
        )
        previous = {r.key for r in localization(cascade=True)}
        cascade = [
            c
            for c in report["comparisons"]
            if c["candidate"] == "cascade" and c["pairs"][0][1] in previous
        ]
        ready = [c for c in report["comparisons"] if c["ready_for_review"]]
        self.assertEqual(len(ready), 5)
        self.assertEqual({c["candidate"] for c in ready}, {"cascade"})
        self.assertEqual(
            {c["control"] for c in ready},
            {"assignment", "consensus", "dual_cosine", "e5-small", "paraphrase-minilm"},
        )
        stress = report["linked_diagnostics"]
        (candidate,) = report["transfer_review"]
        self.assertEqual(candidate["configuration"], "cascade")
        self.assertFalse(candidate["supported_on_measured_variants"])
        self.assertEqual(
            {r["origin"]: r["limits"] for r in candidate["origins"]},
            {
                "konsole": ["stress_precision"],
                "gnome-contacts": ["stress_precision"],
                "diffutils": [],
            },
        )
        self.assertEqual(len(stress), 3)
        self.assertEqual(
            {c["origin"] for c in stress if "precision" in c["warnings"]},
            {"konsole", "gnome-contacts"},
        )
        self.assertTrue(all(c["diagnostic"] != c["evaluation"] for c in stress))
        self.assertEqual(
            {c["control"] for c in cascade},
            {"e5-small", "paraphrase-minilm", "dual_cosine", "consensus"},
        )
        for comparison in cascade:
            self.assertEqual(comparison["blockers"], ["precision"])
            self.assertGreater(comparison["gain_interval"][0], 0)
        self.assertEqual(report["paired"], digest(HERE / "paired.py"))
        original = {r.key for r in localization()}
        old = [c for c in report["comparisons"] if c["pairs"][0][1] in original]
        self.assertEqual(len(old), 2)
        for comparison in old:
            self.assertEqual(len(comparison["pairs"]), 3)
            if all(g > 0 for g in comparison["gains"]):
                self.assertEqual(comparison["blockers"], ["precision"])
            else:
                self.assertEqual(
                    comparison["blockers"], ["coverage_unproven", "no_gain"]
                )
        unpaired = set(report["without_alternative"])
        self.assertTrue(transfers <= unpaired)
        self.assertEqual(len(unpaired - transfers), 45)
        self.assertEqual(report["blockers"]["no_paired_alternative"], len(unpaired))
        self.assertEqual(
            {row["capability"] for row in report["individual_passes"]},
            {
                "stats",
                "align",
                "capacity_plan",
                "compare",
                "count",
                "count_pages",
                "estimate_rate",
                "inspect_python",
                "read_page",
                "literal",
                "media_info",
                "optimize_selection",
                "solve_linear",
                "check_constraints",
            },
        )
        self.assertEqual(
            report["protocol"],
            json.loads((HERE / "results/ledger.json").read_text())["protocol"],
        )

    def test_reference_audit_never_counts_as_replication(self):
        trial = arm("new", "team", 0.9)
        reference = arm("new", "rule", 0.8).model_copy(
            update={
                "scope": trial.scope.model_copy(update={"channel": "reference"}),
                "engine": seal("external"),
                "decisions": None,
                "resources": None,
            }
        )
        data = screen.summarize([reference, trial])
        self.assertEqual(data["reference_audit"][0]["status"], "better")
        self.assertEqual(data["ready_for_review"], 0)
        self.assertEqual(data["comparisons"], [])
        for value, status in (
            (1.0, "not_beaten"),
            (0.9, "not_beaten"),
            (0.7, "better"),
            (None, "unknown"),
        ):
            other = reference.model_copy(update={"score": value})
            self.assertEqual(
                screen.reference_audit([other], [trial])[0]["status"], status
            )
        lower = [r.model_copy(update={"direction": "min"}) for r in (reference, trial)]
        self.assertEqual(
            screen.reference_audit(lower, lower[1:])[0]["status"], "not_beaten"
        )
        for field in ("evaluator", "preregistration"):
            unrelated = reference.model_copy(update={field: seal("different")})
            self.assertEqual(
                screen.reference_audit([unrelated], [trial])[0]["status"], "unknown"
            )
        scope = reference.scope.model_copy(update={"partition": seal("different")})
        other = reference.model_copy(update={"scope": scope})
        self.assertFalse(screen.reference_audit([other], [trial])[0]["comparisons"])

    def test_mean_preserves_small_gain_after_cancellation(self):
        pairs = [(arm(k, "base", 0.0), arm(k, "trial", 1.0)) for k in ("a", "b", "c")]
        for gains in ([1.0, 1e-16, -1.0], [1.0, -1.0, 1e-16]):
            self.assertEqual(
                screen.describe(pairs, {"gains": gains})["mean_gain"], 1e-16 / 3
            )

    def test_gain_per_origin(self):
        rows = [
            arm(origin, name, score)
            for origin in ("one", "two", "three")
            for name, score in [("single", 0.9), ("team", 1.0)]
        ]
        comparisons = screen.summarize(rows)["comparisons"]
        win = next(c for c in comparisons if c["candidate"] == "team")
        self.assertEqual(win["control"], "single")
        self.assertAlmostEqual(win["mean_gain"], 0.1)
        for bound in win["gain_interval"]:
            self.assertAlmostEqual(bound, 0.1)
        single = screen.summarize(rows[:2])["comparisons"]
        self.assertTrue(all(c["gain_interval"] is None for c in single))
        rows[-1] = rows[-1].model_copy(update={"score": None})
        for c in screen.summarize(rows)["comparisons"]:
            self.assertIsNone(c["mean_gain"])
            self.assertIsNone(c["gain_interval"])
            self.assertFalse(c["ready_for_review"])

    def test_all_replications(self):
        rows = [
            arm(origin, name, score)
            for origin in ("one", "two")
            for name, score in [("single", 0.9), ("team", 1.0)]
        ]
        success = screen.summarize(rows)
        self.assertEqual(success["ready_for_review"], 1)
        self.assertEqual(success, screen.summarize(rows[::-1]))
        self.assertEqual(screen.summarize(rows[:2])["ready_for_review"], 0)
        failed = arm("three", "team", 0.85)
        failed = failed.model_copy(update={"resources": None})
        rows.extend([arm("three", "single", 0.9), failed])
        result = screen.summarize(rows)
        self.assertEqual(result["ready_for_review"], 0)
        self.assertIn("missing_cost", result["blockers"])
        self.assertIn("no_gain", result["blockers"])

    def test_ambiguity_fails_closed(self):
        rows = [
            arm("single-origin", name, score)
            for name, score in [("control", 0.8), ("control", 0.95), ("team", 1.0)]
        ]
        report = screen.summarize(rows)
        self.assertEqual(report["ready_for_review"], 0)
        self.assertIn("duplicate_origin_or_evidence", report["blockers"])
        with self.assertRaises(ValueError):
            screen.summarize([rows[0], rows[0]])

    def test_cost_or_language_cannot_be_mixed(self):
        a, b = arm("one", "old", 0.8), arm("one", "new", 1.0)
        for changes in (
            {"language": "pt"},
            {"budget": a.scope.budget.model_copy(update={"steps": 5})},
        ):
            other = b.model_copy(update={"scope": b.scope.model_copy(update=changes)})
            report = screen.summarize([a, other])
            self.assertEqual(report["comparisons"], [])
            self.assertEqual(len(report["without_alternative"]), 2)

    def test_incomplete_failure_not_dropped(self):
        rows = [
            arm(origin, name, score)
            for origin in ("one", "two", "three")
            for name, score in [("single", 0.9), ("team", 1.0)]
        ]
        candidate = rows[-1]
        failed = candidate.model_copy(
            update={"cases": candidate.cases - 1, "decisions": None}
        )
        result = screen.summarize([*rows[:-1], failed])
        self.assertEqual(result["ready_for_review"], 0)
        self.assertIn("unpaired_candidate", result["blockers"])
        self.assertTrue(
            any(failed.key in item["unpaired"] for item in result["comparisons"])
        )

    def test_weaker_control_alone_is_insufficient(self):
        rows = [
            arm(origin, name, score)
            for origin in ("one", "two")
            for name, score in [("weak", 0.5), ("strong", 0.97), ("team", 0.95)]
        ]
        result = screen.summarize(rows)
        self.assertEqual(result["review_cohorts"], [screen.candidate_key(rows[1])])
        self.assertEqual(result["ready_for_review"], 1)
        self.assertEqual(sum(r["passed_pair"] for r in result["comparisons"]), 3)
        self.assertIn("other_control_not_beaten", result["blockers"])

    def test_unrelated_language_does_not_block_replication(self):
        rows = [
            arm(origin, name, score)
            for origin in ("one", "two")
            for name, score in [("single", 0.9), ("team", 1.0)]
        ]
        failed = arm("three", "team", 0.4)
        rows.append(
            failed.model_copy(
                update={
                    "scope": failed.scope.model_copy(update={"language": "fr"}),
                    "resources": None,
                }
            )
        )
        self.assertEqual(screen.summarize(rows)["ready_for_review"], 1)

    def test_only_same_origin_diagnostics(self):
        target = arm("first", "team", 1.0)
        diag = target.model_copy(
            update={
                "scope": target.scope.model_copy(
                    update={"split": "diagnostic", "partition": seal("missing")}
                )
            }
        )
        other = diag.model_copy(update={"engine": seal("new")})
        unrelated = diag.model_copy(
            update={"scope": diag.scope.model_copy(update={"dataset": seal("other")})}
        )
        report = screen.linked_diagnostics(
            [target, diag, other, unrelated], {screen.candidate_key(target)}
        )
        self.assertEqual([x["diagnostic"] for x in report], [diag.key])
        self.assertEqual(screen.linked_diagnostics([target, diag], set()), [])

    def test_smaller_stress_population_is_visible_without_counting_a_win(self):
        target = arm("subset", "team", 1.0)
        scope = target.scope.model_copy(
            update={"split": "diagnostic", "eligible": 1, "partition": seal("partial")}
        )
        diag = target.model_copy(
            update={
                "scope": scope,
                "cases": 1,
                "decisions": target.decisions.model_copy(
                    update={
                        "accepted": 0,
                        "correct": 0,
                        "verified": 0,
                        "failures": 0,
                        "traced": 1,
                        "unambiguous": 1,
                        "selected_correctly": 1,
                    }
                ),
            }
        )
        other = diag.model_copy(update={"preregistration": seal("different")})
        result = screen.summarize([target, diag, other])
        self.assertEqual(result["ready_for_review"], 0)
        self.assertFalse(result["comparisons"])
        self.assertFalse(result["linked_diagnostics"])
        (row,) = result["stress_audit"]
        self.assertEqual(row["diagnostic"], diag.key)
        self.assertEqual(row["evaluation_eligible"], target.scope.eligible)
        self.assertEqual(row["diagnostic_eligible"], 1)
        self.assertEqual(row["coverage"], 0)
        self.assertEqual(row["failures"], 0)
        self.assertIsNone(row["precision"])
        unknown = [
            x.model_copy(update={"preregistration": None}) for x in (target, diag)
        ]
        self.assertFalse(screen.summarize(unknown)["stress_audit"])

    def test_quality_cost_tradeoffs_are_descriptive(self):
        base, worse, tie = (
            arm("one", name, score)
            for name, score in (("base", 0.9), ("worse", 0.8), ("tie", 0.9))
        )
        rows = [base, worse, tie]
        report = screen.resource_frontier(rows)
        self.assertEqual(set(report["frontier"]), {base.key, tie.key})
        self.assertEqual(
            report["dominated_by"], {worse.key: sorted([base.key, tie.key])}
        )
        self.assertEqual(report, screen.resource_frontier(rows[::-1]))
        self.assertFalse(screen.summarize(rows)["review_cohorts"])
        lower = [r.model_copy(update={"direction": "min"}) for r in rows]
        self.assertEqual(screen.resource_frontier(lower)["frontier"], [lower[1].key])
        for attr in ("max_rss_kib", "p95_ms", "total_ms"):
            cost = base.resources.model_copy(
                update={attr: getattr(base.resources, attr) + 1}
            )
            expensive = base.model_copy(update={"resources": cost})
            self.assertEqual(
                len(screen.resource_frontier([expensive, worse])["frontier"]), 2
            )

    def test_frontier_exclusions(self):
        base, control = arm("one", "base", 1.0), arm("one", "control", 0.9)
        with self.assertRaisesRegex(ValueError, "Mixed populations"):
            screen.resource_frontier([base, arm("two", "control", 0.9)])
        for missing in ("resources", "decisions", "score", "preregistration"):
            incomplete = control.model_copy(update={missing: None})
            other = (
                base.model_copy(update={"preregistration": None})
                if missing == "preregistration"
                else base
            )
            report = screen.resource_frontier([other, incomplete])
            self.assertIn(incomplete.key, report["excluded"])
            self.assertFalse(report["frontier"])
        repeat = base.model_copy(update={"evidence": seal("replica")})
        self.assertEqual(
            screen.resource_frontier([base, control, repeat])["status"],
            "repeated_configuration",
        )
        n = base.decisions.unambiguous
        changed = base.model_copy(
            update={
                "decisions": base.decisions.model_copy(
                    update={"unambiguous": n - 1, "selected_correctly": n - 1}
                )
            }
        )
        self.assertEqual(
            screen.resource_frontier([changed, control])["status"],
            "selection_population_mismatch",
        )
        bad = base.model_copy(
            update={"decisions": base.decisions.model_copy(update={"failures": 1})}
        )
        self.assertIn(
            "execution_failure",
            screen.resource_frontier([bad, control])["excluded"][bad.key],
        )
