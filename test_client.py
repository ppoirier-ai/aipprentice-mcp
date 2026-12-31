#!/usr/bin/env python3
"""Smoke test: start the MCP server over stdio and exercise every tool."""

import asyncio
import json
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = StdioServerParameters(command=sys.executable, args=["server.py"], cwd="/home/hermes/staging/aipprentice-mcp")


async def main() -> None:
    async with stdio_client(SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("tools:", [t.name for t in tools.tools])

            cases = [
                ("list_coverage", {}),
                ("search_corpus", {"query": "accounting", "country": "GB"}),
                ("recommend_stack", {"niche": "consulting", "country": "US", "stage": "1-to-10"}),
                ("recommend_stack", {"niche": "freelance-services", "country": "GB", "stage": "0-to-1", "prefer_free_or_self_host": True}),
                ("compare_tools", {"names": ["quickbooks-online", "Xero", "does-not-exist"]}),
                ("get_playbook", {"stage": "10-to-100"}),
                ("search_knowledge", {"query": "xero uk bookkeeper", "limit": 3}),
                ("get_page", {"slug": "best-crm-for-one-person-business"}),
            ]
            for name, args in cases:
                result = await session.call_tool(name, args)
                payload = result.structured_content or {
                    "text": "".join(getattr(c, "text", "") for c in result.content)
                }
                body = json.dumps(payload, indent=1)
                print(f"\n=== {name} {args}\n{body[:2600]}")


if __name__ == "__main__":
    asyncio.run(main())
