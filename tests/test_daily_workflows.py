"""Release review across real checkout data, recorded measurements and CLI/MCP grants."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest
from model_pool_mcp.daily import ask
from model_pool_mcp.references import grant, revoke

ROOT = Path(__file__).resolve().parents[1]


class ReleaseReview(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        env = patch.dict(
            os.environ, {"XDG_RUNTIME_DIR": tmp.name, "MODEL_POOL_HOME": tmp.name}
        )
        env.start()
        self.addCleanup(env.stop)

    def cli(self, *args):
        return json.loads(
            subprocess.check_output([sys.executable, "-m", "model_pool_mcp.cli", *args])
        )

    def test_release_review_file_grants(self):
        source = ROOT / "src/model_pool_mcp/service.py"
        target = self.folder / "review.py"
        target.write_bytes(source.read_bytes())
        q = 'Para preparar a distribuição, mostra dependências e funções e procura "execution_slot" sem classificar nem executar o código.'
        expected = self.cli("ask", q, "--diagnostic", "--file", target)
        self.assertEqual(expected["status"], "ok")
        self.assertEqual(expected["execution"]["models_loaded"], 0)
        self.assertEqual(
            expected["result"]["literal"]["count"],
            source.read_text().count("execution_slot"),
        )
        ref = self.cli("grant", target, "--ttl", "60")["file_ref"]

        def review(token, preview=False):
            r = ask(
                AskRequest(
                    instruction=q,
                    file_ref=token,
                    preview=preview,
                    presentation="diagnostic",
                )
            )
            self.assertNotIn(str(target), str(r))
            self.assertNotIn(token, str(r))
            return r

        self.assertFalse(review(ref, True)["execution"]["steps"])
        self.assertEqual(review(ref)["result"], expected["result"])
        expires = grant(target, 1)["file_ref"]
        before = time.time()
        self.assertEqual(review(expires)["status"], "ok")
        while time.time() - before < 1.05:
            time.sleep(0.05)
        self.assertEqual(review(expires)["status"], "error")
        replacement = self.folder / "new.py"
        replacement.write_bytes((ROOT / "src/model_pool_mcp/provision.py").read_bytes())
        replacement.replace(target)
        self.assertEqual(review(ref)["status"], "error")
        revoke(ref)
        ref = grant(target)["file_ref"]
        self.cli("revoke", ref)
        self.assertEqual(review(ref)["status"], "error")
        link = self.folder / "link.py"
        link.symlink_to(source)
        self.assertEqual(ask(AskRequest(instruction=q), path=link)["status"], "error")

    @unittest.skipUnless(find_spec("sqlglot"), "requires code profile")
    def test_provider_cost_report(self):
        pilot = json.loads((ROOT / "docs/pilot.json").read_text())
        langs = sorted(
            {x["language"] for x in pilot["observations"] if "language" in x}
        )
        sql = f"""
        WITH timing AS (
           SELECT capability, language, avg(elapsed_ms) AS latency,
                  max(peak_tree_rss_kib) AS peak
           FROM pilot.observations WHERE language IN ({",".join(map(repr, langs))})
           GROUP BY capability, language
        ), candidates AS (
           SELECT p.id, t.*, dense_rank() OVER (
              PARTITION BY t.language ORDER BY t.latency
           ) AS position
           FROM timing t JOIN catalog.profiles p
           ON t.capability = p.task AND t.language = p.language
        )
        SELECT c.* FROM candidates c JOIN pilot.artifacts a ON c.id = a.model
        WHERE a.integrity = 'ok' AND c.position <= 5 ORDER BY c.language, c.position
        """
        path = self.folder / "cost.sql"
        path.write_text(sql)
        r = self.cli(
            "ask",
            "Que tabelas utiliza esta consulta para o relatório de custos? Mostra as referências e procura a expressão literal 'language' sem executar o SQL.",
            "--file",
            path,
            "--diagnostic",
        )
        self.assertEqual(r["status"], "ok")
        self.assertEqual(
            set(r["result"]["code"]["tables"]),
            {"pilot.observations", "catalog.profiles", "pilot.artifacts"},
        )
        self.assertIn("c.language", r["result"]["code"]["references"])
        self.assertEqual(r["result"]["literal"]["count"], sql.count("language"))
        self.assertEqual(r["execution"]["models_loaded"], 0)

    @unittest.skipUnless(find_spec("ortools"), "requires math profile")
    def test_download_budget(self):
        pilot = json.loads((ROOT / "docs/pilot.json").read_text())
        items = pilot["artifacts"]
        weights = [(item["bytes"] + 1048575) // 1048576 for item in items]
        models = json.loads((ROOT / "src/model_pool_mcp/catalog.json").read_text())[
            "models"
        ]
        scores = {m["id"]: len(m["capabilities"]) for m in models}
        values = [scores[item["model"]] for item in items]
        capacity = sum(weights) // 3
        r = ask(
            AskRequest(
                instruction="Com um terço do espaço disponível, encontra a melhor combinação de artefactos pelo valor individual, sem inferência.",
                inputs={"weights": weights, "values": values, "capacity": capacity},
            )
        )
        self.assertEqual(r["status"], "ok")
        self.assertLessEqual(sum(weights[i] for i in r["result"]["selected"]), capacity)
        best = max(
            sum(v for i, v in enumerate(values) if mask >> i & 1)
            for mask in range(1 << len(weights))
            if sum(w for i, w in enumerate(weights) if mask >> i & 1) <= capacity
        )
        self.assertEqual(r["result"]["total_value"], best)
        self.assertEqual(r["execution"]["generative_calls"], 0)
