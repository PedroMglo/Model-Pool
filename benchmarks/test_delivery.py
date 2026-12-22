"""Receipt integrity checks run without weights or access to local wheel files."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import delivery

from model_pool_mcp.qualification import seal


class Receipt(unittest.TestCase):
    def test_artifacts_match(self):
        pin = delivery.read(delivery.REPORT)
        delivery.verify_receipt(pin)
        self.assertEqual(len(pin["package"]), 46)
        self.assertEqual(len(pin["motor_tests"]), 38)
        self.assertEqual(len(pin["contents"]), 51)
        self.assertIn("alignment_profile.json", pin["package"])
        for path in delivery.CI:
            self.assertEqual(
                delivery.read(path)["suites"]["tests"]["tests"],
                seal(pin["motor_tests"]),
            )

    def test_mismatch(self):
        for section in ("contents", "package", "motor_tests", "ci"):
            pin = delivery.read(delivery.REPORT)
            pin[section][next(iter(pin[section]))] = "0" * 64
            with self.assertRaises(ValueError):
                delivery.verify_receipt(pin)
        with self.assertRaisesRegex(ValueError, "Wheel hash mismatch"):
            delivery.confirm_wheel(delivery.INSTALL, delivery.read(delivery.REPORT))

    def test_source_discrepancies(self):
        pin = delivery.read(delivery.REPORT)
        names = sorted(pin["package"])
        current = dict(pin["package"])
        del current[names[0]]
        current["unlisted"] = "f" * 64
        current[names[-1]] = "0" * 64
        self.assertEqual(
            delivery.compare(current, pin["package"]),
            {"added": ["unlisted"], "missing": [names[0]], "changed": [names[-1]]},
        )
        with (
            patch.object(delivery, "tree", return_value=current),
            patch.object(delivery, "verify_receipt"),
            patch.object(delivery, "digest", return_value=pin["pyproject"]),
            self.assertRaisesRegex(ValueError, "Source drift") as failure,
        ):
            delivery.validate(pin)
        self.assertNotIn("unlisted", str(failure.exception))

    def test_untracked_files(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            module = root / "module.py"
            module.write_text("value=1")
            (root / "__pycache__").mkdir()
            (root / "__pycache__/module.pyc").write_bytes(b"cache")
            (root / "data").write_bytes(b"x")
            (root / "other.pyc").write_bytes(b"unexpected")
            self.assertEqual(
                delivery.tree(root).keys(), {"module.py", "data", "other.pyc"}
            )
            (root / "alias.py").symlink_to(module)
            with self.assertRaisesRegex(ValueError, "symlink"):
                delivery.tree(root)
