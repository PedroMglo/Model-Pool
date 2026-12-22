"""Small bilingual intent audit. Execute locally after installing core."""

import json
from model_pool_mcp.contracts import Request
from model_pool_mcp.service import execute

# Index 0 is entity extraction, 1 is categorization. None requires abstention.
CASES = {
    "pt": [
        ("Extrai as entidades mencionadas no contrato.", 0),
        ("Que pessoas e empresas aparecem na mensagem?", 0),
        ("Classifica o pedido por assunto.", 1),
        ("Escolhe uma categoria para esta reclamação.", 1),
        ("Olá, como estás?", None),
        ("Analisa estes dados.", None),
        ("Identifica nomes próprios e localidades.", 0),
        ("Lista as organizações referidas no artigo.", 0),
        ("Quero uma etiqueta para o tema desta notícia.", 1),
        ("Em que grupo devo colocar este texto?", 1),
        ("Resume o relatório.", None),
        ("Reescreve com frases mais curtas.", None),
    ],
    "en": [
        ("Extract named entities from the email.", 0),
        ("Which people and cities appear in the memo?", 0),
        ("Classify this message by topic.", 1),
        ("Pick a category for this ticket.", 1),
        ("Hello there.", None),
        ("Can you help me?", None),
        ("List the company names mentioned here.", 0),
        ("Find all references to people and places.", 0),
        ("Assign this article a subject label.", 1),
        ("Which group does this comment belong to?", 1),
        ("Write a short summary.", None),
        ("Translate this into French.", None),
    ],
}


def metrics(rows, threshold, margin):
    chosen = [r for r in rows if r["score"] >= threshold and r["margin"] >= margin]
    hits = sum(r["expected"] == r["top"] for r in chosen)
    return {
        "n": len(rows),
        "accepted": len(chosen),
        "correct": hits,
        "precision": hits / len(chosen) if chosen else None,
        "recall": hits / sum(r["expected"] is not None for r in rows),
        "false_accepts": sum(r["expected"] is None for r in chosen),
        "coverage": len(chosen) / len(rows),
    }


def main():
    labels = ["extract named entities", "classify text into provided categories"]
    rows = []
    for language, cases in CASES.items():
        for index, (text, expected) in enumerate(cases):
            result = execute(
                Request(
                    language=language,
                    capabilities=["classify_intent"],
                    inputs={"text": text, "labels": labels},
                )
            )
            if result["status"] != "ok":
                raise RuntimeError(result["error"]["code"])
            op = result["operations"][0]
            ranking = op["result"]["labels"]
            row = {
                "language": language,
                "index": index,
                "expected": expected,
                "top": labels.index(ranking[0]["label"]),
                "score": ranking[0]["score"],
                "margin": op["result"]["margin"],
                "ms": op["elapsed_ms"],
                "tree_kib": op["peak_tree_rss_kib"],
            }
            rows.append(row)
    train = [r for r in rows if r["index"] < 6]
    test = [r for r in rows if r["index"] >= 6]
    candidates = [(score, margin) for score in (0.4, 0.6, 0.8, 0.9) for margin in (0.1, 0.2, 0.3)]

    def objective(pair):
        stats = metrics(train, *pair)
        return stats["correct"] - 3 * (stats["accepted"] - stats["correct"]), pair

    best = max(candidates, key=objective)
    print(
        json.dumps(
            {
                "revision": op["provenance"]["revision"],
                "rows": rows,
                "default": metrics(rows, 0.8, 0.2),
                "best_dev": best,
                "development": metrics(train, *best),
                "held_out": metrics(test, *best),
                "default_held_out": metrics(test, 0.8, 0.2),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
