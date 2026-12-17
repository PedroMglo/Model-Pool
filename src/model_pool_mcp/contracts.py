from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

Capability = Literal["verify_claim", "classify", "embed", "rerank", "inspect_python", "extract_entities"]

class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str | None = Field(default=None, max_length=12000)
    claim: str | None = Field(default=None, max_length=12000)
    evidence: str | None = Field(default=None, max_length=12000)
    query: str | None = Field(default=None, max_length=12000)
    passages: list[str] = Field(default_factory=list, max_length=16)
    labels: list[str] = Field(default_factory=list, max_length=16)
    texts: list[str] = Field(default_factory=list, max_length=16)
    embedding_role: Literal["query", "passage"] | None = None
    code: str | None = Field(default=None, max_length=100000)

    @model_validator(mode="after")
    def bound_items(self):
        for name in ("passages", "labels", "texts"):
            limit = 160 if name == "labels" else 12000
            if any(not item.strip() or len(item) > limit for item in getattr(self, name)):
                raise ValueError(f"{name}: empty or oversized item")
        return self

class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(default="", max_length=4000)
    capabilities: list[Capability] = Field(default_factory=list, max_length=4)
    language: Literal["pt", "en", "multilingual"] = "multilingual"
    inputs: Inputs
    @model_validator(mode="after")
    def unique(self):
        if len(set(self.capabilities)) != len(self.capabilities):
            raise ValueError("Duplicate capabilities")
        return self

class PoolError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
