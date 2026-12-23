import os
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class Protocol(unittest.IsolatedAsyncioTestCase):
    async def test_stdio_handshake_and_call(self):
        with tempfile.TemporaryDirectory() as home:
            env = {
                k: v
                for k, v in os.environ.items()
                if not k.startswith(
                    ("MODEL_POOL_TEST_", "MODEL_POOL_EVAL_", "MODEL_POOL_PG_")
                )
            }
            config = StdioServerParameters(
                command=sys.executable,
                args=["-m", "model_pool_mcp.server"],
                env={**env, "MODEL_POOL_HOME": home},
            )
            async with (
                stdio_client(config) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                tools = await session.list_tools()
                names = {tool.name for tool in tools.tools}
                discovery = await session.call_tool("capabilities", {})
                self.assertFalse(discovery.isError, discovery)
                knowledge = discovery.structuredContent["knowledge"]
                self.assertEqual(knowledge["schema_version"], 1)
                self.assertEqual(knowledge["qualification"], "experimental")
                self.assertIn("ask_sources_v1", knowledge["tools"])
                self.assertLessEqual(set(knowledge["tools"]), names)
                self.assertIn("csv", knowledge["source_questions"]["formats"])
                self.assertEqual(knowledge["source_questions"]["limits"]["sources"], 4)
                self.assertTrue(
                    {
                        "capabilities",
                        "preview",
                        "ask",
                        "analyze",
                        "verify_claim",
                        "classify",
                        "embed",
                        "rerank",
                        "inspect_python",
                    }
                    <= names
                )
                response = await session.call_tool(
                    "inspect_python", {"code": "def hello():\n    pass"}
                )
                self.assertFalse(response.isError, response)
                self.assertEqual(response.structuredContent["status"], "ok")
                self.assertEqual(
                    response.structuredContent["operations"][0]["result"]["symbols"][0][
                        "name"
                    ],
                    "hello",
                )
                request = {
                    "capabilities": ["stats", "capacity_plan"],
                    "inputs": {"values": [1, 2, 3, 4, 5], "capacity": 6},
                }
                planned = await session.call_tool("preview", {"request": request})
                self.assertFalse(planned.isError, planned)
                self.assertEqual(planned.structuredContent["execution"]["steps"], [])
                response = await session.call_tool("analyze", {"request": request})
                self.assertFalse(response.isError, response)
                self.assertEqual(
                    response.structuredContent["execution"]["steps"],
                    ["stats", "forecast", "capacity_plan"],
                )

                chunks = await session.call_tool(
                    "chunk_v1",
                    {
                        "request": {
                            "segments": [
                                {"id": "notice", "text": "The pool opens at eight."}
                            ]
                        }
                    },
                )
                self.assertFalse(chunks.isError, chunks)
                candidate = chunks.structuredContent["chunks"][0]
                knowledge = await session.call_tool(
                    "knowledge_v1",
                    {
                        "request": {
                            "query": "When does the pool open?",
                            "rankings": [
                                {
                                    "id": "caller",
                                    "channel": "provided",
                                    "hits": [{"candidate": candidate}],
                                }
                            ],
                        }
                    },
                )
                self.assertFalse(knowledge.isError, knowledge)
                self.assertEqual(
                    knowledge.structuredContent["hits"][0]["candidate"], candidate
                )
