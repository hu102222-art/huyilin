"""Run independently: python test_mcp_stdio.py"""
import asyncio
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def run():
    params = StdioServerParameters(command=sys.executable, args=[
        str(Path(__file__).with_name("mcp_server.py"))])
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            r = await session.list_tools()
            assert {t.name for t in r.tools} == {"radar_status", "zotero_status", "airway_paper_candidates"}
            status = await session.call_tool("radar_status", {})
            assert not status.isError and status.structuredContent.get("ok")
            zotero = await session.call_tool("zotero_status", {})
            assert not zotero.isError and "ok" in zotero.structuredContent
            print("MCP initialization, tool discovery, status calls: OK")

if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(run(), 18))
