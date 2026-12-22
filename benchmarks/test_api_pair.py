"""Keep replay routing evidence distinct from new independent examples."""

import unittest
from types import SimpleNamespace

import api_pair_records as pair
from check import HERE, digest
from readiness import ask_gaps


class ApiPair(unittest.TestCase):
    def test_explicit_and_inferred_template_control(self):
        before, after = [
            pair.read(HERE / f"results/api-language-{stage}.json")
            for stage in ("before", "after")
        ]
        self.assertNotEqual(before["wheel"], after["wheel"])
        for data, build in ((before, "vectorbatch"), (after, "planlang")):
            install = pair.read(HERE / f"results/offline-{build}.json")["installation"]
            self.assertEqual(data["wheel"], install["candidate"]["wheel"])
            self.assertEqual(data["adapter"], digest(HERE / "api_language.py"))
            self.assertEqual(data["plan"], pair.PLAN_SHA)
            self.assertFalse(data["promotion"])
            self.assertEqual(len(data["cases"]), 32)
            n = 64 if data is before else 128
            self.assertEqual(
                data["events"], {"started": n + 1, "server": 1, "worker": n}
            )
            for field in ("preview_language_errors", "result_language_errors"):
                self.assertEqual(data[field], {"pt": 32} if data is before else {})
            for field, column in (("changed_hits", 1), ("changed_scores", 0)):
                self.assertEqual(
                    data[field],
                    sum(
                        r["pt_analyze"][column] != r["en_analyze"][column]
                        for r in data["cases"]
                    ),
                )
        self.assertEqual(after["verified_templates"], {"pt": 64, "en": 64})
        replay = pair.read(pair.REPORT)
        for language in ("pt", "en"):
            self.assertEqual(after["identical_by_language"][language], 32)
            key = language + "_analyze"
            for old, new, spoken in zip(
                before["cases"],
                after["cases"],
                replay["arms"][language]["measurements"],
                strict=True,
            ):
                self.assertEqual(old[key], new[key])
                self.assertEqual(new[key], new[language + "_ask"])
                self.assertEqual(new[key][1], spoken["classified"])
            self.assertEqual(
                after["correct"][key], sum(r[key][1] for r in after["cases"])
            )

    def test_population(self):
        rows = list(pair.records())
        self.assertEqual(len(rows), 12)
        for lang in ("pt", "en"):
            arm = [r for r in rows if r.scope.language == lang]
            self.assertEqual(len(arm), 6)
            self.assertEqual(sum(r.cases for r in arm), 136)
            self.assertEqual(sum(r.decisions.accepted for r in arm), 32)
            for r in arm:
                self.assertEqual((r.scope.channel, r.scope.split), ("ask", "replay"))
                self.assertEqual(r.decisions.traced, r.cases)
                self.assertEqual(r.decisions.selected_correctly, r.cases)
                self.assertTrue(r.blockers())

    def test_recount_and_controls(self):
        base = pair.read(pair.BASELINE)
        pin = pair.read(pair.PLAN)
        for mutate in (
            lambda arm: arm["measurements"][0].update(gold=-1),
            lambda arm: arm["pooled"].update(classified=33),
            lambda arm: arm["events"].update(online_worker=1),
            lambda arm: arm["resources"]["embed"].update(calls=3),
            lambda arm: arm["resources"]["semantic"].update(controls=0),
            lambda arm: arm["resources"]["rerank"].update(max=60),
            lambda arm: arm["measurements"][1]["answers"].update(rerank=True),
            lambda arm: arm["resources"].pop("classify"),
        ):
            report = pair.read(pair.REPORT)
            mutate(report["arms"]["en"])
            with self.assertRaises(ValueError):
                pair.audit(report, pin, base)

    def test_language_receipt(self):
        report = pair.read(pair.REPORT)
        report["parity"] = not report["parity"]
        with self.assertRaises(ValueError):
            pair.audit(report, pair.read(pair.PLAN), pair.read(pair.BASELINE))

    def test_gaps_ignore_structured_repeats_and_mixed_tags(self):
        def row(cap, lang, channel="ask"):
            return SimpleNamespace(
                scope=SimpleNamespace(channel=channel, capability=cap, language=lang)
            )

        rows = [
            row("align", "en-pt"),
            row("embed", "pt-PT"),
            row("embed", "en-US"),
            row("embed_code", "pt"),
            row("embed_code", "pt"),
            row("embed_code", "en", "analyze"),
            row("semantic", "multilingual"),
        ]
        lines = ask_gaps(rows)
        self.assertIn("4 têm pelo menos", lines[2])
        self.assertIn("1 têm registos", lines[2])
        self.assertIn("`rerank`", lines[-2])
        self.assertNotIn("`embed`", lines[-1])
        self.assertTrue(lines[-1].endswith("`align`, `embed_code`, `semantic`"))
