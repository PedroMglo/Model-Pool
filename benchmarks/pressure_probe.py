"""Synthetic compound-unit regression at MCP/CLI boundaries. No new scores."""

import asyncio
import json
from pathlib import Path

import units_trial as t
from check import HERE, digest, require

from model_pool_mcp import quantities

PAIRS = [
    (
        "Tower Alpha. Diameter 45 cm. Gauge 110/70 mm Hg.",
        "Torre Alpha. Diâmetro 45 m. Manómetro 110/70 mmHg.",
    ),
    (
        "Compressor Bravo. Cable 120 cm. Gauge 90/60 mm Hg.",
        "Compressor Bravo. Cabo 120 cm. Manómetro 90/60 mmHg.",
    ),
    (
        "Delta observatory. Tube 8 m. Reading 75/45 cm H2O.",
        "Observatório Delta. Tubo 8 cm. Leitura 75/45 cmH2O.",
    ),
    (
        "Museum Echo. Window 3 m. Reading 4/5 cm H₂O.",
        "Museu Echo. Janela 300 cm. Leitura 4/5 cmH₂O.",
    ),
    (
        "Station Foxtrot. Rail 70 mm. Sensor 99/33 mmHg.",
        "Estação Foxtrot. Carril 70 cm. Sensor 99/33 mm Hg.",
    ),
    (
        "Library Golf. Shelf 55 cm. Reading 75/55 mmHg.",
        "Biblioteca Golf. Prateleira 55 cm. Leitura 75/55 mm Hg.",
    ),
]
ORDER = [3, 2, 1, 5, 0, 4]


async def run():
    columns = [[p[0] for p in PAIRS], [PAIRS[k][1] for k in ORDER]]
    b = t.b
    pin = b.read(t.PLAN)
    isolation = b.network()
    require(isolation == pin["interface"], "Offline")
    with b.bitext.store(b.bitext.ENCODERS) as home:
        engine = b.fingerprint()
        async with b.server() as (client, protocol):
            refs = []
            results = {}
            try:
                for i, col in enumerate(columns):
                    path = home / f"{i}.txt"
                    path.write_text("\n".join(col))
                    refs.append(b.grant(path, ttl=1200)["file_ref"])
                for arm in t.ARMS[:2]:
                    results[arm] = await t.request(
                        client, refs, columns, arm, arm.endswith(".guard"), home
                    )
            finally:
                for ref in refs:
                    b.revoke(ref)
        require(engine == b.fingerprint(), "Drift")
    k, guard = t.ARMS[:2]

    def selected(row):
        require(all(ORDER[v] == u for u, v in row["links"]), "Unexpected candidate")
        return sorted(u for u, _ in row["links"])

    return {
        "script": digest(Path(__file__)),
        "engine": engine,
        "quantities": digest(Path(quantities.__file__)),
        "reference": digest(HERE / "units-plan.json"),
        "protocol": protocol,
        "network": isolation,
        "proposed": selected(results[k]),
        "accepted": selected(results[guard]),
        "expected": [1, 3, 5],
        "trace": results[guard].get("audit"),
        "calls": {
            name: {
                k: row[k]
                for k in ("steps", "seconds", "loads", "peak", "denials", "parity")
            }
            for name, row in results.items()
        },
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), sort_keys=True, allow_nan=False, indent=2))
