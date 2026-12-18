from typing import Any
from mcp.server.fastmcp import FastMCP
from .contracts import Inputs, Request
from .service import discover, execute

mcp = FastMCP("Model Pool MCP")

@mcp.tool()
def capabilities() -> dict[str, Any]:
    """Discover available capabilities, experimental providers and installation status."""
    return discover()

@mcp.tool()
def analyze(request: Request) -> dict[str, Any]:
    """Analyze a structured request; infer supported intents from prompt or specify capabilities. No model selection."""
    return execute(request)

@mcp.tool()
def verify_claim(claim: str, evidence: str, language: str = "multilingual") -> dict[str, Any]:
    """Determine semantic entailment, neutrality or contradiction relative to supplied evidence."""
    return execute(Request(capabilities=["verify_claim"], language=language, inputs=Inputs(claim=claim, evidence=evidence)))

@mcp.tool()
def classify(text: str, labels: list[str], language: str = "multilingual") -> dict[str, Any]:
    """Classify text against supplied candidate labels."""
    return execute(Request(capabilities=["classify"], language=language, inputs=Inputs(text=text, labels=labels)))

@mcp.tool()
def embed(texts: list[str], role: str, language: str = "multilingual") -> dict[str, Any]:
    """Embed text in a versioned representation; role must be query or passage."""
    return execute(Request(capabilities=["embed"], language=language, inputs=Inputs(texts=texts, embedding_role=role)))

@mcp.tool()
def rerank(query: str, passages: list[str], language: str = "multilingual") -> dict[str, Any]:
    """Rank supplied passages for relevance to a query."""
    return execute(Request(capabilities=["rerank"], language=language, inputs=Inputs(query=query, passages=passages)))

@mcp.tool()
def inspect_python(code: str) -> dict[str, Any]:
    """Inspect Python syntax and symbols without executing code."""
    return execute(Request(capabilities=["inspect_python"], inputs=Inputs(code=code)))

@mcp.tool()
def specialized(request: Request) -> dict[str, Any]:
    """Run any supported typed capability, including document, code, math, ML, optimization and audio. Supply bounded base64 files, not paths."""
    return execute(request)

def main():
    mcp.run(transport="stdio")

if __name__ == "__main__":
    main()
