"""MCP: connect to Exa's hosted MCP server (web search).

The Researcher agent gets this server in its mcp_servers list; the SDK then shows
Exa's tools to the agent like any other tool. If there is no key or no internet,
research is skipped and the rest of the app still works.
"""
from agents.mcp import MCPServerStreamableHttp, create_static_tool_filter
from config import EXA_API_KEY

EXA_URL = "https://mcp.exa.ai/mcp?exaApiKey={key}"
ALLOWED_TOOLS = ["web_search_exa"]      # MCP tool guardrail: the agent may only search

async def connect_exa(stack, ctx):
    """Open the connection inside `stack` (closed automatically after the scan)."""
    if not EXA_API_KEY:
        ctx.trace.append("Exa: no EXA_API_KEY in .env, web research skipped")
        return None
    try:
        server = MCPServerStreamableHttp(
            name="exa",
            params={"url": EXA_URL.format(key=EXA_API_KEY), "timeout": 30},
            tool_filter=create_static_tool_filter(allowed_tool_names=ALLOWED_TOOLS),
            cache_tools_list=True,
        )
        await stack.enter_async_context(server)
        ctx.trace.append("Exa MCP connected")
        return server
    except Exception as e:
        ctx.trace.append(f"Exa MCP not available ({e}); research skipped")
        return None
