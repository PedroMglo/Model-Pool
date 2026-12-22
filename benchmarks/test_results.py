"""Reconcile committed aggregate records without weights or access to private material."""

import json
import unittest

from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / name).read_text())


class Results(unittest.TestCase):
    def test_appliance_capacity(self):
        trial = read("results/q01-appliances.json")
        pin = trial["receipt"]
        self.assertEqual(pin, read("appliances-plan.json"))
        self.assertEqual(pin["adapter"], digest(HERE / "appliances.py"))
        pooled = trial["pooled"]
        self.assertEqual((pooled["n"], pooled["excess"]), (436, 99))
        self.assertEqual(len(pooled["methods"]), 16)
        self.assertLess(pooled["max_case_seconds"], pin["case_seconds"])
        for name, row in pooled["methods"].items():
            if name in pin["modes"]:
                self.assertEqual(row["traced"], 436)
                self.assertEqual(row["parity"], [11] * 3)
                self.assertEqual(row["audits"], 11)
            for kind in ("point", "band") if "band" in row else ("point",):
                stats = row[kind]
                self.assertEqual(stats["tp"] + stats["fn"], 99)
                self.assertEqual(stats["tn"] + stats["fp"], 337)
                self.assertEqual(
                    stats["cost"],
                    {str(w): stats["fp"] + w * stats["fn"] for w in (1, 5, 20)},
                )
        for mode, counts in trial["choices"].items():
            self.assertEqual(sum(counts.values()), 436)
            self.assertIn(mode, pin["costs"])
        audit = read("results/q01-choices.json")
        self.assertEqual(audit["adapter"], digest(HERE / "appliance_choices.py"))
        self.assertEqual(
            audit["original"], digest(HERE / "results/q01-appliances.json")
        )
        self.assertEqual(sum(audit["validation_excesses"].values()), 436)
        self.assertEqual(audit["changes"]["cost_1_to_cost_5"]["alarm"], 6)
        self.assertFalse(any(audit["changes"]["cost_5_to_cost_20"].values()))

    def test_household_capacity(self):
        trial = read("results/q01-household.json")
        pin = trial["receipt"]
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "household.py"))
        for key, sha in pin["helpers"].items():
            self.assertEqual(sha, digest(HERE / key))
        pooled = trial["pooled"]
        self.assertEqual(sum(r["total"] for r in pin["years"].values()), 4243)
        self.assertEqual(pooled["n"], 2896)
        self.assertEqual(pooled["excess"], 832)
        self.assertEqual(len(pooled["methods"]), 13)
        for key, year in pin["years"].items():
            self.assertEqual(
                year["eligible"] + sum(year["exclusions"].values()), year["total"]
            )
            self.assertEqual(trial["years"][key]["n"], year["eligible"])
        self.assertLess(pooled["max_case_seconds"], pin["case_seconds"])
        for name, row in pooled["methods"].items():
            if name in pin["modes"]:
                self.assertEqual(row["traced"], pooled["n"])
                self.assertEqual(row["parity"], [35] * 3)
                self.assertEqual(row["audits"], 35)
                self.assertTrue(0 <= row["coverage"] <= 1)
            for key in ("point", "band") if "band" in row else ("point",):
                stats = row[key]
                for count in ("tp", "fp", "tn", "fn"):
                    self.assertEqual(
                        stats[count],
                        sum(
                            y["methods"][name][key][count]
                            for y in trial["years"].values()
                        ),
                    )
                self.assertEqual(stats["tp"] + stats["fn"], pooled["excess"])
                self.assertAlmostEqual(
                    stats["f1"],
                    2 * stats["tp"] / (2 * stats["tp"] + stats["fn"] + stats["fp"]),
                )
                self.assertEqual(
                    stats["cost"],
                    {str(w): stats["fp"] + w * stats["fn"] for w in (1, 5, 20)},
                )
        for name, pairs in pooled["versus"].items():
            stats = pooled["methods"][name]["point"]
            for control, delta in pairs.items():
                base = pooled["methods"][control]["point"]
                self.assertEqual(
                    delta["shared_errors"] + delta["introduced"],
                    stats["fp"] + stats["fn"],
                )
                self.assertEqual(
                    delta["shared_errors"] + delta["corrected"], base["fp"] + base["fn"]
                )
                self.assertEqual(
                    delta["additional_hits"] - delta["lost_hits"],
                    stats["tp"] - base["tp"],
                )

    def test_combined_integer_bounds(self):
        trial = read("results/q07-combined.json")
        pin = trial["receipt"]
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "combined_bounds.py"))
        self.assertEqual(pin["source"], digest(HERE / "results/q07-controls.json"))
        for name, sha in pin["helpers"].items():
            self.assertEqual(sha, digest(HERE / name))
        self.assertEqual(pin["minimum_risk"], "critical")
        self.assertLess(trial["max_case_seconds"], pin["case_seconds"])
        groups = trial["groups"]
        self.assertEqual(groups["new"]["sat"], 24)
        self.assertEqual(groups["new"]["unsat"], 24)
        self.assertEqual(groups["replay"]["unsat"], 4)
        self.assertEqual(groups["cycle"]["unverified"], 6)
        self.assertEqual(sum(r["budget_abstentions"] for r in groups.values()), 58)
        self.assertEqual(sum(r["parity"] for r in groups.values()), 9)

    def test_critical_stdio_replay(self):
        trial = read("results/q07-stdio.json")
        prior = read("results/q07-selection.json")
        receipt = trial["receipt"]
        self.assertEqual(
            receipt["previous"], digest(HERE / "results/q07-selection.json")
        )
        self.assertEqual(receipt["inventory"], prior["receipt"]["inventory"])
        self.assertEqual(receipt["policy"]["risk"], "standard")
        self.assertEqual(receipt["effective_risk"], "critical")
        self.assertEqual(trial["statuses"], {"ok": 4752})
        self.assertEqual(trial["errors"], {})
        self.assertEqual(trial["groups"].keys(), prior["groups"].keys())
        self.assertEqual(len(trial["groups"]), 48)
        self.assertLess(trial["case_max"], receipt["case_seconds"])
        for group in trial["groups"].values():
            self.assertEqual((group["cases"], group["verified"]), (99, 99))
            self.assertEqual(group["parity"], [True] * 3)
        self.assertEqual(sum(r["greedy_exact"] for r in trial["groups"].values()), 1038)

    def test_rank_fusion_accounting(self):
        data = read("results/r03-fusion-dev.json")
        self.assertEqual(data["source"], digest(HERE / "results/r03-encoders.json"))
        self.assertEqual(data["evaluator"], digest(HERE / "fusion_review.py"))
        for split in ("train", "without_shared_texts"):
            part = data[split]
            for key, counts in part["paired"].items():
                candidate, control = key.split("_minus_")
                a, b = (part["summary"][m] for m in (candidate, control))
                self.assertEqual(
                    a["hits"] - b["hits"], counts["gained_hit"] - counts["lost_hit"]
                )
                self.assertEqual(
                    part["queries"] - b["hits"],
                    counts["both_missed"] + counts["gained_hit"],
                )

    def test_transition_diagnostic(self):
        data = read("results/transition-diagnostic.json")
        self.assertEqual(data["evaluator"], digest(HERE / "transition_check.py"))
        self.assertEqual(len(data["results"]), 12)
        for r in data["results"]:
            self.assertEqual(r["swapped"]["tp"] + r["swapped"]["fn"], 2)
            self.assertEqual(r["clean"]["tp"], 0)

    def test_isolated_encoders(self):
        data = read("results/r03-encoders.json")
        pin = data["receipt"]
        self.assertEqual(pin["inventory"], digest(HERE / "scifact-files.json"))
        self.assertEqual(pin["split"], "train")
        self.assertEqual(data["documents"], 5183)
        self.assertEqual(data["train"]["queries"], 809)
        self.assertEqual(
            data["without_shared_texts"]["queries"], 809 - data["shared_test_texts"]
        )
        self.assertEqual(len({r["representation"] for r in data["costs"].values()}), 2)
        for name, cost in data["costs"].items():
            self.assertIn(pin["revisions"][name], cost["representation"])
            self.assertEqual(cost["calls"], 375)
        self.assertLessEqual(data["amortized_ms_per_case"], pin["case_seconds"] * 1000)

    def test_daily_preview(self):
        for name in (
            "daily-060-preview",
            "daily-cooperative",
            "daily-ocr",
            "daily-history",
            "daily-compound",
            "daily-cost",
            "daily-revocation",
            "daily-capacity",
            "daily-intent",
            "daily-queue",
            "daily-sampling",
            "daily-scoped",
            "daily-cycles",
            "daily-guarded",
            "daily-recount",
            "daily-discovery",
            "daily-formula",
            "daily-verifiedlayout",
            "daily-cascade",
            "daily-assignment",
            "daily-energy",
            "daily-brier",
            "daily-invoice",
            "daily-adaptive",
            "daily-overlap",
            "daily-bulletin",
            "daily-rows-initial",
            "daily-rows",
            "daily-certainty",
            "daily-steps",
            "daily-rescue",
            "daily-reading",
            "daily-exactfile",
            "daily-eligibility",
            "daily-providerdeps",
            "daily-admittrace",
            "daily-lexstop",
            "daily-fitcost",
            "daily-peercheck",
            "daily-records",
            "daily-whole",
            "daily-slots",
            "daily-horizon",
            "daily-duo",
            "daily-lean",
            "daily-eu26",
            "daily-lines",
            "daily-keyed",
            "daily-units",
            "daily-pressurefix",
            "daily-tourism",
            "daily-nomatch",
            "daily-batchproof",
            "daily-routing",
            "daily-overrun",
            "daily-supportlimit",
            "daily-candidatecap",
            "daily-ocrtrace",
            "daily-marginal",
            "daily-vectorcheck",
            "daily-openset",
            "daily-rankreply",
        ):
            self.audit_daily(name)

    def audit_daily(self, name):
        rows = read(f"results/{name}.json")
        self.assertEqual(len({r["receipt"]["partition"] for r in rows}), 2)
        self.assertEqual(len({r["receipt"]["engine"] for r in rows}), 1)
        for r in rows:
            self.assertEqual(r["passed"], r["n"])
            self.assertEqual(r["loads"] + r["generations"], 0)
            self.assertEqual(r["accepted"], r["statuses"]["ok"])
            self.assertEqual(
                r["traced_results"], r["accepted"] + r["statuses"]["partial"]
            )
            self.assertAlmostEqual(r["coverage"], r["accepted"] / r["n"])
            self.assertGreaterEqual(r["selection"], 0.95)
            self.assertGreaterEqual(r["precision"], 0.98)

    def test_scifact_retrieval(self):
        data = read("results/r03-retrieval.json")
        self.assertEqual(
            data["receipt"]["inventory"], digest(HERE / "scifact-files.json")
        )
        self.assertEqual(data["documents"], 5183)
        self.assertEqual(data["queries"], data["costs"]["rerank"]["calls"])
        self.assertEqual(data["queries"], 300)
        self.assertEqual(
            data["costs"]["embed"]["calls"], 19 + (data["passages"] + 15) // 16
        )
        for key, counts in data["paired"].items():
            candidate, control = key.split("_minus_")
            a, b = (data["summary"][m] for m in (candidate, control))
            self.assertEqual(
                a["hits"] - b["hits"], counts["gained_hit"] - counts["lost_hit"]
            )
            self.assertAlmostEqual(
                a["ndcg_at_10"] - b["ndcg_at_10"], counts["delta_ndcg"]
            )

    def test_scifact_verification(self):
        data = read("results/r03-claims.json")
        self.assertEqual(
            data["receipt"]["inventory"], digest(HERE / "scifact-files.json")
        )
        for name, row in data["summary"].items():
            self.assertEqual(row["eligible"] + row.get("missing_evidence", 0), 300)
            self.assertEqual(
                row["eligible"],
                sum(row[k] for k in ("accepted", "neutral", "error", "abstain")),
            )
            self.assertLessEqual(row["grounded"], row["correct"])
            self.assertLessEqual(row["correct"], row["accepted"])
            if name == "supplied":
                self.assertIsNone(row["sentence_micro_f1"])
        counts = data["paired"]
        self.assertEqual(
            sum(
                counts[k]
                for k in (
                    "only_single_grounded",
                    "only_contrast_grounded",
                    "both_grounded",
                    "neither_grounded",
                )
            ),
            300,
        )

    def test_mgab_window_counts(self):
        data = read("results/q03-mgab.json")
        index = read("tsb-files.json")["acquired"]["MGAB"]["files"]
        self.assertEqual(data["receipt"]["index"], digest(HERE / "tsb-files.json"))
        self.assertEqual(set(data["series"]), set(index))
        for name, r in data["series"].items():
            self.assertEqual(r["calls"], (index[name]["rows"] + 1023) // 1024)
            self.assertEqual(r["split"], index[name]["split"])
            self.assertEqual(r["isolation_forest"]["events"], r["robust"]["events"])
            self.assertLessEqual(r["total_seconds"], data["receipt"]["case_seconds"])

    def test_paired_rolling_replay(self):
        data = read("results/q01-rolling.json")
        previous = read("results/quantitative.json")
        self.assertEqual(data["summary_sha256"], digest(HERE / "rolling_summary.py"))
        self.assertEqual(data["receipt"]["lock"], LOCK)
        for split in ("dev", "evaluation"):
            part = data[split]
            self.assertEqual(part["origins"], previous[split]["origins"])
            self.assertEqual(part["eligible"] * 1460, part["origins"])
            for mode in ("phase", "phase_peak"):
                totals = part["versus_rolling"][mode]
                for key, name in (("introduced", mode), ("corrected", "rolling")):
                    scores = part["point"][name]
                    self.assertEqual(
                        scores["fp"] + scores["fn"],
                        totals[key] + totals["shared_errors"],
                    )
                self.assertAlmostEqual(
                    part["point"][mode]["f1"], previous[split]["summary"][mode]["f1"]
                )

    def test_tsb_manifest(self):
        data = read("tsb-files.json")
        self.assertEqual(data["lock"], LOCK)
        for kind, n in (("U", 870), ("M", 200)):
            part = data[kind]
            self.assertEqual(sum(part["sources"].values()), n)
            self.assertEqual(part["dev"] + part["evaluation"], n)
        self.assertEqual(data["U"]["sources"]["NAB"], 28)
        files = data["acquired"]["MGAB"]["files"]
        self.assertEqual(len(files), data["U"]["sources"]["MGAB"])
        self.assertEqual(sum(r["rows"] for r in files.values()), 880000)
        self.assertEqual(sum(r["split"] == "evaluation" for r in files.values()), 8)

    def test_customer_separation_and_totals(self):
        split = read("uci-files.json")["splits"]
        review = read("results/quantitative.json")
        self.assertEqual(
            len(set(split["dev"]["clients"] + split["evaluation"]["clients"])), 370
        )
        for name, expected in (("dev", 74), ("evaluation", 296)):
            data = review[name]
            self.assertEqual(data["receipt"]["lock"], LOCK)
            self.assertEqual(
                data["receipt"]["inventory"], digest(HERE / "uci-files.json")
            )
            self.assertEqual(len(split[name]["clients"]), expected)
            self.assertEqual(
                data["eligible"] + len(data["excluded_no_calibration"]), expected
            )
            self.assertEqual(data["eligible"] * 1460, data["origins"])
            self.assertEqual(data["eligible"] * 3, data["stdio_calls"])
            self.assertEqual(
                len({r["tp"] + r["fn"] for r in data["summary"].values()}), 1
            )
            for row in data["summary"].values():
                self.assertAlmostEqual(
                    row["f1"], 2 * row["tp"] / (2 * row["tp"] + row["fp"] + row["fn"])
                )

    def test_event_accounting(self):
        report = read("results/q02-online.json")
        inventory = read("nab-files.json")
        self.assertEqual(report["receipt"]["lock"], LOCK)
        self.assertEqual(
            report["receipt"]["inventory"], digest(HERE / "nab-files.json")
        )
        self.assertEqual(set(report["series"]), set(inventory))
        self.assertEqual(
            report["calls"], sum(item["count"] - 288 for item in inventory.values())
        )
        for key, row in report["series"].items():
            self.assertEqual(inventory[key]["count"] - 288, row["calls"])
            for agent in row["results"].values():
                self.assertEqual(
                    agent["alerts"], agent["tp"] + agent["fp"] + agent["repeats"]
                )
                self.assertEqual(agent["events"], agent["tp"] + agent["fn"])
        for split, summary in report["summary"].items():
            for method, metrics in summary.items():
                for field in ("tp", "fp", "fn"):
                    self.assertEqual(
                        metrics[field],
                        sum(
                            row["results"][method][field]
                            for k, row in report["series"].items()
                            if inventory[k]["split"] == split
                        ),
                    )

    def test_selection_inventory(self):
        report = read("results/q07-selection.json")
        self.assertEqual(report["receipt"]["lock"], LOCK)
        self.assertEqual(
            report["summary"]["cases"] + sum(report["excluded"].values()), 20800
        )
        for field in ("cases", "verified", "greedy_exact", "above_old_ceiling"):
            self.assertEqual(
                report["summary"][field],
                sum(row[field] for row in report["groups"].values()),
            )
        self.assertEqual(len(report["groups"]), 48)
        for row in report["groups"].values():
            self.assertEqual(row["stdio"]["status"], "ok")
            self.assertEqual(row["stdio"]["execution"]["steps_used"], 2)

    def test_pinned_artifact_audit(self):
        data = read("results/profile-audit.json")
        self.assertEqual(data["adapter"], digest(HERE / "profile_audit.py"))
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(len(data["models"]), 13)
        self.assertEqual(data["verified_files"], 40)
        self.assertEqual(data["deterministic_replays"], 2)
        self.assertEqual(data["unqualified_refusal"], "quality_threshold")

    def test_exact_refusals(self):
        data = read("results/q07-controls.json")
        receipt = data["receipt"]
        self.assertEqual(receipt["protocol"], LOCK)
        self.assertEqual(receipt["adapter"], digest(HERE / "exact_controls.py"))
        for k, v in receipt["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        for cap, expected in {
            "optimize_selection": {"optimal": 48},
            "check_constraints": {"sat": 24, "unsat": 24, "unverified": 4},
        }.items():
            r = data["results"][cap]
            self.assertEqual(r["cases"], sum(expected.values()))
            self.assertEqual(
                r["counts"], {**expected, "parity": 6, "budget_abstentions": r["cases"]}
            )
            self.assertLess(r["case_max"], receipt["case_seconds"])

    def test_coir_populations(self):
        manifest = read("coir-files.json")
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "coir_sources.py"))
        self.assertEqual(manifest["source"], digest(HERE / "retrieval-files.json"))
        trials = manifest["trials"]
        self.assertEqual(len(trials), 18)
        self.assertEqual(len({t["task"] for t in trials.values()}), 8)
        self.assertEqual(sum(t["sizes"]["corpus"] for t in trials.values()), 2387299)
        self.assertEqual(
            sum(t["sizes"]["test_relations"] for t in trials.values()), 161815
        )
        self.assertEqual(
            sum(f["bytes"] for t in trials.values() for f in t["files"].values()),
            manifest["bytes"],
        )
        for t in trials.values():
            self.assertEqual(set(t["files"]), {"corpus", "queries", "test"})
            for meta in t["files"].values():
                self.assertRegex(meta["sha256"], r"^[0-9a-f]{64}$")
                self.assertNotIn("train", meta["name"])
                self.assertNotIn("valid", meta["name"])

    def test_coir_cutoffs(self):
        import numpy as np
        from coir_lexical import measure

        scores = np.zeros(20)
        top = list(range(16))
        self.assertEqual(measure(scores, top, {0: 1})["ndcg10"], 1)
        self.assertEqual(measure(scores, top, {10: 1})["hit10"], 0)
        self.assertEqual(measure(scores, top, {15: 1})["hit16"], 1)
        self.assertEqual(measure(scores, top, {16: 1})["rr"], 1 / 17)
        self.assertEqual(measure(scores, top, {16: 1})["hit16"], 0)
        self.assertEqual(measure(scores, top, {0: 2, 1: 1})["ndcg10"], 1)

    def test_transfer_population(self):
        data = read("results/q03-transfer.json")
        universe = read("tsb-transfer-files.json")["files"]
        note = data["recovery"]
        self.assertEqual(len(universe), 85)
        self.assertEqual(universe.keys() - data["series"].keys(), {note["failure"]})
        self.assertEqual(note["observations"], 43066)
        self.assertEqual(note["calls"] - note["accounted"], 26)
        rows = list(data["series"].values())
        self.assertEqual(sum(r["n"] for r in rows), 2362255)
        self.assertEqual(sum(r["windows"] for r in rows), 2362)
        self.assertEqual(sum(r["missing"] for r in rows), 144)
        for r in rows:
            self.assertLess(r["elapsed"], data["receipt"]["case_seconds"])
            self.assertEqual(
                r["parity"], dict.fromkeys(("retrospective", "temporal"), [True] * 3)
            )
        for source, splits in data["groups"].items():
            for split, totals in splits.items():
                sample = [
                    r for r in rows if (r["source"], r["split"]) == (source, split)
                ]
                self.assertEqual(totals["series"], len(sample))
                for method, group in totals["methods"].items():
                    values = [r["metrics"][method] for r in sample]
                    for stat in ("alerts", "matched", "events", "detected"):
                        self.assertEqual(sum(r[stat] for r in values), group[stat])
                    self.assertAlmostEqual(
                        sum(r["vus_pr"] for r in values) / len(values),
                        group["macro_vus_pr"],
                    )

    def test_isolation_soak(self):
        for suffix in ("", "-wait", "-zero"):
            path = "results/isolation-soak" + suffix + ".json"
            report = read(path)
            self.assertEqual(report["adapter"], digest(HERE / "isolation_soak.py"))
            self.assertEqual(report["helper"], digest(HERE / "isolation_probe.py"))
            self.assertEqual(report["blocks"], 180)
            self.assertGreaterEqual(report["seconds"], 900)
            self.assertEqual(report["marker_disclosures"], 0)
            self.assertGreater(report["stderr_bytes_checked"], 0)
            self.assertEqual(len(report["clients"]), 3)
            self.assertEqual(len(set(report["engines"])), 3)
            self.assertEqual(report["policy_checks"], 540)
            for row in report["clients"]:
                self.assertEqual(row["ok"] + row["busy"], 11520)
                self.assertEqual(row["cross_denied"], 11520)
                self.assertEqual(row["revoked_denied"], 360)
                self.assertGreater(row["min_served_per_block"], 0)

    def test_inference_isolation(self):
        trial = self.check_inference("inference")
        self.assertEqual(sum(r["first_attempt"] for r in trial["clients"]), 57)
        self.assertEqual(trial["clients"][2]["busy"], 133)

    def test_native_inference_comparison(self):
        baseline = self.check_inference("shared")
        candidate = self.check_inference("native")
        self.assertTrue(candidate["native_slot"])
        self.assertFalse(baseline["native_slot"])
        for field in (
            "control",
            "model",
            "blocks",
            "interval",
            "controller",
            "deadline_seconds",
        ):
            self.assertEqual(candidate[field], baseline[field])
        self.assertEqual(candidate["controller"], digest(HERE / "isolation_native.py"))
        self.assertEqual(candidate["clients"][2]["busy"], 0)
        self.assertEqual(candidate["clients"][2]["first_attempt"], 45)
        self.assertEqual(baseline["clients"][2]["busy"], 152)

    def test_bitext_recovery_stays_separate(self):
        trial = read("results/bitext-recovery.json")
        pin = trial["receipt"]
        self.assertEqual(pin["adapter"], digest(HERE / "bitext_recovery.py"))
        self.assertEqual(pin["source"], digest(HERE / "results/bitext.json"))
        for name, sha in pin["helpers"].items():
            self.assertEqual(sha, digest(HERE / name))
        self.assertEqual(len(trial["cases"]), 2)
        for tag, group in trial["cases"].items():
            self.assertEqual(
                set(group), {"paraphrase-minilm", "consensus", "dual_cosine"}
            )
            for comparison in group.values():
                self.assertEqual(comparison["extra"], comparison["splits"])
                self.assertEqual(comparison["splits"], 2 if "complete" in tag else 1)
                self.assertEqual(comparison["recovery"]["failed_rows"], 0)
                self.assertEqual(comparison["recovery"]["eligible"], 125)
                self.assertEqual(
                    comparison["recovery"]["targets"], comparison["control"]["targets"]
                )

    def test_eac_links_and_costs(self):
        trial = read("results/eac.json")
        pin = trial["receipt"]
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "eac_alignment.py"))
        self.assertEqual(
            pin["models"], read("results/bitext.json")["receipt"]["models"]
        )
        self.assertEqual(len(pin["partitions"]), 34)
        for key, n, missing, blocks, splits in [
            ("forms", 939, 962, 15, 4),
            ("reference", 1883, 547, 19, 3),
        ]:
            inventory = pin["inventory"][key]
            self.assertEqual(sum(inventory["counts"].values()), inventory["total"])
            group = trial["trials"][key]
            methods = group["methods"]
            self.assertEqual(len(methods), 5)
            for name, row in methods.items():
                self.assertEqual(row["targets"], n)
                self.assertEqual(row["eligible"], n + missing)
                self.assertAlmostEqual(
                    row["precision"], row["correct"] / row["accepted"]
                )
                self.assertAlmostEqual(row["coverage"], row["accepted"] / (n + missing))
                self.assertAlmostEqual(
                    row["f1"], 2 * row["correct"] / (n + row["accepted"])
                )
                self.assertEqual(row["failed_rows"], 0)
                self.assertEqual(
                    row["splits"], 0 if name in ("lexical", "e5-small") else splits
                )
                self.assertLess(row["max_case_seconds"], pin["case_seconds"])
                if name != "lexical":
                    self.assertEqual(row["traced_blocks"], blocks)
                    self.assertEqual(row["parity"], [True] * 3)
            for team, pairs in group["versus"].items():
                for control, row in pairs.items():
                    self.assertEqual(
                        methods[team]["correct"] - methods[control]["correct"],
                        row["gained"] - row["lost"],
                    )
                    self.assertEqual(
                        methods[team]["false_links"],
                        row["new_errors"] + row["common_errors"],
                    )
                    self.assertEqual(
                        methods[control]["false_links"],
                        row["avoided_errors"] + row["common_errors"],
                    )

    def test_bitext_inventory_and_accuracy(self):
        data = read("results/bitext.json")
        pin = data["receipt"]
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["shared_rows"], [0, 0])
        self.assertEqual(pin["adapter"], digest(HERE / "bitext.py"))
        self.assertEqual(len(pin["partitions"]), 32)
        raw = read("archive/bitext_raw_receipt.json")
        self.assertEqual(
            raw["adapter"], digest(HERE / "archive/bitext_raw_lines.py.txt")
        )
        self.assertEqual(raw["engine"], pin["engine"])
        self.assertEqual(raw["models"], pin["models"])
        self.assertEqual(len(data["trials"]), 4)
        for key, trial in data["trials"].items():
            name, condition = key.split("/")
            size = pin["sources"][name]["rows"]
            methods = trial["methods"]
            self.assertEqual(len(methods), 5)
            for arm, r in methods.items():
                self.assertEqual(r["eligible"], size)
                self.assertEqual(r["targets"], size - 200 * (condition == "missing"))
                self.assertAlmostEqual(r["precision"], r["correct"] / r["accepted"])
                self.assertAlmostEqual(r["coverage"], r["accepted"] / size)
                self.assertAlmostEqual(
                    r["f1"], 2 * r["correct"] / (r["accepted"] + r["targets"])
                )
                self.assertLessEqual(r["false_on_missing"], r["false_links"])
                self.assertEqual(r["accepted"], r["false_links"] + r["correct"])
                if arm != "lexical":
                    missing = name == "tatoeba" and arm != "e5-small"
                    self.assertEqual(
                        r["failure_codes"], {"token_limit": 1} if missing else {}
                    )
                    self.assertEqual(r["failed_rows"], 125 * missing)
                    self.assertEqual(r["traced_blocks"], 8 - missing)
                    self.assertEqual(r["parity"], [True] * 3)
                    self.assertLessEqual(r["max_case_seconds"], pin["case_seconds"])
            for team, pairs in trial["versus"].items():
                for control, row in pairs.items():
                    self.assertEqual(
                        methods[team]["correct"] - methods[control]["correct"],
                        row["gained"] - row["lost"],
                    )
                    self.assertEqual(
                        methods[team]["false_links"],
                        row["new_errors"] + row["common_errors"],
                    )

    def check_inference(self, suffix):
        trial = read(f"results/isolation-{suffix}.json")
        self.assertEqual(trial["adapter"], digest(HERE / "isolation_inference.py"))
        for name, sha in trial["helpers"].items():
            self.assertEqual(sha, digest(HERE / name))
        self.assertEqual(trial["blocks"], 45)
        self.assertGreaterEqual(trial["seconds"], 900)
        self.assertEqual(trial["wait_ms"], 1000)
        self.assertEqual(trial["cross_denied"], 135)
        self.assertEqual(trial["revoked_denied"], 135)
        self.assertEqual(trial["excluded_denied"], 45)
        self.assertGreater(trial["stderr_bytes_checked"], 0)
        self.assertEqual(trial["private_markers_disclosed"], 0)
        self.assertEqual(len(set(trial["engines"])), 3)
        for row in trial["clients"]:
            self.assertEqual(row["served"], 45)
            self.assertLessEqual(row["first_attempt"], 45)
            self.assertGreaterEqual(row["busy"], 45 - row["first_attempt"])
            self.assertLessEqual(row["p50_seconds"], row["p95_seconds"])
            self.assertLessEqual(row["p95_seconds"], row["max_seconds"])
            self.assertLess(row["max_seconds"], trial["deadline_seconds"])
        return trial

    def test_offline_admission_rollback(self):
        self.check_rollback("admission", 157)

    def test_offline_windows_rollback(self):
        self.check_rollback("windows", 167)

    def test_offline_decoding_rollback(self):
        self.check_rollback("decoding", 171)

    def test_offline_cost_rollback(self):
        self.check_rollback("cost", 174)

    def test_disconnected_rollback(self):
        trial = read("results/offline-disconnected.json")
        self.check_disconnected(trial)
        previous = read("results/offline-cost.json")
        for field in ("engine", "probe", "stdio", "legacy_cli"):
            self.assertEqual(
                trial["installation"]["candidate"][field], previous["candidate"][field]
            )

    def test_intent_rollback(self):
        self.check_disconnected(read("results/offline-intent.json"), 176)

    def test_queue_rollback(self):
        self.check_disconnected(read("results/offline-queue.json"), 182)

    def test_video_rollback(self):
        self.check_disconnected(read("results/offline-video.json"), 185)

    def test_scoped_rollback(self):
        self.check_disconnected(read("results/offline-scoped.json"), 188)

    def test_cycles_rollback(self):
        self.check_disconnected(read("results/offline-cycles.json"), 191)

    def test_guarded_rollback(self):
        self.check_disconnected(read("results/offline-guarded.json"), 193)

    def test_recount_rollback(self):
        self.check_disconnected(read("results/offline-recount.json"), 195)

    def test_discovery_rollback(self):
        self.check_disconnected(read("results/offline-discovery.json"), 196)

    def test_formula_rollback(self):
        self.check_disconnected(read("results/offline-formula.json"), 199)
        self.check_disconnected(read("results/offline-verifiedlayout.json"), 199)
        self.check_disconnected(read("results/offline-cascade.json"), 209)
        self.check_disconnected(read("results/offline-assignment.json"), 215)
        self.check_disconnected(read("results/offline-energy.json"), 222)
        self.check_disconnected(read("results/offline-brier.json"), 225)
        self.check_disconnected(read("results/offline-invoice.json"), 230)
        self.check_disconnected(read("results/offline-adaptive.json"), 237)
        self.check_disconnected(read("results/offline-overlap.json"), 242)
        self.check_disconnected(read("results/offline-certainty.json"), 254)
        self.check_disconnected(read("results/offline-steps.json"), 257)
        self.check_disconnected(read("results/offline-rescue.json"), 266)
        self.check_disconnected(read("results/offline-reading.json"), 273)
        self.check_disconnected(read("results/offline-meter.json"), 276)
        self.check_disconnected(read("results/offline-exactfile.json"), 280)
        self.check_disconnected(read("results/offline-eligibility.json"), 283)
        self.check_disconnected(read("results/offline-providerdeps.json"), 286)
        self.check_disconnected(read("results/offline-admittrace.json"), 289)
        self.check_disconnected(read("results/offline-lexstop.json"), 292)
        self.check_disconnected(read("results/offline-fitcost.json"), 296)
        self.check_disconnected(read("results/offline-peercheck.json"), 297)
        self.check_disconnected(read("results/offline-records.json"), 302)
        self.check_disconnected(read("results/offline-whole.json"), 307)
        self.check_disconnected(read("results/offline-slots.json"), 313)
        self.check_disconnected(read("results/offline-horizon.json"), 319)
        self.check_disconnected(read("results/offline-duo.json"), 326)
        self.check_disconnected(read("results/offline-lean.json"), 328)
        self.check_disconnected(read("results/offline-eu26.json"), 332)
        self.check_disconnected(read("results/offline-lines.json"), 335)
        self.check_disconnected(read("results/offline-keyed.json"), 341)
        self.check_disconnected(read("results/offline-units.json"), 348)
        self.check_disconnected(read("results/offline-pressurefix.json"), 352)
        self.check_disconnected(read("results/offline-tourism.json"), 354)
        self.check_disconnected(read("results/offline-nomatch.json"), 360)
        self.check_disconnected(read("results/offline-batchproof.json"), 363)
        self.check_disconnected(read("results/offline-route.json"), 366)
        self.check_disconnected(read("results/offline-routing.json"), 366)
        self.check_disconnected(read("results/offline-overrun.json"), 373)
        self.check_disconnected(read("results/offline-supportlimit.json"), 380)
        self.check_disconnected(read("results/offline-candidatecap.json"), 386)
        self.check_disconnected(read("results/offline-ocrtrace.json"), 388)
        self.check_disconnected(read("results/offline-marginal.json"), 394)
        self.check_disconnected(read("results/offline-vectorcheck.json"), 398)
        self.check_disconnected(read("results/offline-openset.json"), 402)
        self.check_disconnected(read("results/offline-rankfusion.json"), 408)
        self.check_disconnected(read("results/offline-rankreply.json"), 408)

    def test_worker_memory_failures(self):
        before, after = [read(f"results/budget-{k}.json") for k in ("before", "after")]
        self.assertNotEqual(before.pop("engine"), after.pop("engine"))
        old, new = before.pop("rows"), after.pop("rows")
        self.assertEqual(before, after)
        self.assertEqual(after["script"], digest(HERE / "budget_failure.py"))
        self.assertEqual(after["protocol"], LOCK)
        self.assertEqual(
            after["isolation"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        self.assertEqual(after["limit_mib"], 3500)
        self.assertEqual(old.keys(), new.keys())
        self.assertEqual(len(new), 8)
        for key in ("boundary", "recovery", "admission"):
            self.assertEqual(old[key], new[key])
            self.assertEqual(new[key]["status"], "ok")
            self.assertEqual(new[key]["loads"], 0 if key == "admission" else 2)
            self.assertEqual(
                new[key]["participants"],
                ["bm25"] if key == "admission" else ["e5-small", "paraphrase-minilm"],
            )
        for key in ("first", "partial", "ask", "second", "tree"):
            with self.subTest(key=key):
                self.assertEqual(old[key]["status"], "ok")
                self.assertEqual(old[key]["calls"], ["embed", "embed"])
                self.assertTrue(old[key]["evidence"])
                row = new[key]
                count = 2 if key == "second" else 1
                self.assertEqual(row["calls"], ["embed"] * count)
                self.assertEqual(row["steps"], count + 1)
                self.assertIsNone(row["loads"])
                self.assertFalse(row["evidence"])
                self.assertEqual(row["participants"], [])
                self.assertEqual(
                    (row["status"], row["code"]), ("error", "resource_budget")
                )
                self.assertEqual(
                    row["memory"],
                    {
                        "cause": "tree" if key == "tree" else "worker",
                        "budget_mib": 3500,
                        "peak_tree_rss_kib": 3500 * 1024 + 1,
                    },
                )

    def test_peer_after_fault(self):
        trial = read("results/budget-queue.json")
        control = read("results/budget-after.json")
        self.assertEqual(trial["protocol"], LOCK)
        self.assertEqual(trial["script"], digest(HERE / "budget_queue.py"))
        self.assertEqual(trial["isolation"], control["isolation"])
        self.assertEqual(trial["models"], control["models"])
        self.assertEqual(len(set(trial["engines"])), 2)
        self.assertEqual(trial["marker_hits"], 0)
        self.assertEqual(trial["revoked_denied"], 2)
        self.assertEqual(set(trial["rows"]), {"tree", "exit", "late"})
        for fault, row in trial["rows"].items():
            self.assertEqual(
                row["failure"],
                "worker_failure" if fault == "exit" else "resource_budget",
            )
            self.assertEqual(row["worker_attempts"], 1)
            self.assertTrue(row["peer_ticket_seen"])
            self.assertTrue(row["peer_equal"])
            self.assertTrue(row["recovery_equal"])
            self.assertEqual((row["cross_denied"], row["own_ok"]), (2, 2))

    def test_denial_meter(self):
        baseline = read("results/dependencies-providerdeps.json")["live"]
        for stage in ("providerdeps", "admittrace"):
            proof = read(f"results/admission-cost-{stage}.json")
            source = f"results/offline-{stage}.json"
            self.assertEqual(proof["protocol"], LOCK)
            self.assertEqual(proof["adapter"], digest(HERE / "admission_cost.py"))
            self.assertEqual(proof["installation"], digest(HERE / source))
            self.assertEqual(
                proof["wheel"], read(source)["installation"]["candidate"]["wheel"]
            )
            for name, value in proof["helpers"].items():
                self.assertEqual(value, digest(HERE / name))
            self.assertEqual(proof["denials"]["parity"], 4)
            cases = proof["denials"]["cases"]
            self.assertEqual(
                set(cases),
                {
                    "model_excluded",
                    "quality_threshold",
                    "model_unavailable",
                    "resource_budget",
                },
            )
            for reason, row in cases.items():
                self.assertEqual(row["error"], reason)
                self.assertEqual(row["steps"], 1)
                if reason == "model_excluded" or stage == "admittrace":
                    self.assertIs(type(row["loads"]), int)
                    self.assertEqual(row["loads"], 0)
                else:
                    self.assertIsNone(row["loads"])
            if stage == "admittrace":
                baseline["cases"]["absent"]["loads"] = 0
            self.assertEqual(proof["repeat"], baseline)

    def test_dependency_recovery(self):
        for stage in ("eligibility", "providerdeps"):
            proof = read(f"results/dependencies-{stage}.json")
            source = f"results/offline-{stage}.json"
            self.assertEqual(proof["protocol"], LOCK)
            self.assertEqual(
                proof["adapter"], digest(HERE / "provider_dependencies.py")
            )
            self.assertEqual(proof["installation"], digest(HERE / source))
            self.assertEqual(
                proof["wheel"], read(source)["installation"]["candidate"]["wheel"]
            )
            for name, value in proof["helpers"].items():
                self.assertEqual(value, digest(HERE / name))
            faults = proof["faults"]
            self.assertEqual(faults["ok"]["choice"], "chain")
            self.assertEqual(faults["excluded"]["choice"], "standalone")
            for k in ("absent", "disabled", "unknown", "cycle"):
                fixed = stage == "providerdeps"
                self.assertEqual(
                    faults[k]["choice"], "standalone" if fixed else "chain"
                )
                self.assertEqual("chain" in faults[k]["ready"], not fixed)
            cases = proof["live"]["cases"]
            self.assertIsNone(cases["absent"]["loads"])
            self.assertEqual(cases["absent"]["error"], "model_unavailable")
            self.assertEqual(cases["excluded"]["error"], "model_excluded")
            self.assertEqual(cases["excluded"]["loads"], 0)
            self.assertEqual(cases["restored"]["status"], "ok")
            self.assertEqual(cases["restored"]["loads"], 1)

    def check_disconnected(self, trial, tests=174):
        self.assertEqual(trial["adapter"], digest(HERE / "disconnected_trial.py"))
        self.assertEqual(trial["probe"], digest(HERE / "wheel_probe.py"))
        self.assertTrue(trial["different_namespace"])
        self.assertEqual(
            trial["before_and_after"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        current = trial["installation"]
        previous = read("results/offline-cost.json")
        self.assertEqual(current["baseline"], current["rollback"])
        self.assertEqual(current["tests"], tests)
        for field in ("protocol", "adapter", "pins", "dependencies", "baseline"):
            self.assertEqual(current[field], previous[field])
        self.assertTrue(current["offline"])
        self.assertEqual(current["candidate"]["probe"], trial["probe"])
        self.assertTrue(current["candidate"]["legacy_cli"])
        self.assertEqual(current["candidate"]["stdio"]["contracts"], 35)

    def test_offline_alignment_rollback(self):
        self.check_rollback("alignment", 161)

    def check_rollback(self, name, tests):
        data = read(f"results/offline-{name}.json")
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "offline_trial.py"))
        self.assertEqual(data["pins"], digest(HERE / "local-cpu312.txt"))
        self.assertTrue(data["offline"])
        self.assertEqual(data["dependencies"], 130)
        self.assertEqual(data["tests"], tests)
        self.assertEqual(data["baseline"], data["rollback"])
        self.assertNotEqual(data["candidate"]["wheel"], data["baseline"]["wheel"])

    def test_apps_shortlist(self):
        trial = read("results/r04-apps-losses.json")
        self.assertEqual(trial["adapter"], digest(HERE / "apps_diagnostic.py"))
        self.assertEqual(trial["source"], digest(HERE / "results/r04-lexical.json"))
        original = read("results/r04-lexical.json")["trials"]["apps.default"]
        hit, miss = (trial["groups"][key] for key in ("hit", "miss"))
        self.assertEqual(hit["queries"] + miss["queries"], original["queries"])
        self.assertAlmostEqual(
            hit["queries"] / original["queries"], original["scores"]["hit16"]
        )
        self.assertEqual(miss["tie_at_cutoff"], 0)
        self.assertGreater(miss["rank_below_1000"], original["queries"] // 2)
        self.assertGreater(trial["median_rank"], 1000)
        for counts in (hit, miss):
            self.assertLessEqual(counts["shared_rare_word"], counts["shared_rare"])
            self.assertLessEqual(
                counts["zero_terms"] + counts["shared_rare"], counts["queries"]
            )

    def test_cosqa_shortlist(self):
        data = read("results/r04-cosqa.json")
        loss = read("results/r04-cosqa-losses.json")
        self.assertEqual(loss["source"], digest(HERE / "results/r04-cosqa.json"))
        self.assertEqual(loss["adapter"], digest(HERE / "coir_errors.py"))
        self.assertEqual(data["audits"], 20)
        self.assertEqual(data["failures"], 0)
        self.assertEqual(data["judged"], 500)
        self.check_shortlist(data, loss)

    def test_ruby_shortlists(self):
        losses = read("results/r04-ruby-losses.json")
        self.assertEqual(losses["adapter"], digest(HERE / "ruby_delta.py"))
        for suffix, name in (
            ("ruby", "CodeSearchNet.ruby"),
            ("ruby-ccr", "CodeSearchNet-ccr.ruby"),
        ):
            path = f"results/r04-{suffix}.json"
            data = read(path)
            loss = losses["trials"][name]
            self.assertEqual(loss["source"], digest(HERE / path))
            self.assertEqual(loss["adapter"], digest(HERE / "coir_errors.py"))
            self.assertEqual(data["audits"], 51)
            self.assertEqual(data["failures"], 0)
            self.assertEqual(data["judged"], 1261)
            self.assertLess(data["max_case"], data["receipt"]["case_seconds"])
            self.assertLessEqual(data["p50"], data["p95"])
            self.check_shortlist(data, loss)

    def check_shortlist(self, data, loss):
        counts = loss["counts"]
        for method in ("cross", "rrf"):
            pair = data["versus_bm25"][method]
            self.assertAlmostEqual(
                pair["delta"],
                data["scores"][method]["ndcg10"] - data["scores"]["bm25"]["ndcg10"],
            )
            self.assertEqual(counts[method], data["scores"][method]["hit10"])
            self.assertEqual(
                counts[method] - counts["bm25"],
                counts[method + "_gained"] - counts[method + "_lost"],
            )
            self.assertEqual(
                sum(
                    counts[method + "_" + k]
                    for k in ("both_missed", "lost", "kept", "gained")
                ),
                data["queries"],
            )
            self.assertLessEqual(
                counts["no_candidate"], counts[method + "_both_missed"]
            )

    def test_channel_trial(self):
        self.check_channels("channels", "channel", 37, 36, 6196, 3756083, 3690)

    def test_ltdb_trial(self):
        self.check_channels("ltdb", "ltdb", 14, 5, 0, 1400000, 1372)

    def test_mitdb_trial(self):
        self.check_channels("mitdb", "mitdb", 21, 13, 0, 9420000, 9207)

    def test_svdb_trial(self):
        self.check_channels("svdb", "svdb", 51, 31, 0, 9848400, 9628)

    def test_tsb_inventory_reconciliation(self):
        from tsb_coverage import coverage

        trial = read("results/q03-coverage.json")
        self.assertEqual(coverage(), trial)
        t = trial["totals"]
        self.assertEqual(t["total"], 1070)
        self.assertEqual(
            t["total"], t["acquired"] + t["terms_pending"] + t["catalogue_width"]
        )
        self.assertEqual(
            t["acquired"], t["scored"] + t["awaiting_score"] + t["interrupted"]
        )
        self.assertEqual(t["interrupted"], 1)

    def test_motion_trial(self):
        self.check_channels("motion", "motion", 59, 1, 0, 700142, 705)
        from additional_records import channel_transfer

        rows = list(channel_transfer("motion"))
        self.assertEqual(len(rows), 24)
        for row in rows:
            self.assertEqual(row.scope.split == "replay", row.scope.origin == "NAB")

    def check_channels(self, variant, source, n, multi, scaled, observations, windows):
        data = read(f"results/q03-{variant}.json")
        info = read(f"tsb-{source}-files.json")
        self.assertEqual(data["series"].keys(), info["files"].keys())
        rows = list(data["series"].values())
        self.assertEqual(len(rows), n)
        self.assertEqual(sum(r["channels"] > 1 for r in rows), multi)
        self.assertEqual(sum(r["scaled_channels"] for r in rows), scaled)
        self.assertEqual(sum(r["n"] for r in rows), observations)
        self.assertEqual(sum(r["windows"] for r in rows), windows)
        self.assertEqual(sum(r["missing"] for r in rows), 0)
        for r in rows:
            self.assertLess(r["elapsed"], data["receipt"]["case_seconds"])
            self.assertEqual(
                r["parity"], dict.fromkeys(("retrospective", "temporal"), [True] * 3)
            )
        for name, group in data["groups"].items():
            subset = [
                r
                for r in rows
                if "/".join([r["source"], r["kind"], r["split"]]) == name
            ]
            self.assertEqual(len(subset), group["series"])
            self.assertEqual(sum(r["n"] for r in subset), group["observations"])
            for method, stats in group["methods"].items():
                metrics = [r["metrics"][method] for r in subset]
                self.assertAlmostEqual(
                    sum(m["vus_pr"] for m in metrics) / len(subset),
                    stats["macro_vus_pr"],
                )
                for key in ("events", "detected", "alerts", "matched"):
                    self.assertEqual(sum(m[key] for m in metrics), stats[key])

    def test_full_coir_control(self):
        results = read("results/r04-lexical.json")
        audit = read("results/r04-overlap.json")
        self.assertEqual(audit["adapter"], digest(HERE / "coir_overlap.py"))
        self.assertEqual(audit["source"], digest(HERE / "results/r04-lexical.json"))
        trials = results["trials"]
        self.assertEqual(audit["trials"].keys(), trials.keys())
        self.assertEqual(sum(r["queries"] for r in trials.values()), 161815)
        self.assertEqual(sum(r["corpus"] for r in trials.values()), 2387299)
        for tag, r in trials.items():
            overlap = audit["trials"][tag]
            self.assertEqual(r["missing"] + r["unjudged"], 0)
            self.assertEqual(
                r["queries"], overlap["other"] + overlap.get("contained", 0)
            )
            for key in ("hit10", "hit16"):
                expected = overlap.get("contained_" + key, 0) + overlap["other_" + key]
                self.assertAlmostEqual(r["scores"][key], expected / r["judged"])
