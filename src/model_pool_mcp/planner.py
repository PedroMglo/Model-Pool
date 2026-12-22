"""Resolve a bounded intent; never ask an LLM to choose weights."""
import re
import unicodedata
from .contracts import PoolError, Request

INTENTS = {
    "read_page": r"\b(read page|ler pagina)\b",
    "analyze_video": r"\b(video|cenas|scenes|frames)\b",
    "detect_objects": r"\b(objects|objetos)\b",
    "embed_image": r"\b(visual search|image embedding|pesquisa visual)\b",
    "estimate_rate": r"\b(bayes|bayesian|bayesiana|posterior)\b",
    "verify_claim": r"\b(verif\w*|contradi\w*|entailment|claim|afirmacao|afirmacoes)\b",
    "classify": r"\b(classif\w*|categor\w*)\b",
    "embed": r"\b(embed\w*|vetoriz\w*|vectoriz\w*)\b",
    "rerank": r"\b(rerank\w*|reorden\w*|ranking|ordenar)\b",
    "inspect_python": r"\b(python|ast)\b",
    "extract_entities": r"\b(entidades|entities|ner)\b",
    "inspect_code": r"\b(estrutura do codigo|code structure|sql|rust|yaml)\b",
    "embed_code": r"\b(code embedding|embeddings de codigo)\b",
    "analyze_document": r"\b(docling|documento|document|pdf)\b",
    "ocr": r"\b(ocr|reconhecimento de texto)\b",
    "transcribe": r"\b(transcrev\w*|transcri\w*|transcrib\w*|audio)\b",
    "solve_linear": r"\b(sistema linear|linear system)\b",
    "check_constraints": r"\b(restricoes|constraints)\b",
    "optimize_selection": r"\b(otimiz\w*|optimiz\w*|knapsack)\b",
    "forecast": r"\b(previsao|forecast)\b",
    "detect_anomalies": r"\b(anomalias|anomalies)\b",
    "classify_intent": r"\b(intent classification|classificacao de intencao)\b",
}
REQUIRED = {
    "read_page":("file_b64","file_type"),
    "analyze_video":("file_b64","file_type"),"estimate_rate":("values",),
    "detect_objects":("file_b64","file_type"),"embed_image":("file_b64","file_type"),
    "verify_claim": ("claim", "evidence"), "classify": ("text", "labels"),
    "embed": ("texts", "embedding_role"), "rerank": ("query", "passages"),
    "inspect_python": ("code",), "extract_entities": ("text", "labels"),
    "inspect_code": ("code","code_language"), "embed_code": ("texts","embedding_role"),
    "classify_intent": ("text",), "analyze_document": ("file_b64","file_type"),
    "ocr": ("file_b64","file_type"), "transcribe": ("file_b64","file_type"),
    "solve_linear": ("matrix","values"), "check_constraints": ("matrix","values"),
    "optimize_selection": ("weights","values","capacity"), "forecast": ("values",),
    "detect_anomalies": ("matrix",),
}

def plan(req: Request) -> list[str]:
    if req.capabilities:
        steps = req.capabilities
    else:
        normalized = "".join(c for c in unicodedata.normalize("NFKD", req.prompt.casefold())
                             if not unicodedata.combining(c))
        steps = [cap for cap, pattern in INTENTS.items() if re.search(pattern, normalized)]
        if "analyze_video" in steps and req.inputs.file_type in ("mp4","mkv","webm","mov"):
            steps = ["analyze_video"]
        for specific,generic in [("embed_code","embed"),("embed_image","embed"),("classify_intent","classify")]:
            if specific in steps and generic in steps:
                steps.remove(generic)
        if "read_page" in steps and req.inputs.file_type=="pdf":
            steps=[s for s in steps if s not in ("ocr","analyze_document")]
        if "ocr" in steps and "analyze_document" in steps and req.inputs.file_type=="pdf":
            steps.remove("ocr")
        if not steps:
            raise PoolError("ambiguous_request", "Specify an intended capability or a supported intent in the prompt")
    if "verify_claim" in steps and not req.inputs.evidence and req.inputs.claim and req.inputs.query and req.inputs.passages:
        steps=["rerank",*(s for s in steps if s!="rerank")]
    if len(steps) > 4:
        raise PoolError("too_many_steps", "At most four operations")
    for step in steps:
        missing = [key for key in REQUIRED[step] if getattr(req.inputs, key) is None or getattr(req.inputs,key) == "" or getattr(req.inputs,key) == []]
        if step=="verify_claim" and "rerank" in steps and "evidence" in missing:
            missing.remove("evidence")
        if missing:
            raise PoolError("missing_inputs", f"{step} needs {', '.join(missing)}")
    return list(steps)


INTENT_LABELS = {
    "verify_claim":"verify a claim against supplied evidence", "classify":"classify text into provided categories",
    "embed":"create general text embeddings", "rerank":"rank supplied passages by relevance",
    "extract_entities":"extract named entities", "inspect_python":"inspect Python syntax",
    "inspect_code":"inspect source code structure", "embed_code":"create source code embeddings",
    "analyze_document":"extract document layout and tables", "ocr":"recognize text in a scanned image",
    "transcribe":"transcribe speech from audio", "solve_linear":"solve a linear system",
    "check_constraints":"check integer linear constraints", "optimize_selection":"optimize item selection under capacity",
    "forecast":"forecast future numeric observations", "detect_anomalies":"detect anomalies in numeric observations",
}
def eligible_intents(req):
    result = {}
    for cap,label in INTENT_LABELS.items():
        if all(getattr(req.inputs,k) is not None and getattr(req.inputs,k) != "" and getattr(req.inputs,k) != [] for k in REQUIRED[cap]):
            if cap in ("ocr","transcribe","analyze_document"):
                allowed = {"ocr":{"png","jpg","jpeg","tiff"},"transcribe":{"wav","mp3","flac","m4a","ogg"},
                           "analyze_document":{"pdf","docx","xlsx","pptx"}}[cap]
                if req.inputs.file_type not in allowed:
                    continue
            result[label] = cap
    return result
