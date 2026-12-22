"""Read the public campaign index. Optional local counts never inspect labels."""

import argparse
import json
import re
from collections import Counter

from check import HERE, LOCK, digest, require, verify

RESULTS = HERE / "results"
ROOT = HERE.parent / "artifacts/benchmarks"
INDEX = HERE / "campaign.json"
# Each count describes private output slots, including recorded errors. Never
# infer elapsed time, success or qualification from a directory or a filename.
COUNTERS = {
    "Q03": ("transfer-*", r"U-\d+\.part\.json", 85),
    "D01": ("analyze_document-*", r"[a-f0-9]{64}\.json", 1403),
    "D03": ("rank-*", r"query-\d+\.json", 1091),
    "M02": ("detect-*", r"\d{12}\.jpg\.json", 5000),
    "M05": ("rank-*", r"query-\d+\.json", 847),
}


def local_counts(root=ROOT):
    data = root / "v1"
    result = {}
    for key, (folders, pattern, total) in COUNTERS.items():
        names = {
            path.name
            for path in (data / key).glob(folders + "/*.json")
            if re.fullmatch(pattern, path.name)
        }
        if names:
            result[key] = {"written": len(names), "total": total}
    # A resumed shard contains its original prefix. Count only the largest
    # contiguous file in each partition, without reading any individual records.
    partitions = {}
    for path in (data / "Q05").glob("replication-*/results-*.jsonl"):
        if not re.fullmatch(r"results-[012]\.jsonl", path.name):
            continue
        with path.open("rb") as f:
            count = sum(
                block.count(b"\n") for block in iter(lambda: f.read(1 << 20), b"")
            )
        partitions[path.name] = max(count, partitions.get(path.name, 0))
    if partitions:
        result["Q05"] = {"written": sum(partitions.values()), "total": 102520}
    for series, total in (
        ("channels", 3690),
        ("motion", 705),
        ("ltdb", 1372),
        ("mitdb", 9207),
        ("svdb", 9628),
    ):
        windows = 0
        for path in (data / "Q03" / series).glob("*.part.jsonl"):
            with path.open("rb") as f:
                windows += sum(
                    block.count(b"\n") for block in iter(lambda: f.read(1 << 20), b"")
                )
        if windows:
            result[f"Q03_{series}"] = {"written": windows, "total": total}
    sealed = data / "R04/lexical"
    if sealed.is_dir():
        trials = json.loads((HERE / "coir-files.json").read_text())["trials"]
        result["R04_lexical_configurations"] = {
            "written": sum((sealed / k / "seal.json").is_file() for k in trials),
            "total": len(trials),
        }
    clips = data / "M05/recognition"
    inventory = HERE / "ami-audio-files.json"
    if clips.is_dir() and inventory.is_file():
        files = json.loads(inventory.read_text())["files"]
        names = {
            f"{key}-{i:03}.json"
            for key, item in files.items()
            for i in range((item["frames"] + 4799999) // 4800000)
        }
        result["M05_asr"] = {
            "written": sum(
                1
                for p in clips.glob("*.json")
                if p.name in names
                and p.with_suffix(".started").is_file()
                and p.with_suffix(".started").stat().st_size == 64
            ),
            "total": len(names),
        }
    for key, directory, pattern, total in [
        ("Q01_household", data / "Q01/household", "[0-9]*.json", 2896),
        ("Q01_appliances", data / "Q01/appliances", "[0-9]*.json", 436),
        ("M01_coraa", data / "M01/pt-decoding", "whisper-*.json", 652),
        ("massive_pt", data / "massive/pt", "*.json", 132),
        ("massive_en", data / "massive/en", "*.json", 132),
        ("examples_pt", data / "massive/examples/pt", "*.json", 112),
        ("examples_en", data / "massive/examples/en", "*.json", 112),
        ("ocw", data / "ocw/predictions", "*.json", 44),
        ("symbols", data / "symbols/predictions", "*.json", 47),
        ("inventory", data / "wheel-inventory/cases", "*.json", 130),
        ("airport", data / "airport/cases", "*.json", 17),
        ("localization", data / "localization/predictions", "*.json", 115),
        ("Q07", data / "Q07/stdio", "case-*.json", 4752),
        ("R04", data / "R04/trial", "rank-*.json", 180),
        ("R04_contest", data / "R04/contest-trial", "rank-*.json", 221),
        ("R04_cosqa", data / "R04/reordered/cosqa.default", "[0-9]*.json", 500),
        ("R04_ruby", data / "R04/reordered/CodeSearchNet.ruby", "[0-9]*.json", 1261),
        (
            "R04_ruby_ccr",
            data / "R04/reordered/CodeSearchNet-ccr.ruby",
            "[0-9]*.json",
            1261,
        ),
    ]:
        if directory.is_dir():
            result[key] = {
                "written": sum(1 for p in directory.glob(pattern) if p.stat().st_size),
                "total": total,
            }
    for key, directory, expected in (
        (
            "R02_multinerd",
            data / "R02/multinerd/predictions",
            {f"{i:05}.json" for i in range(0, 17815, 128)},
        ),
        (
            "passage",
            data / "belebele/retrieval",
            {f"{lang}-{i:02}.json" for lang in ("por", "eng") for i in range(48)},
        ),
        (
            "peer_passages",
            data / "belebele/peers",
            {f"{lang}-{i:03}.json" for lang in ("por", "eng") for i in range(192)},
        ),
        (
            "faquad",
            data / "faquad/predictions",
            {f"{i:02}.json" for i in range(63)},
        ),
        (
            "article_titles",
            data / "pt-image-ir/titles",
            {f"{i:02}.json" for i in range(80)},
        ),
        (
            "support",
            data / "squad/support",
            {f"{i:02}.json" for i in range(48)},
        ),
        (
            "global_search",
            data / "squad/global",
            {f"{i:02}.json" for i in range(96)},
        ),
        (
            "article_cap",
            data / "squad/cap",
            {f"{i:02}.json" for i in range(48)},
        ),
        (
            "sciq",
            data / "sciq/predictions",
            {f"{i:04}.json" for i in range(1000)},
        ),
        (
            "cqa_english",
            data / "cqa-english/predictions",
            {f"{i:04}.json" for i in range(1570)},
        ),
        (
            "cqa_android_batches",
            data / "cqa-android/vectors",
            {f"{i}.json" for i in range(2964)},
        ),
        (
            "banking_batches",
            data / "banking77/vectors",
            {f"{i}.json" for i in range(1638)},
        ),
        (
            "clinc_batches",
            data / "clinc_oos/vectors",
            {f"{i}.json" for i in range(2596)},
        ),
        (
            "minds_batches",
            data / "minds/vectors",
            {f"{i}.json" for i in range(292)},
        ),
        *(
            (
                f"hint_{arm}_batches",
                data / "hint3" / arm,
                {f"{i}.json" for i in range(238)},
            )
            for arm in ("single", "team")
        ),
    ):
        if directory.is_dir():
            result[key] = {
                "written": sum(
                    p.name in expected
                    and not p.is_symlink()
                    and p.is_file()
                    and p.stat().st_size > 0
                    for p in directory.glob("*.json")
                ),
                "total": len(expected),
            }
    batches = sum(
        1
        for path in (root / "extraglue/trial").glob("*.json")
        if re.fullmatch(r"(e5-small|paraphrase-minilm)-\d{3}\.json", path.name)
    )
    if batches:
        result["extraGLUE"] = {"written": batches, "total": 376}
    bitext = root / "bitext/lines"
    if bitext.is_dir():
        names = {
            f"{arm}-{corpus}-{track}-{i}.json"
            for arm in (
                "lexical",
                "e5-small",
                "paraphrase-minilm",
                "dual_cosine",
                "consensus",
            )
            for corpus in ("tatoeba", "flores")
            for track in ("complete", "missing")
            for i in range(8)
        }
        result["bitext"] = {
            "written": sum(
                p.name in names and p.stat().st_size > 0 for p in bitext.glob("*.json")
            ),
            "total": len(names),
        }
    eac = root / "bitext/eac"
    if (eac / "receipt.json").is_file():
        batches = json.loads((eac / "receipt.json").read_text())["partitions"]
        result["EAC"] = {
            "written": sum(
                (eac / f"{arm}-{tag}.json").is_file()
                for tag in batches
                for arm in (
                    "lexical",
                    "e5-small",
                    "paraphrase-minilm",
                    "dual_cosine",
                    "consensus",
                )
            ),
            "total": 5 * len(batches),
        }
    return result


def protocol_evidence():
    files = ["stdio-051.json", "stdio-start.json", "stdio-continuity.json"]
    require(all((RESULTS / f).is_file() for f in files), "P01")
    revisions = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"}
    helpers = {
        name: digest(HERE / name)
        for name in (
            "stdio_protocols.py",
            "stdio_start.py",
            "isolation_probe.py",
            "context_migration.py",
            "observation/sitecustomize.py",
            "check.py",
            "disconnected_trial.py",
        )
    }
    for minor in (11, 12, 13):
        filename = f"p01-python3{minor}.json"
        data = json.loads((RESULTS / filename).read_bytes())
        ci = json.loads((RESULTS / f"ci3{minor}-stdio-start.json").read_bytes())
        require(
            data["protocol"] == LOCK
            and data["python"] == ci["python"]
            and data["python"].startswith(f"3.{minor}.")
            and data["sdk"] == dict(ci["packages"])["mcp"]
            and data["network"] == ci["isolation"]
            and data["wheel"] == ci["wheel"]
            and data["helpers"] == helpers
            and set(data["versions"]) == revisions,
            "P01 environment",
        )
        for revision, trial in data["versions"].items():
            require(
                trial["negotiated"] == revision
                and trial["scenarios"]
                == ["initialize", "discovery", "valid", "invalid"]
                and trial["contracts"] == 35
                and trial["rejected"] == 2
                and trial["traced"] == 3
                and trial["mean"] == 3
                and trial["preview_steps"] == 0
                and trial["recovery"] == ["pt", "en"],
                "P01 scenarios",
            )
        files.append(filename)
    return files


def campaign(index=INDEX):
    frozen = verify()
    entries = json.loads(index.read_text())
    require(set(entries) == set(frozen), "Incomplete campaign")
    results = {k: [] for k in frozen}
    for path in sorted(RESULTS.glob("*.json")):
        match = re.fullmatch(r"([qdmrc]\d{2})-.+\.json", path.name)
        if match:
            name = match[1].upper()
            require(name in frozen and name != "C01", "Unexpected result")
            results[name].append(path.name)
    results["P01"] = protocol_evidence()
    report = {}
    for key in frozen:
        state, action = entries[key]
        require(
            bool(action.strip())
            and state
            in {
                "parcial",
                "acesso",
                "direitos",
                "preparada",
                "reserva",
                "local",
                "consumidor",
            },
            "Invalid state",
        )
        require((key == "C01") == (state == "reserva"), "Protected reserve")
        if key == "Q03":
            totals = json.loads((RESULTS / "q03-coverage.json").read_text())["totals"]
            action += (
                f" Pontuadas {totals['scored']} de {totals['acquired']} séries adquiridas."
                f" Universo de {totals['total']} séries."
            )
        require(
            bool(results[key]) == (state in {"parcial", "local"}),
            "Results mismatch " + key,
        )
        report[key] = {"state": state, "next": action, "evidence": results[key]}
    return {
        "protocol": LOCK,
        "index": digest(index),
        "states": dict(Counter(v[0] for v in entries.values())),
        "external_partial": sum(v[0] == "parcial" for v in entries.values()),
        "challenges": report,
    }


def markdown(data):
    lines = [
        "# Estado das 27 provas",
        "",
        f"Há medições parciais em {data['external_partial']} das 24 provas de capacidade. As três provas de protocolo e agentes são contabilizadas à parte. Nenhuma qualificação decorre da mera presença de um relatório.",
        "",
        "Consultar o [protocolo](v1/protocolo.md), os [acessos](access-060.md) e a [análise dos resultados](qualification-060.md). Para contar os ficheiros locais de trabalho, incluindo falhas e sem duplicar retomas, usar `python benchmarks/campaign.py --local`.",
        "",
        "| ID | Estado | Próxima verificação | Relatórios |",
        "|---|---|---|---|",
    ]
    for key, row in data["challenges"].items():
        links = " · ".join(
            f"[{name[:-5].split('-', 1)[-1]}](results/{name})"
            for name in row["evidence"]
        )
        lines.append(f"| {key} | {row['state']} | {row['next']} | {links or '—'} |")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local", action="store_true")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    report = campaign()
    if args.local:
        print(json.dumps(local_counts(), indent=2))
    elif args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(markdown(report), end="")
