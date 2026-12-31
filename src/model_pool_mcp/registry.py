"""Operator-owned manifest for the existing 384d ONNX embedding adapter."""

import hashlib
import json
import os
import stat
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, model_validator

from .contracts import PoolError

_LIMIT = 64 * 1024
_ARTIFACT_LAYOUTS = (
    {"onnx/model.onnx", "onnx/config.json", "onnx/tokenizer.json"},
    {"onnx/model.onnx", "config.json", "tokenizer.json"},
)
_MAX_ARTIFACT_BYTES = {
    "model.onnx": 512 * 2**20,
    "tokenizer.json": 32 * 2**20,
    "config.json": 1024**2,
}
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
_PINNED = ContextVar("specialist_registry", default=None)


class EmbeddingEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: Annotated[str, Field(pattern=r"^local-[a-z0-9][a-z0-9-]{0,40}$")]
    source: Annotated[
        str,
        Field(
            pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}/[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$"
        ),
    ]
    revision: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    license: Literal["MIT", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause"]
    adapter: Literal["onnx-cpu"]
    capability: Literal["embed"]
    representation: Literal["e5-mean-l2-v1", "paraphrase-mean-l2-128-v1"]
    languages: Annotated[
        tuple[Literal["pt", "en", "multilingual"], ...],
        Field(min_length=1, max_length=3),
    ]
    estimated_peak_mib: Annotated[StrictInt, Field(ge=256, le=65536)]
    artifacts: dict[str, tuple[Annotated[StrictInt, Field(gt=0)], Digest]]
    enabled: bool = Field(strict=True)

    @model_validator(mode="after")
    def validate_artifacts(self):
        if self.artifacts.keys() not in _ARTIFACT_LAYOUTS:
            raise ValueError("Unsupported embedding artifact layout")
        if any(
            size > _MAX_ARTIFACT_BYTES[name.rsplit("/", 1)[-1]]
            for name, (size, _) in self.artifacts.items()
        ):
            raise ValueError("Embedding artifact exceeds the adapter limit")
        if len(set(self.languages)) != len(self.languages):
            raise ValueError("Duplicate embedding language")
        return self

    def catalog_entry(self, selected):
        return {
            "id": self.id,
            "source": self.source,
            "engine": self.adapter,
            "capabilities": [self.capability],
            "languages": list(self.languages),
            "license": self.license,
            "files": sorted(self.artifacts),
            "pinned_revision": self.revision,
            "pinned_files": dict(self.artifacts),
            "estimated_peak_mib": self.estimated_peak_mib,
            "installable": self.enabled,
            "status": "experimental" if self.enabled else "disabled",
            "external_representation": self.representation,
            "artifact_fingerprint": hashlib.sha256(
                json.dumps(
                    self.artifacts, sort_keys=True, separators=(",", ":")
                ).encode()
            ).hexdigest(),
            "external_default": selected,
        }


class Registry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: Literal[1]
    models: Annotated[tuple[EmbeddingEntry, ...], Field(max_length=16)]
    default_embedding: str | None = None

    @model_validator(mode="after")
    def validate_default(self):
        by_id = {model.id: model for model in self.models}
        if len(by_id) != len(self.models):
            raise ValueError("Duplicate model ID")
        if self.default_embedding is not None and (
            self.default_embedding not in by_id
            or not by_id[self.default_embedding].enabled
        ):
            raise ValueError("Default must name an enabled external model")
        return self


@lru_cache(maxsize=2)
def _validate(raw):
    return Registry.model_validate_json(raw)


def _load():
    path = os.environ.get("MODEL_POOL_SPECIALIST_REGISTRY")
    if path is None:
        return Registry(schema_version=1, models=())
    try:
        if not os.path.isabs(path):
            raise ValueError("Expected an absolute operator path")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(path, flags), "rb") as source:
            info = os.fstat(source.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid not in (0, os.getuid())
                or info.st_mode & 0o077
            ):
                raise ValueError("Expected a private operator file")
            raw = source.read(_LIMIT + 1)
        if len(raw) > _LIMIT:
            raise ValueError("Manifest is too large")
        return _validate(raw)
    except (OSError, ValueError):
        raise PoolError(
            "invalid_config", "Invalid private specialist registry"
        ) from None


@contextmanager
def pin_registry():
    if _PINNED.get() is not None:
        yield
        return
    token = _PINNED.set(_load())
    try:
        yield
    finally:
        _PINNED.reset(token)


def external_entries():
    registry = _PINNED.get() or _load()
    return [
        model.catalog_entry(model.id == registry.default_embedding)
        for model in registry.models
    ]


def embedding_suffix(model):
    representation = model.get("external_representation")
    if representation:
        return f"onnx-fp32:{representation}:artifacts-{model['artifact_fingerprint']}"
    if model["id"] == "paraphrase-minilm":
        return "onnx-fp32:paraphrase-mean-l2-128-v1"
    return "onnx-fp32:e5-mean-l2-v1"


def embedding_representation(model, revision, *, pooled=False):
    source = model["source"]
    if model.get("external_representation"):
        # Bound the identity for storage-neutral Knowledge contracts. The
        # complete source is still present in provenance and the catalog.
        source = "external-" + hashlib.sha256(source.encode()).hexdigest()
    suffix = embedding_suffix(model)
    if pooled:
        suffix += ":bisect-masked-mean-v1"
    return f"{source}@{revision}:{suffix}"
