import ai

SLACK_MCP_URL = "https://mcp.slack.com/mcp"


async def slack_mcp_tools(token: str, allowed_tool_names: list[str]) -> list:
    """The Slack MCP Server's tools named in `allowed_tool_names`, as the user who owns `token`."""
    allowed = frozenset(allowed_tool_names)
    tools = await ai.mcp.get_http_tools(
        SLACK_MCP_URL, headers={"Authorization": f"Bearer {token}"}
    )
    return [tool for tool in tools if tool.name in allowed]
