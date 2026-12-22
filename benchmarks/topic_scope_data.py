"""Paired development questions and transfer to public transcript annotations."""

import json

import minds_audio as minds
import topic_repeat as prior
from check import HERE, digest, require
from intent_examples import normalize

from model_pool_mcp.qualification import seal

# Four supported classes followed by two named exclusions. The last two
# classes appear only in evaluation. Neither model receives those labels.
TOPICS = {
    "daily": [
        [
            "weather",
            "meteorologia",
            "weather",
            "previsão do tempo, chuva ou temperatura",
            "weather forecasts, rain or temperature",
        ],
        [
            "transport",
            "transportes",
            "transport",
            "viagens, horários, bilhetes ou trânsito",
            "travel, schedules, tickets or traffic",
        ],
        [
            "cooking",
            "cozinha",
            "cooking",
            "receitas e instruções para preparar alimentos",
            "recipes and instructions for preparing food",
        ],
        [
            "news",
            "notícias",
            "news",
            "notícias e acontecimentos da atualidade",
            "news and current events",
        ],
        [
            "takeaway",
            "entrega de refeições",
            "food delivery",
            "encomendar comida pronta ou consultar uma entrega",
            "ordering prepared food or checking a delivery",
        ],
        [
            "recommendation",
            "recomendações",
            "recommendations",
            "sugestões de locais, restaurantes ou eventos",
            "recommendations for places, restaurants or events",
        ],
        ["email"],
        ["lists"],
    ],
    "devices": [
        [
            "calendar",
            "agenda e eventos",
            "calendar and events",
            "consultar, alterar ou marcar compromissos",
            "checking, changing or scheduling appointments",
        ],
        [
            "alarm",
            "alarmes",
            "alarms",
            "programar, consultar ou cancelar um despertador",
            "setting, checking or cancelling an alarm clock",
        ],
        [
            "music",
            "música",
            "music",
            "preferências musicais, artistas e canções",
            "music preferences, artists and songs",
        ],
        [
            "iot",
            "casa inteligente",
            "smart home",
            "controlo de luzes e aparelhos domésticos",
            "controlling lights and household appliances",
        ],
        [
            "datetime",
            "data e hora",
            "date and time",
            "saber a hora ou a data",
            "finding the time or date",
        ],
        [
            "audio",
            "áudio",
            "audio",
            "ajustar o volume ou silenciar o som",
            "adjusting volume or muting sound",
        ],
        ["play"],
        ["social"],
    ],
    "minds": [
        [
            4,
            "saldo",
            "balance",
            "consultar o saldo disponível na conta",
            "checking the available account balance",
        ],
        [
            6,
            "problemas com cartão",
            "card problems",
            "resolver um problema de funcionamento do cartão",
            "resolving a malfunctioning bank card",
        ],
        [
            13,
            "pagamento de faturas",
            "bill payment",
            "pagar uma fatura ou conta de serviços",
            "paying a bill or utility invoice",
        ],
        [
            3,
            "limite de levantamento",
            "withdrawal limit",
            "consultar ou alterar o limite de levantamento no multibanco",
            "checking or changing an ATM withdrawal limit",
        ],
        [
            12,
            "movimentos recentes",
            "recent transactions",
            "ver os últimos movimentos da conta",
            "checking recent account transactions",
        ],
        [
            9,
            "bloqueio do cartão",
            "card freeze",
            "bloquear um cartão perdido ou roubado",
            "freezing a lost or stolen card",
        ],
        [7],
        [8],
    ],
}


def inventory():
    raw, groups, frozen = prior.prepare()
    require(frozen == json.loads(prior.PLAN.read_bytes()), "Repeat plan")
    data = {}
    for group, ids in groups.items():
        labels = [r[0] for r in TOPICS[group]]
        require(
            [r[:3] for r in TOPICS[group][:4]] == prior.t.GROUPS[group][:4],
            "Original names",
        )
        keys = ids.copy()
        for topic in labels[6:]:
            pool = [i for i, item in raw["en"].items() if item["scenario"] == topic]
            extra = sorted(pool, key=lambda i: seal(["unknown", i]))[:16]
            require(
                len(extra) == 16
                and all(raw["pt"][i]["scenario"] == topic for i in extra),
                "Parallel topics",
            )
            keys += extra
        for lang in raw:
            data[group + "-" + lang] = [
                (i, labels.index(raw[lang][i]["scenario"]), raw[lang][i]["utt"])
                for i in keys
            ]
    sources = json.loads((HERE / "minds-vectors-plan.json").read_bytes())["files"]
    require(
        all(digest(minds.INPUT / k) == v for k, v in sources.items()), "MInDS archive"
    )
    for lang, locale in prior.t.m.LOCALES.items():
        labels = minds.column(locale, "intent_class")
        texts = minds.column(locale, "transcription")
        seen = {""}
        rows = []
        for index, (code, *_) in enumerate(TOPICS["minds"]):
            items = [j for j, label in enumerate(labels) if label == code]
            kept = 0
            for j in sorted(items, key=lambda j: seal(["minds-topics", locale, j])):
                key = normalize(texts[j])
                if key not in seen:
                    seen.add(key)
                    rows.append((j, index, texts[j]))
                    kept += 1
                if kept == 16:
                    break
            require(kept == 16, "Too few transcripts")
        data["minds-" + lang] = sorted(
            rows, key=lambda row: seal(["order", locale, row[0]])
        )
    return data, sources


def catalog(panel):
    name, lang = panel.split("-")
    col = 1 + (lang == "en")
    rows = TOPICS[name]
    return (
        {row[col]: row[col + 2] for row in rows[:4]},
        {row[col]: row[col + 2] for row in rows[4:6]},
    )
