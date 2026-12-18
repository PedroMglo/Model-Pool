from typing import Literal, Annotated
from pydantic import BaseModel, ConfigDict, Field, model_validator

Capability = Literal["verify_claim","classify","embed","rerank","inspect_python","extract_entities",
    "classify_intent","inspect_code","embed_code","analyze_document","ocr","transcribe",
    "solve_linear","check_constraints","optimize_selection","forecast","detect_anomalies"]
Number = Annotated[float, Field(allow_inf_nan=False, ge=-1e9, le=1e9)]
Row = Annotated[list[Number], Field(min_length=1,max_length=32)]
MAX_FILE_B64 = 4*((16*1024**2+2)//3)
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
    code_language: Literal["python","rust","sql","json","yaml"] | None = None
    sql_dialect: str | None = Field(default=None,max_length=40)
    file_b64: str | None = Field(default=None,max_length=MAX_FILE_B64)
    file_type: Literal["pdf","docx","xlsx","pptx","png","jpg","jpeg","tiff","wav","mp3","flac","m4a","ogg"] | None = None
    matrix: list[Row] = Field(default_factory=list,max_length=1024)
    values: list[Number] = Field(default_factory=list,max_length=1024)
    weights: list[Number] = Field(default_factory=list,max_length=100)
    capacity: Number | None = None
    horizon: int = Field(default=3,ge=1,le=30)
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
