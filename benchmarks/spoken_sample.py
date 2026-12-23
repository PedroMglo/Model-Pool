"""Freeze a content-disjoint PT/EN subset of the pinned MInDS-14 release."""

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from benchmarks.pcm_reference import reference

PLAN = Path(__file__).with_name("minds-vectors-plan.json")
SEAL = "9907045c37538ce74a7aba7f3d2b408f9ebc6dafdc226d8cd189c09279850a78"
LOCALES = ("pt-PT", "en-US")
EXPECTED = {"pt-PT": 604, "en-US": 563}
ROLES = ("gallery", "question")
PER_CLASS = 7
QUERIES = 3

# Fixed before retrieval. No source-specific names or expected answer strings.
TOPICS = (
    ("Usar o cartão fora do país", "Using my card in another country"),
    ("Alterar a morada de correspondência", "Change my mailing address"),
    ("A aplicação do telemóvel apresenta um erro", "The mobile app gives an error"),
    ("Limite de levantamentos na caixa automática", "Cash withdrawal limit at an ATM"),
    ("Consultar o saldo disponível", "Check my available balance"),
    ("Pedir financiamento para a minha empresa", "Request a loan for my business"),
    ("O cartão deixou de funcionar", "My card is not working"),
    ("Depositar dinheiro em numerário", "Deposit cash"),
    ("Gerir uma autorização de débito direto", "Manage a direct debit"),
    ("Bloquear temporariamente o cartão", "Temporarily freeze a card"),
    ("Autorizar um pagamento de montante elevado", "Authorise a large payment"),
    ("Abrir uma conta com outro titular", "Open a joint account"),
    ("Ver os últimos movimentos da conta", "View the latest transactions"),
    ("Pagar uma fatura de serviços", "Pay a utility bill"),
)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def prior(locale, ids):
    # The earlier minds_audio.py used context_migration.seal, including spaces.
    return set(
        sorted(
            ids,
            key=lambda i: sha(
                json.dumps(
                    ["audio-transfer", locale, i], sort_keys=True, allow_nan=False
                ).encode()
            ),
        )[:8]
    )


def selected(locale, data):
    groups = defaultdict(list)
    for i, row in enumerate(data):
        groups[row["intent_class"]].append(i)
    if set(groups) != set(range(len(TOPICS))) or len(data) != EXPECTED[locale]:
        raise ValueError("Missing classes")
    records = []
    for label, indices in sorted(groups.items()):
        blocked = prior(locale, indices)
        eligible = []
        for i in indices:
            if i < 8 or i in blocked:
                continue
            row = data[i]
            raw = row["bytes"]
            duration = reference(raw)["duration_seconds"]
            if not (5 <= duration <= 25 and row["transcription"].strip()):
                continue
            digest = sha(raw)
            eligible.append((sha(f"spoken-v1/{digest}".encode()), i, duration, digest))
        take = PER_CLASS + QUERIES
        if len(eligible) < take:
            raise ValueError("Insufficient independent clips")
        for j, (_, i, length, digest) in enumerate(sorted(eligible)[:take]):
            records.append(
                {
                    "language": locale[:2],
                    "label": label,
                    "source": digest,
                    "duration": length,
                    "reference": data[i]["transcription"],
                    "role": ROLES[int(j >= PER_CLASS)],
                    "index": i,
                }
            )
    return records


def manifest(rows):
    counts = Counter((r["language"], r["label"], r["role"]) for r in rows)
    expected = {
        (l[:2], k, role): n
        for l in LOCALES
        for k in range(len(TOPICS))
        for role, n in zip(ROLES, (PER_CLASS, QUERIES), strict=True)
    }
    if counts != expected or len({r["source"] for r in rows}) != len(rows):
        raise ValueError("Incomplete or overlapping gallery")
    return sha(json.dumps(rows, sort_keys=True, allow_nan=False).encode())


def read(folder):
    data = json.loads((folder / "source.json").read_text())
    rows = data["rows"]
    if not manifest(rows) == data["sha256"] == SEAL:
        raise ValueError("Source manifest changed")
    for row in rows:
        digest = row["source"]
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError("Unexpected filename")
        raw = (folder / f"{digest}.wav").read_bytes()
        if sha(raw) != digest or reference(raw)["duration_seconds"] != row["duration"]:
            raise ValueError("Unexpected clip revision")
    return rows


def prepare(root, folder):
    import pyarrow.parquet as pq

    plan = json.loads(PLAN.read_text())
    records = []
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for locale in LOCALES:
        key = locale + "/train-00000-of-00001.parquet"
        path = root / key
        with path.open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != plan["files"][key]:
                raise ValueError("Wrong pinned MInDS-14 release")
        data = pq.read_table(
            path, columns=["audio.bytes", "intent_class", "transcription"]
        ).to_pylist()
        for row in selected(locale, data):
            with (folder / (row["source"] + ".wav")).open("xb") as stream:
                stream.write(data[row["index"]]["bytes"])
            records.append(row)
    records.sort(key=lambda r: r["source"])
    seal = manifest(records)
    (folder / "source.json").write_text(
        json.dumps({"sha256": seal, "rows": records}, allow_nan=False) + "\n"
    )
    print(
        "Recordings",
        len(read(folder)),
        "seconds",
        round(sum(r["duration"] for r in records), 3),
        "seal",
        seal,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--new-folder", type=Path, required=True)
    args = parser.parse_args()
    prepare(args.root, args.new_folder)
