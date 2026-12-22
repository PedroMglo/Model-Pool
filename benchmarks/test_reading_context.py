"""Audit aggregate reading receipts in reduced profiles without source documents."""

import json
import unittest
from collections import Counter

from check import HERE, LOCK, digest
from paired import paired
from squad_context_score import covers


def read(name):
    return json.loads((HERE / name).read_text())


class Reading(unittest.TestCase):
    def test_adjacent_answer_spans(self):
        parts = [[0, 1, 1, 5], [1, 1, 4, 8], [2, 1, 11, 18], [3, 2, 7, 14]]
        self.assertTrue(covers(parts, 1, [(2, 8)]))
        self.assertTrue(covers(parts[::-1], 1, [(7, 9), (11, 18)]))
        self.assertFalse(covers(parts, 1, [(7, 12)]))
        self.assertFalse(covers(parts, 2, [(5, 10)]))
        self.assertFalse(covers([], 2, [(1, 2)]))

    def test_context_isolation(self):
        info = read("results/context-isolation.json")
        self.assertEqual(info["protocol"], LOCK)
        self.assertEqual(info["adapter"], digest(HERE / "context_isolation.py"))
        for k, v in info["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        r = info["results"]
        self.assertEqual(r["cross_denied"], 4)
        self.assertEqual(len(set(r["engines"])), 2)
        self.assertEqual(r["opposite_marker_disclosures"], 0)
        self.assertTrue(
            r["busy_observed"] and r["revoked_active"] and r["revoked_preview"]
        )
        self.assertEqual(r["recovered"], 2)
        self.assertEqual(r["checked_contexts"], 5)
        self.assertEqual(r["split_passages"], 20)
        self.assertTrue(40 <= r["fragments"] <= 320)
        self.assertTrue(0 < r["cancel_exit_seconds"] < 10)

    def test_article_receipt(self):
        plan = read("squad-context-plan.json")
        data = read("results/squad-context.json")
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(data["plan"], digest(HERE / "squad-context-plan.json"))
        self.assertEqual(plan["adapter"], digest(HERE / "squad_context.py"))
        self.assertEqual(
            plan["isolation"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        for name, value in plan["helpers"].items():
            self.assertEqual(value, digest(HERE / name))
        self.assertEqual(
            plan["pins"]["paraphrase-minilm"],
            read("results/context-isolation.json")["model"],
        )
        self.assertEqual((plan["questions"], plan["articles"]), (10570, 48))
        self.assertEqual(len(data["cases"]), plan["articles"])
        self.assertEqual(set(data["results"]), set(plan["arms"]))
        for i, case in enumerate(data["cases"]):
            self.assertEqual(set(case["arms"]), set(plan["arms"]))
            self.assertLess(case["case_seconds"], plan["case_seconds"])
            if i % 8 == 0:
                self.assertEqual(len(case["parity"]), 3)
            else:
                self.assertNotIn("parity", case)
            for name, r in case["arms"].items():
                self.assertTrue(
                    0
                    <= r["first"]
                    <= r["context"]
                    <= r["paragraph"]
                    <= r["accepted"]
                    <= 1
                )
                self.assertTrue(r["first"] <= r["ranked"] <= r["accepted"])
                self.assertEqual(r["accepted"], int(r["error"] is None))
                self.assertEqual(bool(r["context_chars"]), bool(r["accepted"]))
                self.assertLessEqual(r["steps"], plan["policy"]["max_steps"])
                self.assertFalse(
                    set(r["models"]) & set(plan["arms"][name].get("exclude_models", []))
                )
                if name == "lexical":
                    self.assertEqual(r["loads"], 0)
                if name in ("cross", "reject", "lexical"):
                    self.assertEqual(r["split"], 0)
                if r["accepted"] and r["loads"] is not None:
                    self.assertEqual(r["loads"], len(r["models"]))

    def test_article_aggregates(self):
        data = read("results/squad-context.json")
        for arm, result in data["results"].items():
            rows = [c["arms"][arm] for c in data["cases"]]
            for k in (
                "accepted",
                "context",
                "first",
                "ranked",
                "steps",
                "split",
                "context_chars",
                "ranked_chars",
            ):
                self.assertEqual(result[k], sum(r[k] for r in rows))
            self.assertEqual(
                result["unknown_loads"], sum(r["loads"] is None for r in rows)
            )
            self.assertEqual(result["known_loads"], sum(r["loads"] or 0 for r in rows))
            self.assertEqual(
                result["models"], Counter(k for r in rows for k in r["models"])
            )
            self.assertEqual(
                result["errors"], Counter(r["error"] for r in rows if r["error"])
            )
            self.assertAlmostEqual(result["seconds"], sum(r["seconds"] for r in rows))
            self.assertEqual(result["p95"], sorted(r["seconds"] for r in rows)[45])
            self.assertEqual(
                result["context_minus_ranked"],
                paired((i, r["ranked"], r["context"]) for i, r in enumerate(rows)),
            )
            for other, d in result["versus"].items():
                self.assertEqual(
                    d,
                    paired(
                        (i, c["arms"][other]["context"], c["arms"][arm]["context"])
                        for i, c in enumerate(data["cases"])
                    ),
                )

    def test_migration(self):
        info = read("results/context-migration.json")
        self.assertEqual(info["protocol"], LOCK)
        self.assertEqual(info["adapter"], digest(HERE / "context_migration.py"))
        for k, v in info["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        installation = "results/offline-reading.json"
        self.assertEqual(info["installation"], digest(HERE / installation))
        trial = read(installation)["installation"]
        a, b = info["baseline"], info["candidate"]
        for key, version in (("baseline", a), ("candidate", b)):
            self.assertEqual(version["wheel"], trial[key]["wheel"])
            self.assertEqual(len(version["contracts"]), 35)
            self.assertEqual(len(version["executed"]), 5)
            self.assertEqual(len(version["prompts"]), 2)
            self.assertTrue(version["revoked"])
            self.assertIs(version["context"], key == "candidate")
            self.assertIs(version["new_option_accepted"], version["context"])
        self.assertNotEqual(a["wheel"], b["wheel"])
        self.assertEqual((a["files"], b["files"]), (32, 46))
        self.assertEqual((a["family_count"], b["family_count"]), (0, 35))
        for field in ("contracts", "executed", "prompts", "protocol"):
            self.assertEqual(a[field], b[field])
        for kind in ("contract", "input", "execution", "graph"):
            self.assertEqual(info[kind + "_differences"], [])
        self.assertFalse(info["ask_changed"])

    def test_meter_replay(self):
        info = read("results/encoder-meter.json")
        self.assertEqual(info["protocol"], LOCK)
        self.assertEqual(info["adapter"], digest(HERE / "encoder_meter.py"))
        self.assertEqual(info["plan"], digest(HERE / "squad-context-plan.json"))
        self.assertEqual(info["source"], digest(HERE / "results/squad-context.json"))
        plan = read("squad-context-plan.json")
        self.assertEqual(info["isolation"], plan["isolation"])
        historical = [
            c["arms"]["reject"] for c in read("results/squad-context.json")["cases"]
        ]
        missing = [i for i, r in enumerate(historical) if r["loads"] is None]
        controls = [i for i, r in enumerate(historical) if r["loads"] is not None][:2]
        self.assertEqual(len(missing), 14)
        self.assertEqual([r["case"] for r in info["cases"]], sorted(missing + controls))
        for r in info["cases"]:
            index = r["case"]
            old = historical[index]
            self.assertEqual(r["status"] == "ok", bool(old["accepted"]))
            self.assertEqual(r["steps"], old["steps"])
            self.assertEqual(r["unknown_before"], index in missing)
            self.assertEqual(r["loads"], 2 if index in missing else old["loads"])
            self.assertTrue(0 < r["peak"] <= plan["policy"]["max_mib"] * 1024)
            self.assertTrue(0 < r["seconds"] <= plan["policy"]["max_seconds"])
            if index in controls:
                self.assertEqual(r["rejected"], [])
                continue
            (op,) = r["rejected"]
            self.assertEqual(op["model"], "paraphrase-minilm")
            self.assertEqual(op["revision"], plan["pins"][op["model"]])
            self.assertEqual(op["error"], "token_limit")
            self.assertTrue(0 < op["peak_tree_rss_kib"] <= r["peak"])
            self.assertTrue(0 < op["elapsed_ms"] <= r["seconds"] * 1000 + 1)

    def test_prior_text_boundary(self):
        before = read("results/daily-meter-initial.json")
        after = read("results/daily-exactfile.json")
        self.assertEqual(sum(r["n"] for r in before), 655)
        failures = [row for r in before for row in r["failed"]]
        self.assertEqual(len(failures), 5)
        for _, name, goals, status in failures:
            self.assertEqual(
                (name, goals, status),
                ("implementation-060.md", ["count", "literal"], "clarify"),
            )
        for a, b in zip(before, after, strict=True):
            self.assertEqual(a["receipt"]["evaluator"], b["receipt"]["evaluator"])
            self.assertEqual(a["n"], b["n"])
            self.assertNotEqual(a["receipt"]["engine"], b["receipt"]["engine"])
            self.assertEqual(b["failed"], [])

    def test_exact_file_replay(self):
        before, after = [
            read(f"results/exactfile-{stage}.json") for stage in ("meter", "exactfile")
        ]
        self.assertNotEqual(before["wheel"], after["wheel"])
        self.assertEqual(before["document"], after["document"])
        self.assertEqual([k for k, _ in before["asks"]], [k for k, _ in after["asks"]])
        for r in (before, after):
            self.assertEqual(r["protocol"], LOCK)
            self.assertEqual(r["adapter"], digest(HERE / "exactfile_probe.py"))
            self.assertEqual(
                r["isolation"], read("squad-context-plan.json")["isolation"]
            )
            for name, value in r["helpers"].items():
                self.assertEqual(value, digest(HERE / name))
            name = "results/offline-" + r["stage"] + ".json"
            self.assertEqual(r["installation"], digest(HERE / name))
            self.assertEqual(
                r["wheel"], read(name)["installation"]["candidate"]["wheel"]
            )
            self.assertEqual(
                (r["files"], r["bytes"], r["characters"]), (46, 104050, 101204)
            )
            self.assertEqual(
                [s for _, s in r["asks"]], ["ok" if r is after else "clarify"] * 5
            )
            limit = 400000 if r is after else 100000
            self.assertEqual(
                r["limits"],
                [
                    [n, "ok" if n <= limit else "error"]
                    for n in (100000, 100001, 400000, 400001)
                ],
            )
