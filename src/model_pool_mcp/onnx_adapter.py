"""CPU ONNX adapter; no PyTorch, no remote model code."""
import json
from pathlib import Path

from .errors import ClaimTokenLimit, PoolError

PAIR_LIMIT = 512

DEFAULT_INTENTS = (
    "verify evidence",
    "classify text",
    "embed text",
    "rank passages",
    "extract entities",
    "inspect code",
    "analyze a document",
    "recognize text in an image",
    "transcribe audio",
    "solve a mathematical problem",
    "optimize a decision",
    "forecast values",
    "detect anomalies",
)


class Engine:
    symmetric = False
    require_fp32 = False

    def __init__(self, directory: Path, threads: int, artifacts: dict[str, str], *, claim_pairs=None, external_embedding=False):
        from tokenizers import Tokenizer
        self.require_fp32 = external_embedding
        self.tokenizer = Tokenizer.from_file(str(directory / artifacts["tokenizer.json"]))
        self.tokenizer.no_truncation()
        self.tokenizer.no_padding()
        if claim_pairs:
            # One request per worker. Reuse exactly the encodings that passed
            # inspection, including special tokens and the premise-first order.
            self._pairs = {}
            invalid = []
            for index, pair in enumerate(claim_pairs):
                key = (pair["evidence"], pair["claim"])
                encoded = self.tokenizer.encode(*key)
                if len(encoded.ids) > PAIR_LIMIT:
                    invalid.append(index)
                else:
                    self._pairs[key] = encoded
            if invalid:
                raise ClaimTokenLimit(invalid)
        import numpy as np
        import onnxruntime as ort
        self.np = np
        self.config = json.loads((directory / artifacts["config.json"]).read_text())
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1
        model = directory / artifacts["model.onnx"]
        # A registry model must be self-contained. No model filesystem path
        # is passed to the runtime to resolve ONNX external tensors.
        source = model.read_bytes() if external_embedding else str(model)
        self.session = ort.InferenceSession(source,
                                            sess_options=opts, providers=["CPUExecutionProvider"])

    def infer(self, first: str, second: str | None = None, output: str = "logits"):
        enc = getattr(self, "_pairs", {}).get((first, second))
        if enc is None:
            enc = self.tokenizer.encode(first, second)
        limit = 128 if self.symmetric else PAIR_LIMIT
        if len(enc.ids) > limit:
            raise PoolError("token_limit", f"Input exceeds {limit} tokens; split explicitly")
        np = self.np
        data = {"input_ids": enc.ids, "attention_mask": enc.attention_mask,
                "token_type_ids": enc.type_ids}
        inputs = {}
        for spec in self.session.get_inputs():
            if spec.name not in data or spec.type not in ("tensor(int64)", "tensor(int32)"):
                raise PoolError("incompatible_model", f"Unsupported ONNX input: {spec.name}")
            inputs[spec.name] = np.asarray([data[spec.name]], dtype=np.int64 if spec.type.endswith("64)") else np.int32)
        if output not in [x.name for x in self.session.get_outputs()]:
            raise PoolError("incompatible_model", f"Missing ONNX output {output}")
        result = self.session.run([output], inputs)[0]
        if self.require_fp32 and result.dtype != np.float32:
            raise PoolError("incompatible_model", "External embedding output must be float32")
        if not np.isfinite(result).all():
            raise PoolError("invalid_output", "Non-finite ONNX output")
        return result, np.asarray(enc.attention_mask)

    def nli(self, premise: str, hypothesis: str) -> dict:
        logits, _ = self.infer(premise, hypothesis)
        logits = logits.reshape(-1)
        labels = {int(i): str(label).lower() for i, label in self.config["id2label"].items()}
        if set(labels) != set(range(3)) or set(labels.values()) != {"entailment", "neutral", "contradiction"} or len(logits) != 3:
            raise PoolError("incompatible_model", "Unknown NLI label mapping")
        exp = self.np.exp(logits - logits.max())
        return {labels[i]: float(exp[i] / exp.sum()) for i in labels}

    def _passage(self, item, prefix, dimension, pool):
        pending = [item]
        count = tokens = 0
        total = None
        while pending:
            piece = pending.pop()
            try:
                hidden, mask = self.infer(prefix + piece, output="last_hidden_state")
            except PoolError as exc:
                if (
                    not pool or exc.code != "token_limit" or len(piece) < 2
                    or count + len(pending) + 2 > 16
                ):
                    raise
                middle = len(piece) // 2
                radius = len(piece) // 4
                cuts = (i for i in range(middle-radius, middle+radius+1)
                        if piece[i].isspace())
                cut = min(cuts, key=lambda i: abs(i-middle), default=middle)
                pending.extend([piece[cut:], piece[:cut]])
                continue
            if hidden.shape != (1, len(mask), dimension) or mask.sum() <= 0:
                raise PoolError("incompatible_model", "Unexpected embedding hidden shape")
            contribution = (hidden[0] * mask[:, None]).sum(axis=0)
            total = contribution if total is None else total + contribution
            tokens += int(mask.sum())
            count += 1
        return total / tokens, count

    def run(self, capability: str, data: dict, language: str) -> dict:
        np = self.np
        if capability == "verify_claim":
            scores = self.nli(data["evidence"], data["claim"])
            return {"relation": max(scores, key=scores.get), "scores": scores,
                    "limitations": ["Only relation to supplied evidence; no external fact verification. Scores are uncalibrated."]}
        if capability in ("classify", "classify_intent"):
            template = "Este texto é sobre {}." if language == "pt" else "This text is about {}."
            items = []
            labels = data["labels"]
            if capability == "classify_intent" and not labels:
                labels = DEFAULT_INTENTS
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
            counts = []
            pool = capability == "embed" and data.get("pool_fragments", False)
            for item in data["texts"]:
                expected_dim = 384 if capability == "embed" else 768
                prefix = capability == "embed" and not self.symmetric
                role = data["embedding_role"] + ": " if prefix else ""
                vec, count = self._passage(item, role, expected_dim, pool)
                counts.append(count)
                norm = np.linalg.norm(vec)
                if not np.isfinite(norm) or norm == 0:
                    raise PoolError("invalid_output", "Invalid embedding norm")
                vectors.append((vec / norm).tolist())
            return {"vectors": vectors, "dimension": expected_dim, "role": data["embedding_role"],
                    **({"fragment_counts": counts} if pool else {}),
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
