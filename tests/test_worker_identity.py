"""Only an anonymous Torch worker needs a numeric fallback for its cache label."""

import os
import unittest
from unittest.mock import patch

from model_pool_mcp.worker import _prepare_torch_user


class WorkerIdentity(unittest.TestCase):
    def test_numeric_label_only_if_unmapped(self):
        for cap in ("extract_entities", "analyze_document"):
            for error in (KeyError("uid"), OSError("no entry")):
                with (
                    self.subTest(cap=cap, error=error),
                    patch.dict(os.environ, {}, clear=True),
                    patch("getpass.getuser", side_effect=error),
                ):
                    _prepare_torch_user(cap)
                    self.assertEqual(dict(os.environ), {"USER": str(os.getuid())})

    def test_local_identity_unchanged(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch("getpass.getuser", return_value="local"),
        ):
            _prepare_torch_user("extract_entities")
            self.assertNotIn("USER", os.environ)

    def test_configured_name_unchanged(self):
        for key in ("USER", "LOGNAME", "USERNAME", "LNAME"):
            with patch.dict(os.environ, {key: "runner"}, clear=True):
                _prepare_torch_user("extract_entities")
                self.assertEqual(dict(os.environ), {key: "runner"})

    def test_other_workers_do_not_query_identity(self):
        with patch("getpass.getuser") as lookup:
            for cap in ("transcribe", "ocr", "embed", "solve_linear", "verify_claim"):
                _prepare_torch_user(cap)
            lookup.assert_not_called()
