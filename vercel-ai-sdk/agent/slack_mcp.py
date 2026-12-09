import ai

SLACK_MCP_URL = "https://mcp.slack.com/mcp"


async def allowed_slack_mcp_tools_as_user(
    token: str, allowed_tool_names: list[str]
) -> list:
    allowed = frozenset(allowed_tool_names)
    tools = await ai.mcp.get_http_tools(
        SLACK_MCP_URL, headers={"Authorization": f"Bearer {token}"}
    )
    return [tool for tool in tools if tool.name in allowed]
