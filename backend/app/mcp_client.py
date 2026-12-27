import os, sys, asyncio
from contextlib import AsyncExitStack
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT=Path(__file__).resolve().parents[1]
def params(server):
    scripts={"github":"github_server.py","weather":"weather_server.py","jsonplaceholder":"jsonplaceholder_server.py"}
    if server not in scripts: raise ValueError("Unknown MCP server")
    env=os.environ.copy()
    return StdioServerParameters(command=sys.executable,args=[str(ROOT/"mcp_servers"/scripts[server])],env=env)
async def call_mcp(server,name,args):
    async with AsyncExitStack() as stack:
        read,write=await stack.enter_async_context(stdio_client(params(server)))
        session=await stack.enter_async_context(ClientSession(read,write))
        await session.initialize()
        result=await asyncio.wait_for(session.call_tool(name,args),timeout=25)
        if getattr(result,"isError",False):raise RuntimeError("MCP tool error")
        return "\n".join(x.text for x in result.content if hasattr(x,"text"))[:20000]
