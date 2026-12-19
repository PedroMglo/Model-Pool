"""CPU ONNX adapter; no PyTorch, no remote model code."""
import json
from pathlib import Path
from .contracts import PoolError

def load_tokenizer(path):
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(str(path))
    tokenizer.no_truncation()
    tokenizer.no_padding()
    return tokenizer

class Engine:
    def __init__(self, directory: Path, threads: int, artifacts: dict[str, str], *, tokenize=True):
        import numpy as np
        import onnxruntime as ort
        self.np = np
        if tokenize:
            self.tokenizer = load_tokenizer(directory / artifacts["tokenizer.json"])
        self.config = json.loads((directory / artifacts["config.json"]).read_text())
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        self.session = self._open_session(ort, directory / artifacts["model.onnx"], opts)

    @staticmethod
    def _open_session(ort, model_path, options):
        return ort.InferenceSession(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )

    def infer(self, first: str, second: str | None = None, output: str = "logits"):
        enc = self.tokenizer.encode(first, second)
        if len(enc.ids) > 512:
            raise PoolError("token_limit", "Input exceeds 512 tokens; split explicitly")
        data = {"input_ids": [enc.ids], "attention_mask": [enc.attention_mask],
                "token_type_ids": [enc.type_ids]}
        return self._run_tokens(data, output), self.np.asarray(enc.attention_mask)

    def _run_tokens(self, data, output):
        np = self.np
        inputs = {}
        for spec in self.session.get_inputs():
            if spec.name not in data or spec.type not in ("tensor(int64)", "tensor(int32)"):
                raise PoolError("incompatible_model", f"Unsupported ONNX input: {spec.name}")
            inputs[spec.name] = np.asarray(data[spec.name], dtype=np.int64 if spec.type.endswith("64)") else np.int32)
        if output not in [x.name for x in self.session.get_outputs()]:
            raise PoolError("incompatible_model", f"Missing ONNX output {output}")
        result = self.session.run([output], inputs)[0]
        if not np.isfinite(result).all():
            raise PoolError("invalid_output", "Non-finite ONNX output")
        return result

    def _embedding_vector(self, hidden, mask, expected_dim):
        np = self.np
        if hidden.shape != (1, len(mask), expected_dim):
            raise PoolError("incompatible_model", "Unexpected embedding hidden shape")
        vec = (hidden[0] * mask[:, None]).sum(axis=0) / max(1, mask.sum())
        norm = np.linalg.norm(vec)
        if not np.isfinite(norm) or norm == 0:
            raise PoolError("invalid_output", "Invalid embedding norm")
        return (vec / norm).tolist()

    def nli(self, premise: str, hypothesis: str) -> dict:
        logits, _ = self.infer(premise, hypothesis)
        logits = logits.reshape(-1)
        labels = {int(i): str(label).lower() for i, label in self.config["id2label"].items()}
        if set(labels) != set(range(3)) or set(labels.values()) != {"entailment", "neutral", "contradiction"} or len(logits) != 3:
            raise PoolError("incompatible_model", "Unknown NLI label mapping")
        exp = self.np.exp(logits - logits.max())
        return {labels[i]: float(exp[i] / exp.sum()) for i in labels}

    def run(self, capability: str, data: dict, language: str, *, token_counts=None) -> dict:
        if capability == "verify_claim":
            scores = self.nli(data["evidence"], data["claim"])
            return {"relation": max(scores, key=scores.get), "scores": scores,
                    "limitations": ["Only relation to supplied evidence; no external fact verification. Scores are uncalibrated."]}
        if capability in ("classify", "classify_intent"):
            template = "Este texto é sobre {}." if language == "pt" else "This text is about {}."
            items = []
            labels = data["labels"]
            if capability == "classify_intent" and not labels:
                labels = ["verify evidence","classify text","embed text","rank passages","extract entities","inspect code","analyze a document","recognize text in an image","transcribe audio","solve a mathematical problem","optimize a decision","forecast values","detect anomalies"]
            intent = capability == "classify_intent"
            if intent:
                template = "O pedido é para {}." if language == "pt" else "The user wants to {}."
            for label in labels:
                scores = self.nli(data["text"], template.format(label))
                if intent:
                    items.append({"label": label, "score": scores["entailment"], "neutral": scores["neutral"]})
                    continue
                denom = scores["entailment"] + scores["contradiction"]
                items.append({"label": label, "score": scores["entailment"] / denom if denom else 0.0})
            if intent:
                return intent_decision(items)
            return {"labels": sorted(items, key=lambda x: -x["score"]),
                    "limitations": ["Independent zero-shot scores; not calibrated or mutually exclusive."]}
        if capability == "rerank":
            items = []
            for i, passage in enumerate(data["passages"]):
                result, _ = self.infer(data["query"], passage)
                if result.size != 1:
                    raise PoolError("incompatible_model", "Reranker requires a single logit")
                items.append({"index": i, "score": float(result.item())})
            return {"ranking": sorted(items, key=lambda x: -x["score"]),
                    "limitations": ["Raw relevance logits, not probability or factual correctness."]}
        if capability in ("embed", "embed_code"):
            vectors = []
            for item in data["texts"]:
                expected_dim = 384 if capability == "embed" else 768
                text = data["embedding_role"] + ": " + item if capability == "embed" else item
                hidden, mask = self.infer(text, output="last_hidden_state")
                vectors.append(self._embedding_vector(hidden, mask, expected_dim))
                if token_counts is not None:
                    token_counts.append(len(mask))
            return {"vectors": vectors, "dimension": expected_dim, "role": data["embedding_role"],
                    "pooling": "masked_mean_l2", "limitations": ["Use same representation ID for all indexed vectors."]}
        raise PoolError("unsupported_capability", capability)


def intent_decision(items):
    ranked = sorted(items, key=lambda x: -x["score"])
    top = ranked[0]
    margin = top["score"] - ranked[1]["score"] if len(ranked) > 1 else None
    abstain = margin is None or margin < 0.2 or top["score"] < 0.8
    return {"labels": ranked, "abstained": abstain, "margin": margin,
            "selection": None if abstain else top["label"],
            "limitations": ["Uncalibrated three-way NLI entailment. Requires two alternatives, score >=0.8 and margin >=0.2."]}
