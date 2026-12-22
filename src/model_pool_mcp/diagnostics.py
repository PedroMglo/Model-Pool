"""Non-invasive local dependency report; no model imports or input data."""
import sys
import shutil
from importlib.metadata import PackageNotFoundError, version
from . import __version__

PACKAGES = (
    "gliner", "transformers", "torch", "torchvision", "tokenizers", "sentencepiece",
    "huggingface-hub", "safetensors", "docling", "docling-core", "docling-ibm-models",
    "docling-parse", "pypdfium2", "faster-whisper", "av", "ctranslate2",
    "onnxruntime", "numpy", "scikit-learn", "sympy", "z3-solver", "ortools",
    "tree-sitter", "sqlglot", "ruff", "pillow","scipy","protobuf","psutil","mcp","pydantic"
)

def doctor():
    packages = {}
    for name in PACKAGES:
        try:
            packages[name] = version(name)
        except PackageNotFoundError:
            packages[name] = None
    return {"schema_version": 1, "status": "ok", "model_pool_version": __version__,
            "python": sys.version.split()[0], "packages": packages,
            "tesseract_available": bool(shutil.which("tesseract"))}
