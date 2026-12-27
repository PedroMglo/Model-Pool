import base64
import copy
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

import render

ROOT = Path(__file__).resolve().parent


def key(seed):
    raw = render.ED25519_HEADER + bytes([seed]) * 32
    return "ssh-ed25519 " + base64.b64encode(raw).decode() + " synthetic"


def reviewed_inputs():
    return {
        "listen_ipv4": "100.64.10.2", "gateway_ipv4": "10.20.30.10", "dev_listen_ipv4": "100.64.10.3",
        "return_ports": {"home": 21601, "personal": 21602},
        "dev_return_ports": {"home": 21611, "personal": 21612},
        "public_keys": {name: key(seed) for seed, name in enumerate(("host", "home", "personal"), start=1)},
        "dev_fingerprints": {
            name: render.public_key(key(seed))[1] for seed, name in enumerate(("host", "home", "personal"), start=4)
        },
    }


class RendererTest(unittest.TestCase):
    def test_scoped_listener_and_distinct_public_key_entries(self):
        cfg = reviewed_inputs()
        result = render.render(cfg, "sshd_config")
        self.assertIn("Port 2222\nListenAddress 100.64.10.2", result)
        self.assertIn("AllowUsers pdkp_home_mcp_eval_prd@10.20.30.10 pdkp_personal_mcp_eval_prd@10.20.30.10", result)
        self.assertIn("ForceCommand /usr/local/libexec/model-pool-prd-stdio", result)
        self.assertIn("PermitListen none", result)
        self.assertIn("Match User pdkp_home_mcp_eval_prd\n    PermitListen 127.0.0.1:21601", result)
        self.assertIn("Match User pdkp_personal_mcp_eval_prd\n    PermitListen 127.0.0.1:21602", result)
        for domain, port in cfg["return_ports"].items():
            public = render.public_key(cfg["public_keys"][domain])[0]
            self.assertEqual(render.render(cfg, domain), f'restrict,port-forwarding,permitlisten="127.0.0.1:{port}" {public}\n')

    def test_rejects_non_private_or_ambiguous_network_settings(self):
        cfg = reviewed_inputs()
        for value in ("0.0.0.0", "*,10.0.0.2", "127.0.0.1", "192.0.2.1", "::", "10.0.0.2/32", "10.0.0.2\nPermitTTY yes"):
            for field in ("listen_ipv4", "gateway_ipv4", "dev_listen_ipv4"):
                with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                    render.render(cfg | {field: value}, "sshd_config")
        with self.assertRaises(ValueError):
            render.render(cfg | {"listen_ipv4": cfg["dev_listen_ipv4"]}, "sshd_config")

    def test_rejects_return_ports_without_a_unique_prd_and_dev_assignment(self):
        cfg = reviewed_inputs()
        for value in (0, 1023, 65536, 2222, 21611, 21602, "21601", True):
            with self.subTest(value=value), self.assertRaises(ValueError):
                render.render(cfg | {"return_ports": {"home": value, "personal": 21602}}, "sshd_config")

    def test_rejects_reuse_across_domains_and_environments_or_key_injection(self):
        for value in (key(1), key(3), key(4), key(5), key(2) + "\n" + key(3), "from=\"*\" " + key(2)):
            with self.subTest(value=value), self.assertRaises(ValueError):
                cfg = reviewed_inputs()
                cfg["public_keys"]["home"] = value
                render.render(cfg, "sshd_config")

    def test_rejects_missing_or_duplicate_input_fields(self):
        cfg = reviewed_inputs()
        for field in cfg:
            with self.subTest(field=field), self.assertRaises(ValueError):
                value = copy.deepcopy(cfg)
                del value[field]
                render.render(value, "sshd_config")
        with self.assertRaises(ValueError):
            json.loads('{"listen_ipv4":"10.20.30.2","listen_ipv4":"10.20.30.3"}', object_pairs_hook=render.unique_fields)


class LauncherTest(unittest.TestCase):
    def test_force_command_only_launches_the_single_provider_for_the_account(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work).resolve()
            fake_id = root / "id"
            fake_id.write_text('#!/bin/sh\nprintf "%s\\n" "$SYNTHETIC_USER"\n')
            fake_id.chmod(0o700)
            launcher = root / ".local/opt/model-pool-mcp/bin/model-pool-mcp"
            launcher.parent.mkdir(parents=True)
            launcher.write_text('#!/bin/sh\nprintf "%s\\n" "$MODEL_POOL_CONSUMER" "$MODEL_POOL_PG_CONFIG"\n')
            launcher.chmod(0o700)
            provider = root / ".local/share/model-pool-mcp/postgres-provider.json"
            provider.parent.mkdir(parents=True)
            provider.touch(mode=0o600)
            env = {**os.environ, "HOME": str(root), "PATH": f"{root}:{os.defpath}", "SYNTHETIC_USER": render.USERS["home"]}

            def launch():
                return subprocess.run(["/bin/sh", str(ROOT / "launch-stdio")], env=env, capture_output=True, text=True)

            for domain in render.USERS:
                with self.subTest(domain=domain):
                    env["SYNTHETIC_USER"] = render.USERS[domain]
                    config = {"id": f"pdkp-{domain}-e5-prd-v1"}
                    provider.write_text(json.dumps(config if domain == "home" else [config]))
                    outcome = launch()
                    self.assertEqual(outcome.returncode, 0, outcome.stderr)
                    self.assertEqual(outcome.stdout.splitlines(), [render.USERS[domain], str(provider)])
            for invalid in ([{"id": "pdkp-personal-e5-prd-v1"}, {"id": "other"}], {"id": "pdkp-home-e5-prd-v1"}):
                provider.write_text(json.dumps(invalid))
                self.assertNotEqual(launch().returncode, 0)
            provider.write_text(json.dumps({"id": "pdkp-personal-e5-prd-v1"}))
            provider.chmod(0o644)
            self.assertNotEqual(launch().returncode, 0)
            provider.chmod(0o600)
            backing_file = provider.with_name("other-provider.json")
            provider.rename(backing_file)
            provider.symlink_to(backing_file)
            self.assertNotEqual(launch().returncode, 0)
            env["SYNTHETIC_USER"] = "pdkp_personal_mcp_eval_dev"
            self.assertEqual(launch().returncode, 126)
