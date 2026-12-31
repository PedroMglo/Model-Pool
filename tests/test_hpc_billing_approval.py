import json
import os
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from scripts import hpc_accounts, t4_pilot_fixture


class BillingApprovalTest(TestCase):
    def test_exact_fresh_scope_and_workload_are_required(self):
        workload = t4_pilot_fixture.workload_for(None)
        now = hpc_accounts.utcnow()
        account, scope = "a" * 32, "b" * 64
        record = {
            "schema_version": 1,
            "account": account,
            "credential_scope": scope,
            "source": "operator-verified-google-cloud-billing",
            "billing_disabled": True,
            "observed_at": now.isoformat(),
            "resource": "t4",
            "workloads": [workload.workload_class],
        }
        with TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.json"
            path.touch(mode=0o600)
            with (
                patch.dict(os.environ, {"HPC_COLAB_BILLING_EVIDENCE": str(path)}),
                patch.object(hpc_accounts, "utcnow", return_value=now),
            ):
                path.write_text(json.dumps([record]))
                hpc_accounts.check_colab_approval(account, scope, "t4", workload)
                for args in (
                    ("c" * 32, scope, "t4", workload),
                    (account, "d" * 64, "t4", workload),
                    (account, scope, "tpu-v5e1", workload),
                    (
                        account,
                        scope,
                        "t4",
                        workload.model_copy(update={"visibility": "private"}),
                    ),
                ):
                    with self.assertRaises(ValueError):
                        hpc_accounts.check_colab_approval(*args)
                for invalid in (
                    [
                        {
                            **record,
                            "observed_at": (now - timedelta(minutes=15)).isoformat(),
                        }
                    ],
                    [
                        {
                            **record,
                            "observed_at": (now + timedelta(seconds=1)).isoformat(),
                        }
                    ],
                    [{**record, "billing_disabled": False}],
                    [{**record, "workloads": ["different-workload"]}],
                    [record, {**record, "billing_disabled": False}],
                ):
                    path.write_text(json.dumps(invalid))
                    with self.assertRaises(ValueError):
                        hpc_accounts.check_colab_approval(
                            account, scope, "t4", workload
                        )
