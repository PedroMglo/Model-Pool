"""Evaluation-only extractive reader. It has no application or model-pool registration."""

import hashlib
import math
from pathlib import Path

REPO = "onnx-community/xlm-roberta-base-squad2-distilled-ONNX"
REVISION = "484112fae76dde6ad01b640192d559cbc2d488e1"
FILES = {
    "onnx/model_int8.onnx": "7e9eb6a4b524a076b137eb976d0457378216e195b218a4d63fd6f4f694bc26cc",
    "tokenizer.json": "3a56def25aa40facc030ea8b0b87f3688e4b3c39eb8b45d5702b3a1300fe2a20",
    "config.json": "2c2ee6cd0b05fbbfe23cc46aa7ceb994e8a3be5406d05578fd6223e7a3d07c34",
}
LIMIT = 30


def passage_span(text, offsets, sequence, starts, ends):
    """Max joint logit minus null in one passage. Only context offsets are eligible."""
    if (
        not text
        or not len(starts) == len(ends) == len(offsets) == len(sequence)
        or not sequence
        or sequence[0] is not None
        or not all(math.isfinite(x) for scores in (starts, ends) for x in scores)
    ):
        raise ValueError("Invalid span scores or offsets")
    best = None
    null = float(starts[0]) + float(ends[0])
    for i, (left, end) in enumerate(offsets):
        if sequence[i] != 1 or end <= left:
            continue
        if not 0 <= left < end <= len(text):
            raise ValueError("Invalid context offset")
        for j in range(i, min(i + LIMIT, len(starts))):
            if sequence[j] != 1:
                break
            right = offsets[j][1]
            score = float(starts[i]) + float(ends[j]) - null
            if (best and score <= best[0]) or right <= left or right > len(text):
                continue
            piece = text[left:right]
            if piece.strip():
                best = (
                    score,
                    left + len(piece) - len(piece.lstrip()),
                    left + len(piece.rstrip()),
                )
    if best is None:
        raise ValueError("No complete context token")
    return best


class QuoteReader:
    def __init__(self, path: Path):
        import numpy as np
        import onnxruntime as rt
        from tokenizers import Tokenizer

        for name, sha in FILES.items():
            with (path / name).open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != sha:
                    raise ValueError("Unknown reader artifact")
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        options = rt.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.np = np
        self.session = rt.InferenceSession(
            str(path / "onnx/model_int8.onnx"),
            sess_options=options,
            providers=["CPUExecutionProvider"],
        )
        self.names = {v.name for v in self.session.get_inputs()}
        if self.names != {"input_ids", "attention_mask"} or {
            v.name for v in self.session.get_outputs()
        } != {"start_logits", "end_logits"}:
            raise ValueError("Unknown extractive reader graph")

    def read(self, question, text):
        inputs = self.tokenizer.encode(question, text)
        if len(inputs.ids) > 512 or inputs.ids[0] != 0:
            raise ValueError("Unexpected reader context size or missing null token")
        data = {"input_ids": inputs.ids, "attention_mask": inputs.attention_mask}
        starts, ends = self.session.run(
            ["start_logits", "end_logits"],
            {k: self.np.asarray([data[k]], dtype=self.np.int64) for k in self.names},
        )
        if starts.shape != ends.shape or starts.shape != (1, len(inputs.ids)):
            raise ValueError("Unexpected extractive reader output")
        return passage_span(
            text, inputs.offsets, inputs.sequence_ids, starts[0], ends[0]
        )

    def select(self, question, hits):
        best = None
        for hit in hits:
            item = hit["candidate"]
            score, a, b = self.read(question, item["text"])
            if best is None or score > best[0]:
                best = score, item["start"] + a, item["start"] + b
        return best
