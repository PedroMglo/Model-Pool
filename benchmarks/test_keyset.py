"""Exercise the consumer without archives, dependencies or a private store."""

import hashlib
import io
import json
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from zipfile import ZipFile

from check import HERE, digest
from keyset_trial import PLAN, REPORT, consumer, inventory, substitute


class ArchiveConsumer(unittest.TestCase):
    def test_inventory_ignores_nested_record_as_manifest(self):
        buffer = io.BytesIO()
        with ZipFile(buffer, "w") as archive:
            archive.writestr("a,b", b"x")
            archive.writestr("other/a.dist-info/RECORD", b"x")
            archive.writestr(
                "a.dist-info/RECORD",
                '"a,b",,1\nother/a.dist-info/RECORD,,1\na.dist-info/RECORD,,\n',
            )
        declared, observed = inventory(buffer)
        self.assertEqual(declared, observed)
        self.assertEqual(len(observed), 2)

    def test_order_and_value_binding(self):
        rows = [("private-α", 6), ("items", 4)]
        expected = consumer.inputs(rows)
        self.assertEqual(expected, consumer.inputs(list(reversed(rows))))
        self.assertNotEqual(expected, consumer.inputs(substitute(rows)))
        self.assertNotEqual(expected, consumer.inputs([("private-α", 4), ("items", 6)]))
        stream = io.StringIO()
        consumer.write_inventory(stream, rows)
        self.assertNotIn("private", stream.getvalue())
        keys = [s.split(",")[0] for s in stream.getvalue().splitlines()[1:]]
        prefix = bytes([0, 0, 0, 64])
        digest_value = hashlib.sha256(
            b"".join(prefix + k.encode() for k in sorted(keys))
        ).hexdigest()
        self.assertEqual(
            expected["table_summary"]["expected_keys_sha256"], digest_value
        )

    def test_invalid_declarations(self):
        for rows in ([], [("k", 1), ("k", 2)], [("", 2)], [("k", False)], [("k", -1)]):
            with self.assertRaises(ValueError):
                consumer.inputs(rows)

    def test_audit(self):
        report = json.loads(REPORT.read_bytes())
        plan = json.loads(PLAN.read_bytes())
        self.assertEqual(plan["consumer"], digest(Path(consumer.__file__)))
        self.assertEqual(plan["adapter"], digest(HERE / "keyset_trial.py"))
        self.assertEqual(report["plan"], digest(PLAN))
        self.assertEqual(report["archives"], 130)
        self.assertEqual(report["entries"], 30581)
        self.assertEqual(report["events"], {"started": 11, "server": 1, "cli": 10})
        self.assertLess(report["max_case_seconds"], plan["case_seconds"])
        for arm, methods in report["methods"].items():
            for method, r in methods.items():
                self.assertEqual(
                    r["accepted"], 130 if arm == "original" or method == "count" else 0
                )
                self.assertTrue(0 < r["p50"] <= r["p95"] <= r["seconds"])


class CapabilityCheck(unittest.IsolatedAsyncioTestCase):
    async def test_old_server(self):
        tool = AsyncMock(return_value={"contracts": {"stats": {"table_summary": {}}}})
        with self.assertRaises(ValueError):
            await consumer.reconcile(tool, "token", [("x", 2)])
        tool.assert_awaited_once_with("capabilities")
