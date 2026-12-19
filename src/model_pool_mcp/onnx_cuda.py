"""The qualified padded E5 CUDA implementation used by the worker and study."""

import json
from pathlib import Path

from .contracts import PoolError
from .onnx_adapter import Engine

CUDA = "CUDAExecutionProvider"
CPU = "CPUExecutionProvider"


def encode_passages(tokenizer, texts, role):
    encoded = tokenizer.encode_batch([f"{role}: {text}" for text in texts])
    if not encoded or max(len(row.ids) for row in encoded) > 512:
        raise PoolError("token_limit", "Input exceeds 512 tokens; split explicitly")
    return {
        "input_ids": [row.ids for row in encoded],
        "attention_mask": [row.attention_mask for row in encoded],
        "token_type_ids": [row.type_ids for row in encoded],
    }


class CudaEngine(Engine):
    def __init__(
        self, directory, threads, artifacts, *, profile_prefix=None, tokenize=True
    ):
        self.profile_prefix = profile_prefix
        super().__init__(directory, threads, artifacts, tokenize=tokenize)

    def _open_session(self, ort, model_path, options):
        if CUDA not in ort.get_available_providers():
            raise PoolError(
                "cuda_unavailable", "CUDA execution provider is unavailable"
            )
        if self.profile_prefix:
            options.enable_profiling = True
            options.profile_file_prefix = str(self.profile_prefix)
        session = ort.InferenceSession(
            str(model_path),
            sess_options=options,
            providers=[
                (CUDA, {"use_tf32": "0", "gpu_mem_limit": str(2 * 1024**3)}),
                CPU,
            ],
        )
        if session.get_providers()[0] != CUDA:
            raise PoolError("cuda_unavailable", "ONNX Runtime did not initialize CUDA")
        session.disable_fallback()
        return session


def padded_embeddings(engine, tokens, role):
    counts = [len(row) for row in tokens["input_ids"]]
    width = max(counts)
    if any(
        [len(row) for row in tokens[key]] != counts
        for key in ("attention_mask", "token_type_ids")
    ):
        raise PoolError(
            "cuda_shape_mismatch", "CUDA token arrays have inconsistent shapes"
        )
    pad = {
        "input_ids": engine.config["pad_token_id"],
        "attention_mask": 0,
        "token_type_ids": 0,
    }
    data = {
        key: [row + [fill] * (width - len(row)) for row in tokens[key]]
        for key, fill in pad.items()
    }
    hidden = engine._run_tokens(data, "last_hidden_state")
    if hidden.shape != (len(counts), width, 384):
        raise PoolError("incompatible_model", "Unexpected batched E5 output shape")
    vectors = [
        engine._embedding_vector(
            hidden[index : index + 1], engine.np.asarray(mask), 384
        )
        for index, mask in enumerate(data["attention_mask"])
    ]
    return {
        "vectors": vectors,
        "dimension": 384,
        "role": role,
        "pooling": "masked_mean_l2",
        "limitations": ["Use same representation ID for all indexed vectors."],
    }


def profiled_cuda_operations(session):
    trace = json.loads(Path(session.end_profiling()).read_text())
    operations = {}
    for event in trace:
        args = event.get("args", {})
        provider, operation = args.get("provider"), args.get("op_name")
        if event.get("cat") == "Node" and provider and operation:
            operations.setdefault(provider, set()).add(operation)
    if not any(
        term in name.lower()
        for name in operations.get(CUDA, ())
        for term in ("matmul", "gemm", "attention")
    ):
        raise PoolError(
            "cuda_unverified", "No CUDA matrix or attention operator was observed"
        )
    return {provider: sorted(ops) for provider, ops in operations.items()}
