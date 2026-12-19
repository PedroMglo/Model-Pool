"""Compatibility entry point for the official Kaggle MCP catalogue check."""

from .provider_mcp import describe_tools as describe_tools, discover as discover, main

if __name__ == "__main__":
    raise SystemExit(main())
