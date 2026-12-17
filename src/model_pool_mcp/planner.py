"""Resolve a bounded intent; never ask an LLM to choose weights."""
import re
import unicodedata
from .contracts import PoolError, Request

INTENTS = {
    "verify_claim": r"\b(verif\w*|contradi\w*|entailment|claim|afirmacao|afirmacoes)\b",
    "classify": r"\b(classif\w*|categor\w*)\b",
    "embed": r"\b(embed\w*|vetoriz\w*|vectoriz\w*)\b",
    "rerank": r"\b(rerank\w*|reorden\w*|ranking|ordenar)\b",
    "inspect_python": r"\b(python|ast)\b",
    "extract_entities": r"\b(entidades|entities|ner)\b",
}
REQUIRED = {
    "verify_claim": ("claim", "evidence"), "classify": ("text", "labels"),
    "embed": ("texts", "embedding_role"), "rerank": ("query", "passages"),
    "inspect_python": ("code",), "extract_entities": ("text", "labels"),
}

def plan(req: Request) -> list[str]:
    if req.capabilities:
        steps = req.capabilities
    else:
        normalized = "".join(c for c in unicodedata.normalize("NFKD", req.prompt.casefold())
                             if not unicodedata.combining(c))
        steps = [cap for cap, pattern in INTENTS.items() if re.search(pattern, normalized)]
        if not steps:
            raise PoolError("ambiguous_request", "Specify an intended capability or a supported intent in the prompt")
    if len(steps) > 4:
        raise PoolError("too_many_steps", "At most four operations")
    for step in steps:
        missing = [key for key in REQUIRED[step] if not getattr(req.inputs, key)]
        if missing:
            raise PoolError("missing_inputs", f"{step} needs {', '.join(missing)}")
    return list(steps)
