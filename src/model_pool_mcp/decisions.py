"""Bilingual goals and constraints. Quoted data never contributes instructions."""

import re
import unicodedata
from dataclasses import dataclass, field

VIDEO = {"mp4", "mkv", "mov", "webm"}
AUDIO = {"mp3", "wav", "flac", "m4a", "ogg", "oga"}
AUDIO_FIELDS = {
    "sample_rate_hz": r"sampl(?:e|ing) (?:rate|frequency)|(?:taxa|frequencia) de amostragem",
    "channels": r"audio channels?|channel count|how many channels|canais de audio|(?:quantos|numero de) canais",
}
IMAGE = {"jpg", "png", "jpeg", "tiff"}
CODE = {
    "py": "python",
    "rs": "rust",
    "sql": "sql",
    "json": "json",
    "yml": "yaml",
    "yaml": "yaml",
}
TEXT = set(CODE) | {"csv", "tsv", "md", "txt", "log", "toml", "jsonl", "sh"}
QUOTES = (
    r"""["“«\x60]([^"”»\x60\n]+)["”»\x60]"""
    r"|(?<!\w)'([^'\n]+)'(?!\w)"
    r"|(?<!\w)‘((?:[^‘’\n]|’(?=\w))+)’(?!\w)"
)
LOOKUP = r"literal\w*|procura\w*|pesquisa\w*|search|find|look for|matches|localiza\w*|encontra\w*"
PATTERNS = {
    "duration": r"dura|duracao|duration|length|how long|tempo de (?:audio|video)",
    "metadata": r"metadata|metadados|codecs?|streams?|"
    + "|".join(AUDIO_FIELDS.values()),
    "cuts": r"cortes?|cuts?|mudancas? de cenas?|transicoes|scene (?:changes?|boundaries|detection)|detet\w* cenas|detect scenes",
    "frames": r"(?:extrai\w*|extra\w*|amostr\w*|sample|save|guarda\w*) (?:os |alguns |key )?(?:frames?|fotogramas?)|keyframes?",
    "ocr": r"ocr|texto (?:em ecra|apresentado|visivel|na imagem|do video)|on.screen text|read text|recognize text|reconhec\w* texto",
    "objects": r"objects?|objetos?",
    "visual": r"visual search|pesquisa visual|(?:find|search for|locate) (?:a |the )?scene|(?:procura|localiza|encontra) (?:uma |a )?cena",
    "transcribe": r"transcri\w*|transcrev\w*|transcrib\w*|asr|speech to text|legendas",
    "analyze_video": r"video analysis|analise de video",
    "multimodal": r"multimodal|full video analysis|analise completa",
    "page_count": r"quantas paginas|numero de paginas|cont\w* (?:as )?paginas|page count|how many pages|count (?:the )?pages",
    "read": r"(?:le|ler|leia|extrai\w*|extra\w*|mostra\w*|read|show|extract) (?:the |a |o )?(?:page|pagina|texto|text|pdf|documento|document)|(?:pagina|page) \d+",
    "layout": r"docling|layout|tabelas?|tables?",
    "invoice": r"total (?:da |desta |de |a pagar|com iva)|(?:invoice|grand) total|amount due|total (?:on|of|for) (?:this |the )?invoice|valor a pagar",
    "fields": r"campos|fields|numero (?:da |de )?fatura|invoice number|nif",
    "literal": LOOKUP + r"|ocorrencias?|occurrences?",
    "semantic": r"semantic\w*|similar passages|passagens semelhantes",
    "code": r"funcoes|funcao|functions?|classes?|simbolos|symbols?|imports?|importacoes|dependencias|dependencies|references?|referencias|estrutura|structure|diagnosticos?|diagnostics?|syntax|sintaxe|chaves|keys|metodos|methods|ast|lint",
    "align": r"align(?:ment)?|alinha\w*|momentos em que|moments? (?:when|where)|match passages|associa\w* passagens",
    "compare": r"compar\w*|diff|diferencas|differences",
    "count": r"(?:line|word|character) count|(?:quantas?|count|conta\w*|how many) (?:as |os |the )?(?:linhas|palavras|caracteres|words|lines|characters)",
    "stats": r"p50|p95|p99|percentil(?:e)?s?\s+(?:50|95|99)|media|mean|average|mediana?|desvio padrao|standard deviation|statistics|estatisticas?|soma|sum|minimum|maximum|minimo|maximo|agrega\w*|aggregat\w*",
    "rows": r"filtr\w*|filter\w*|ordena\w*|sort\w*|convert\w*|transform\w*|group by|agrupa\w*|rows?|registos",
    "anomalies": r"anomali\w*|outliers?|atipic\w*",
    "capacity_plan": r"capacity planning|capacity plan|planear capacidade|planeamento de capacidade|headroom|folga de capacidade",
    "forecast": r"forecast\w*|predict\w*|preve\w*|previs\w*",
    "posterior": r"bayes\w*|posterior",
    "linear": r"equations?|equac\w*|sistema linear|linear system|solve|resolve\w*",
    "constraints": r"constraints?|restricoes|inequalities|inequacoes",
    "optimize": r"best combination|melhor combinacao|optimi\w*|otimi\w*|knapsack",
    "verify": r"contradi\w*|contradict\w*|verific\w* (?:a |esta )?afirmacao|verific\w* (?:as |estas )?afirmacoes|verify (?:the |this |these )?claims?|entailment",
    "classify": r"classif\w*|categor\w*",
    "entities": r"entidades|entities|ner",
    "rerank": (
        r"rerank\w*|reorden\w*|rank passages"
        r"|orden\w* (?:as |os )?(?:passagens|trechos|excertos) (?:por|pela) relevancia"
        r"|sort (?:the )?(?:passages|excerpts) by relevance"
    ),
    "classify_intent": (
        r"intent classification|classificacao (?:de|da) intencao"
        r"|(?:classify|identify|determine|detect|what is) (?:the |this |user |the user['’]s )?intent"
        r"|(?:classifica(?:r)?|classifique|identifica(?:r)?|identifique|determina|deteta|qual e) (?:a |esta )?intencao"
        r"|classify (?:the |this )?(?:message|request|text) by intent"
        r"|classifica(?:r)? (?:o |a |este |esta )?(?:pedido|texto|mensagem) por intencao"
    ),
    "embed_code": r"code embeddings?|embeddings? de codigo",
    "embed": r"embed(?:dings?)?|vetoriz\w*|vectoriz\w*",
}
MODELS = {
    "ocr",
    "objects",
    "visual",
    "transcribe",
    "layout",
    "semantic",
    "align",
    "classify_intent",
    "embed_code",
    "entities",
    "verify",
    "classify",
    "rerank",
    "embed",
}
COMPONENT = {
    "objects": "detect_objects",
    "visual": "embed_image",
    "transcribe": "transcribe",
    "ocr": "ocr",
}
NEG = r"\b(?:nao|sem|evita\w*|exclui\w*|without|avoid|exclude|skip|never|no|not|nem|nor|do not|don.t)\b"


def normalize(value):
    return "".join(
        c
        for c in unicodedata.normalize("NFKD", value.casefold())
        if not unicodedata.combining(c)
    )


def matches(clause):
    found = {
        name
        for name, pattern in PATTERNS.items()
        if re.search(r"\b(?:" + pattern + r")\b", clause)
    }
    if "classify_intent" in found and "classify" in found:
        rest = re.sub(r"\b(?:" + PATTERNS["classify_intent"] + r")\b", " ", clause)
        if not re.search(r"\bclassif\w*\b", rest):
            found.remove("classify")
    return found


def verification_operands(text, arguments):
    """Keep the premise, hypothesis and any separate lookup in distinct roles."""
    bound = {}
    for marker in re.finditer(r"__arg(\d+)__", text):
        index = int(marker[1])
        if index >= len(arguments):
            return None
        prefix = text[: marker.start()].rstrip(" :\t\n")
        if re.search(r"\b(?:claim|afirmacao|hypothesis|hipotese)$", prefix):
            key = "claim"
        elif re.search(
            r"\b(?:evidence|evidencia|premise|premissa|prova|fonte|source"
            r"|against|using|based on|with|contra|usando|com base em|face a|com)$",
            prefix,
        ):
            key = "evidence"
        elif re.search(
            r"\b(?:find|search|look for|procura|pesquisa|encontra|query|consulta)"
            r"(?: literal)?(?: for| por)?$",
            prefix,
        ):
            key = "query"
        else:
            return None
        if key in bound or not arguments[index].strip():
            return None
        bound[key] = arguments[index]
    return bound


@dataclass
class Decision:
    language: str
    goals: list[str]
    excluded: set[str]
    query: str | None
    page: int | None
    positive: str
    missing: list[str]
    search_track: str | None = None
    arguments: list[str] = field(default_factory=list)
    pending: dict[str, str] = field(default_factory=dict)
    verification: dict[str, str] | None = field(default_factory=dict, repr=False)

    def describe(self, ext):
        return {
            "steps": self.goals,
            "excluded": sorted(self.excluded),
            "language": self.language,
            "missing": self.missing,
            **({"pending": dict(self.pending)} if self.pending else {}),
            "format": ext,
            "generation": "disabled",
            "semantic_planner": "disabled",
        }


def decide(instruction, ext, data):
    if not instruction.strip():
        page = data.page if "page" in data.model_fields_set else None
        return Decision("en", [], set(), data.query, page, "", [])
    quoted = []

    def mark(match):
        quoted.append(match[1] or match[2] or match[3])
        return f" \x00{len(quoted) - 1}\x00 "

    # Keep operand identity through negation and clause splitting. User-written
    # __argN__ tokens cannot identify an operand or revive a negated quote.
    raw = normalize(re.sub(QUOTES, mark, instruction.replace("\x00", " ")))
    raw = re.sub(
        r"\b[\w.-]+\.(?:py|rs|sql|md|json|yaml|yml|txt|csv|pdf|mp4|wav|oga|ogg|mp3|flac|m4a|docx|jpg|png)\b",
        " file ",
        raw,
    )
    pt = bool(
        re.search(
            r"\b(qual|quanto|que|quais|como|por|deste|desta|dura|analisa|calcula|otimiza|optimiza|selecao|classifica|classificar|classificacao|encontra|procura|identifica|quero|sem|nao|duracao|media|fatura|pagina\w*|funcoes|tabelas|equacoes|mostra|extrai|le|preve|deteta|os|uma|as|com|para|da|e)\b",
            raw,
        )
    )
    if re.search(
        r"\b(?:intencao|afirmacao|evidencia|quantos|amostragem|metadados|"
        r"transcrev\w*|transcri(?:cao|coes)|gravacao|analise de video|pesquisa visual|"
        r"entidades|alinha\w*|passagens|extracao|identificar|"
        r"anomalias?|atipic[oa]s?|ocorrencias?|estima(?:r|tiva)?|bayesian[oa]s?)\b",
        raw,
    ):
        pt = True
    # In a written system, a variable named e is not a language cue.
    if "=" in raw:
        if re.match(r"^\s*(?:please\s+)?solve\b", raw):
            pt = False
        elif re.match(
            r"^\s*(?:resolva\b|resolve\s*:|(?:resolve\s+)?(?:o\s+)?sistema\b|(?:resolve\s+)?(?:a\s+)?equacao\b)",
            raw,
        ):
            pt = True
    if pt:
        raw = re.sub(
            r"\bno\s+(?=ultimo (?:ponto|valor)|video|ficheiro|ecra|documento|codigo|pdf|audio|texto|arquivo|modulo|relatorio)",
            "em ",
            raw,
        )
    # A comma may introduce either another exclusion or a fresh instruction.
    # Only resume a quoted search after a leading modifier. Keep exclusion
    # lists ("without OCR, search, or ...") and trailing restrictions intact.
    raw = re.sub(
        r"^(\s*(?:sem|without)\b[^,;.!?\n]+),\s*"
        r"(?=(?:procura|pesquisa|encontra|search for|look for)\s+\x00\d+\x00"
        r"(?!\s*(?:,\s*)?(?:or|ou|nor|nem)\b))",
        r"\1. ",
        raw,
    )
    raw = re.sub(
        r",\s*(?=(?:calcula|mostra|extrai|lista|show|compute|list|give|indica|report|quero|le|count|conta|find|how|quanto|qual|what|deteta|transcreve)\b)",
        ". ",
        raw,
    )
    positive, excluded = [], set()
    for part in re.split(
        r"[;?\n]|!(?!=)|\.(?!\d)|\b(?:mas|but|instead|then|depois)\b", raw
    ):
        pieces = re.split(NEG, part)
        positive.append(pieces[0])
        for neg in pieces[1:]:
            deny, *resume = re.split(
                r"\b(?:e|and)\s+(?=(?:calcula|mostra|extrai|lista|show|compute|list|give|indica|report|quero)\b)",
                neg,
            )
            positive.extend(resume)
            blocked = matches(deny)
            if "semantic" in blocked or "visual" in blocked:
                blocked.discard("literal")
            excluded.update(blocked)
            if re.search(r"\b(?:models?|modelos?|inference|inferencia|ai|ia)\b", deny):
                excluded.update(MODELS)
            if re.search(r"\b(?:audio|speech|voz)\b", deny):
                excluded.add("transcribe")
            if ext in ("csv", "tsv") and re.search(
                r"\b(?:linhas|registos|records|dados individuais|raw data)\b", deny
            ):
                excluded.add("rows")
            if re.search(r"\b(?:frames|fotogramas)\b", deny):
                excluded.add("frames")
    arguments = []

    def operand(match):
        arguments.append(quoted[int(match[1])])
        return f"__arg{len(arguments) - 1}__"

    text = re.sub(r"__arg\d+__", f"__arg{len(quoted)}__", " ".join(positive))
    text = re.sub(r"\x00(\d+)\x00", operand, text)
    goals = matches(text)
    # When a system names the measured quantities before a colon, names
    # such as OCR describe the operands.
    if (
        "linear" in goals
        and "=" in raw
        and ":" in text
        and re.search(r"\b(?:equac\w*|equations?|linear system)\b", text)
        and re.search(
            r"\b(?:costs?|custos?|peaks?|picos?|tempos?|times?)\b", text.split(":")[0]
        )
    ):
        goals = {"linear"}
    verification = verification_operands(text, arguments)
    queries = arguments
    if "verify" in goals:
        lookup = (verification or {}).get("query")
        queries = [lookup] if lookup else []
    query = data.query or (queries[0] if queries else None)
    if "embed_code" in goals:
        goals.discard("embed")
    if data.code and not goals and re.search(r"\b(python|sql|rust|yaml)\b", text):
        goals.add("code")
    if ext == "pdf" and goals == {"ocr"} and re.search(r"\bpdf\b", text):
        goals = {"layout"}
    if ext in VIDEO and goals == {"ocr"} and re.search(r"\baudio\b", text):
        goals = {"analyze_video"}
    if "multimodal" in goals:
        goals.discard("analyze_video")
        goals.update(("cuts", "objects", "ocr", "transcribe", "metadata"))
        goals.remove("multimodal")
    if (
        ext in VIDEO | IMAGE
        and re.search(r"\b(?:text|texto)\b", text)
        and "semantic" not in goals
    ):
        goals.add("ocr")
        goals.discard("read")
    if ext in ("csv", "tsv"):
        goals.discard("layout")
        goals.discard("duration")
        # A filter can constrain an aggregate without authorising row output.
        if (
            goals & {"stats", "anomalies", "forecast", "posterior"}
            and "rows" in excluded
        ):
            goals.discard("rows")
        if re.search(r"\b(?:or|ou)\b", text) and re.search(r"[<>=]", text):
            goals.clear()
        if (
            re.search(r"\b(?:top|primeir[oa]s?|first)\s+\d+", text)
            and "rows" not in excluded
        ):
            goals.add("rows")
    if ext in CODE or data.code_language:
        if "layout" in goals:
            goals.add("code")
            goals.discard("layout")
        if "compare" in goals:
            goals.discard("code")
    if "cuts" in goals and "visual" in goals and not query:
        goals.remove("visual")
    if "align" in goals:
        goals.difference_update(("literal", "semantic"))
    # Generic verbs also introduce other operations ("find anomalies").
    # A separately requested literal lookup still needs a result or question.
    literal = any(
        re.search(r"\b(?:literal\w*|occurrences?|ocorrencias?)\b", clause)
        and not re.search(r"\b(?:semantic\w*|visual)\b", clause)
        # With numeric trials, occurrences can name the events being estimated.
        # Only suppress that noun in its own statistical clause.
        and not (
            data.values
            and not query
            and re.search(r"\b(?:" + PATTERNS["posterior"] + r")\b", clause)
            and not re.search(r"\b(?:" + LOOKUP + r")\b", clause)
        )
        for part in positive
        for clause in re.split(r"\b(?:and|e)\b|,", part)
    )
    if "visual" in goals or (
        not literal and ("semantic" in goals or (len(goals) > 1 and not query))
    ):
        goals.discard("literal")
    if "linear" in goals and "code" in goals and not data.matrix and "=" not in raw:
        goals.remove("linear")
    if "semantic" in goals:
        goals.discard("rerank")
    if "rerank" in goals:
        goals.discard("rows")
    if goals & {"invoice", "fields", "literal", "semantic", "count"} and not re.search(
        r"\b(?:le|ler|leia|read|show|extract|extrai|mostra) (?:a |o |the )?(?:page|pagina|text|texto|pdf|documento|document)\b",
        text,
    ):
        goals.discard("read")
    if (
        "rows" in goals
        and "stats" in goals
        and re.search(r"\b(?:agrupa\w* por|group\w* by)\b", text)
    ):
        goals.remove("rows")
    if "linear" in goals and goals & {"constraints", "optimize"}:
        # "Solve the constraints" has one goal. Keep both only when the
        # caller explicitly coordinates two uses of the same matrix.
        equation = r"\b(?:equations?|equac(?:ao|oes)|linear system|sistema linear)\b"
        constraint = rf"\b(?:{PATTERNS['constraints']})\b"
        parts = re.split(r"\b(?:and|e|or|ou)\b", text)
        if not (
            data.matrix
            and "constraints" in goals
            and any(
                re.search(equation, part) and not re.search(constraint, part)
                for part in parts
            )
            and any(
                re.search(constraint, part) and not re.search(equation, part)
                for part in parts
            )
        ):
            goals.remove("linear")
    if re.search(r"\b(?:or|ou)\b", text) and len(goals) > 1:
        goals.clear()
    page_pattern = r"\b(?:page|pagina)\s*(?:[:#]\s*)?(\d+)"
    page = re.search(page_pattern, text)
    if ext in IMAGE and "ocr" in excluded:
        excluded.update(("invoice", "fields", "count", "literal", "semantic"))
    if "ocr" in excluded and "layout" in goals:
        excluded.add("layout")
    if "rerank" in excluded:
        excluded.add("semantic")
    if "layout" in excluded and (ext == "sql" or data.code_language == "sql"):
        excluded.add("code")
    if "code" in excluded:
        excluded.add("compare")
    conflicts = goals & excluded
    goals -= excluded
    missing = ["ambiguous"] if conflicts and "multimodal" not in text else []
    track = None
    if ext in VIDEO | AUDIO and "literal" in goals and query:
        screen = bool(
            re.search(
                r"\b(?:ecra|tela|screen|on.screen|ocr|texto visivel|texto do video)\b",
                text,
            )
        )
        speech = bool(
            re.search(
                r"\b(?:transcript|transcricao|narracao|narration|spoken|fala)\b", text
            )
        )
        if ext in AUDIO:
            speech = True
        if screen == speech or ("ocr" if screen else "transcribe") in excluded:
            goals.difference_update(("literal", "ocr", "transcribe"))
            missing.append("track")
        else:
            track = "ocr" if screen else "transcribe"
            # A reference to a track is not a request for its complete contents.
            if not re.search(
                r"\b(?:transcrev\w*|transcribe|show|extract|extrai|mostra|read|le|recupera)\b",
                text,
            ):
                goals.discard(track)
    if (
        re.search(r"\b(?:pages|paginas)\s*[:#]?\s*\d+", text)
        or re.search(
            page_pattern + r"\s*(?:[-–—−,/]|and|or|ou|e|to|a|ate|through)\s*\d+", text
        )
        or (
            ext == "pdf"
            and (
                len({int(x) for x in re.findall(page_pattern, text)}) > 1
                or (page and not 1 <= int(page[1]) <= 100000)
                or re.search(r"\b(?:page|pagina)\s*[:#]?\s*[-−+]\s*\d", text)
                or re.search(page_pattern + r"(?:[.]\d|[^\W\d])", text)
            )
        )
    ):
        page = None
        missing.append("page")
        goals &= {"page_count"}
    pending = {}
    multiple_queries = not data.query and len(set(queries)) > 1
    claim = data.claim or (verification or {}).get("claim")
    evidence = data.evidence or (verification or {}).get("evidence")
    for goal in sorted(goals):
        if goal == "rerank" and data.rank_fusion is not None:
            continue
        if goal in ("visual", "literal", "semantic", "rerank") and multiple_queries:
            missing.append("one_query")
        elif goal in ("visual", "literal", "semantic", "rerank") and not query:
            missing.append("query")
        elif (
            goal == "verify"
            and not data.claim_pairs
            and not (
                verification is not None
                and claim
                and (evidence or ((data.passages or ext) and query))
            )
        ):
            missing.append("evidence")
        elif goal in ("classify", "entities") and not data.labels:
            missing.append("labels")
        elif (
            goal
            in (
                "duration",
                "metadata",
                "cuts",
                "frames",
                "transcribe",
                "objects",
                "visual",
                "ocr",
                "layout",
                "page_count",
                "read",
            )
            and not ext
        ):
            missing.append("file")
        else:
            continue
        pending[goal] = missing[-1]
        goals.remove(goal)
    return Decision(
        "pt" if pt else "en",
        [g for g in PATTERNS if g in goals],
        excluded,
        query,
        int(page[1])
        if page
        else (
            data.page
            if "page" in data.model_fields_set and "page" not in missing
            else None
        ),
        text,
        sorted(set(missing)),
        track,
        arguments,
        pending,
        verification,
    )
