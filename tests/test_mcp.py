import os
import sys
import tempfile
import unittest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_handshake_and_call(self):
        with tempfile.TemporaryDirectory() as home:
            config = StdioServerParameters(command=sys.executable,
                args=["-m", "model_pool_mcp.server"], env={**os.environ, "MODEL_POOL_HOME": home})
            async with stdio_client(config) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    names = {tool.name for tool in tools.tools}
                    self.assertTrue({"capabilities", "analyze", "verify_claim", "classify", "embed", "rerank", "inspect_python"} <= names)
                    response = await session.call_tool("inspect_python", {"code": "def hello():\n    pass"})
                    self.assertFalse(response.isError, response)
                    self.assertEqual(response.structuredContent["status"], "ok")
                    self.assertEqual(response.structuredContent["operations"][0]["result"]["symbols"][0]["name"], "hello")
