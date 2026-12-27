"""Render a reviewed PRD listener and per-domain OpenSSH public-key entries."""

import argparse
import base64
import hashlib
import ipaddress
import json
import re
import sys
from pathlib import Path
from string import Template

USERS = {domain: f"pdkp_{domain}_mcp_eval_prd" for domain in ("home", "personal")}
KEYS = {"host", *USERS}
INPUT_FIELDS = {
    "listen_ipv4", "gateway_ipv4", "dev_listen_ipv4", "return_ports", "dev_return_ports",
    "public_keys", "dev_fingerprints",
}
PRIVATE_NETWORKS = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10")))
FINGERPRINT = re.compile(r"SHA256:[A-Za-z0-9+/]{43}")
ED25519_HEADER = b"\x00\x00\x00\x0bssh-ed25519\x00\x00\x00\x20"


def fields(value, expected):
    if not isinstance(value, dict) or set(value) != expected:
        raise ValueError("Every reviewed field must be provided exactly once")
    return value


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated field in the reviewed listener input")
    return result


def private_ipv4(value):
    if not isinstance(value, str):
        raise ValueError("Use a literal private or Tailnet IPv4 address")
    address = ipaddress.IPv4Address(value)
    if not any(address in network for network in PRIVATE_NETWORKS):
        raise ValueError("Use a literal private or Tailnet IPv4 address")
    return str(address)


def public_key(value):
    if not isinstance(value, str) or "\r" in value or "\n" in value:
        raise ValueError("Use one Ed25519 public key per identity")
    parts = value.split(maxsplit=2)
    if len(parts) < 2 or parts[0] != "ssh-ed25519":
        raise ValueError("Use one Ed25519 public key per identity")
    blob = base64.b64decode(parts[1], validate=True)
    if not blob.startswith(ED25519_HEADER) or len(blob) != len(ED25519_HEADER) + 32:
        raise ValueError("Invalid Ed25519 public key encoding")
    fingerprint = base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")
    return f"ssh-ed25519 {parts[1]}", f"SHA256:{fingerprint}"


def render(value, part):
    cfg = fields(value, INPUT_FIELDS)
    listen_ip = private_ipv4(cfg["listen_ipv4"])
    gateway_ip = private_ipv4(cfg["gateway_ipv4"])
    if listen_ip == private_ipv4(cfg["dev_listen_ipv4"]):
        raise ValueError("PRD and DEV must have distinct listener addresses")

    ports = fields(cfg["return_ports"], USERS.keys())
    previous_ports = fields(cfg["dev_return_ports"], USERS.keys())
    all_ports = (*ports.values(), *previous_ports.values(), 2222)
    if any(type(port) is not int or not 1024 <= port <= 65535 for port in all_ports) or len(set(all_ports)) != 5:
        raise ValueError("The four PRD and DEV return ports must be distinct and separate from the listener")

    public = {key: public_key(value) for key, value in fields(cfg["public_keys"], KEYS).items()}
    previous_fingerprints = fields(cfg["dev_fingerprints"], KEYS).values()
    if any(not isinstance(value, str) or not FINGERPRINT.fullmatch(value) for value in previous_fingerprints):
        raise ValueError("Provide the three reviewed DEV key fingerprints")
    fingerprints = {fingerprint for _, fingerprint in public.values()}
    if len(fingerprints) != 3 or fingerprints.intersection(previous_fingerprints):
        raise ValueError("PRD must use distinct keys with no reuse from DEV")

    if part in USERS:
        return f'restrict,port-forwarding,permitlisten="127.0.0.1:{ports[part]}" {public[part][0]}\n'
    if part != "sshd_config":
        raise ValueError("Unknown listener output")
    template = Template(Path(__file__).with_name("sshd_config.in").read_text())
    return template.substitute(
        listen_ip=listen_ip, gateway_ip=gateway_ip, home_user=USERS["home"], personal_user=USERS["personal"],
        home_return=ports["home"], personal_return=ports["personal"],
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=("sshd_config", *USERS))
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise ValueError("Reviewed listener input exceeds 8 KiB")
        output = render(json.loads(raw, object_pairs_hook=unique_fields), args.part)
    except (OSError, ValueError):
        parser.exit(2, "Invalid reviewed PRD Model Pool listener inputs\n")
    sys.stdout.write(output)


if __name__ == "__main__":
    main()
