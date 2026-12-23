"""Local CLIP retrieval and COCO detection. Never executes publisher code."""

import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .errors import PoolError


def unit(vector):
    norm = np.linalg.norm(vector)
    if vector.shape != (512,) or not np.isfinite(norm) or norm == 0:
        raise PoolError("invalid_output", "Invalid CLIP embedding")
    return vector / norm


class Vision:
    def __init__(self, directory, threads, task, query=None):
        import onnxruntime as rt

        folder = Path(directory)
        self.config = json.loads((folder / "preprocessor_config.json").read_text())
        self.clip = task in ("embed_image", "embed_visual_query")
        opts = rt.SessionOptions()
        opts.intra_op_num_threads = threads
        opts.inter_op_num_threads = 1

        def session(prefix):
            return rt.InferenceSession(
                str(folder / "onnx" / (prefix + "model_quantized.onnx")),
                sess_options=opts,
                providers=["CPUExecutionProvider"],
            )

        self.query = None
        if self.clip and query:
            from tokenizers import Tokenizer

            tok = Tokenizer.from_file(str(folder / "tokenizer.json"))
            tok.no_truncation()
            tok.no_padding()
            ids = tok.encode(query).ids
            if len(ids) > 77:
                raise PoolError("token_limit", "CLIP query exceeds 77 tokens")
            self.query = unit(
                session("text_").run(["text_embeds"], {"input_ids": np.array([ids], dtype=np.int64)})[0][0]
            )
        if not self.clip:
            self.labels = json.loads((folder / "config.json").read_text())["id2label"]
        if task != "embed_visual_query":
            self.model = session("vision_" if self.clip else "")

    def __call__(self, image):
        c = self.config
        w, h = image.size
        scale = min(c["size"]["shortest_edge"] / min(w, h), c["size"].get("longest_edge", 4096) / max(w, h))
        image = image.convert("RGB")
        if self.clip:
            image = ImageOps.fit(image, (224, 224), method=Image.Resampling.BICUBIC)
        else:
            image = image.resize(
                (max(16, int(w * scale) // 16 * 16), max(16, int(h * scale) // 16 * 16)),
                Image.Resampling.BILINEAR,
            )
        pixels = (np.asarray(image, dtype=np.float32) * c["rescale_factor"] - c["image_mean"]) / c[
            "image_std"
        ]
        feed = {"pixel_values": pixels.transpose(2, 0, 1)[None].astype(np.float32)}
        if self.clip:
            vector = unit(self.model.run(["image_embeds"], feed)[0][0])
            return {
                "vector": vector.tolist(),
                "dimension": len(vector),
                "similarity": float(vector @ self.query) if self.query is not None else None,
                "limitations": ["Center crop, cosine similarity, English queries recommended."],
            }
        logits, boxes = self.model.run(["logits", "pred_boxes"], feed)
        if (
            logits.shape != (1, 100, 92)
            or boxes.shape != (1, 100, 4)
            or not np.isfinite(logits).all()
            or not np.isfinite(boxes).all()
        ):
            raise PoolError("invalid_output", "Invalid detector output")
        exp = np.exp(logits[0] - logits[0].max(axis=1, keepdims=True))
        probabilities = exp / exp.sum(axis=1, keepdims=True)
        detections = []
        for row, box in zip(probabilities, boxes[0]):
            index = int(row.argmax())
            if index != 91 and row[index] >= 0.5:
                detections.append(
                    {"label": self.labels[str(index)], "score": float(row[index]), "cxcywh": box.tolist()}
                )
        return {
            "objects": detections,
            "limitations": ["COCO classes only, normalized center boxes. Uncalibrated scores."],
        }
