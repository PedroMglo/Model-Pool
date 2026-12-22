"""Run offline installation, live tests and rollback inside a temporary network namespace."""

import json
import subprocess
import sys
from pathlib import Path

from check import HERE, digest, require
from offline_trial import run


def network():
    root = Path("/proc/net")
    devices = [
        line.split(":", 1)[0].strip()
        for line in (root / "dev").read_text().splitlines()[2:]
    ]
    routes = (root / "route").read_text().splitlines()[1:]
    ipv6 = (root / "ipv6_route").read_text().splitlines()
    require(
        devices == ["lo"] and not routes and all(r.split()[-1] == "lo" for r in ipv6),
        "External interface or route",
    )
    return {
        "interfaces": devices,
        "ipv4_routes": len(routes),
        "external_ipv6_routes": 0,
    }


def check(bundle, parent):
    require(Path("/proc/self/ns/net").stat().st_ino != parent, "Shared namespace")
    initial = network()
    trial = run(bundle)
    require(network() == initial, "Network changed")
    return {
        "adapter": digest(Path(__file__)),
        "probe": digest(HERE / "wheel_probe.py"),
        "isolation": "unshare --map-current-user --net",
        "different_namespace": True,
        "before_and_after": initial,
        "installation": trial,
        "scope": "Linux. All child processes inherit the temporary network namespace. Loopback only. No claim about attempted connections, local Unix sockets or another host.",
    }


if __name__ == "__main__":
    if len(sys.argv) == 2:
        inode = Path("/proc/self/ns/net").stat().st_ino
        subprocess.run(
            [
                "unshare",
                "--map-current-user",
                "--net",
                sys.executable,
                str(Path(__file__).resolve()),
                sys.argv[1],
                str(inode),
            ],
            check=True,
        )
    else:
        print(json.dumps(check(Path(sys.argv[1]), int(sys.argv[2])), indent=2))
