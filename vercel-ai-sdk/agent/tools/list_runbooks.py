import ai
from slack_sdk.errors import SlackApiError

from agent.context import agent_deps_var
from agent.tools.channel_runbooks import channel_runbooks


@ai.tool
async def list_runbooks() -> str:
    """List the runbooks in this channel: canvases titled `Runbook: <topic>`.

    Call this before answering a request or writing a runbook, then read the
    one that covers the topic with `read_runbook`.
    """
    deps = agent_deps_var.get()
    try:
        runbooks = await channel_runbooks(deps)
    except SlackApiError as e:
        return f"Could not list runbooks: {e.response['error']}"

    result = [
        f"- [{file['title']}]({file['permalink']}) (`{file['id']}`)"
        for file in runbooks
    ]
    if not result:
        return "No runbooks yet."
    return "\n".join(result)
