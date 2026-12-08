import ai
from slack_sdk.errors import SlackApiError

from agent.context import agent_deps_var
from agent.tools.channel_runbooks import channel_runbooks


@ai.tool
async def read_runbook(canvas_id: str) -> str:
    """Read a runbook's content as markdown.

    Read a runbook before you answer from it.

    Args:
        canvas_id: The runbook's canvas ID from `list_runbooks`, such as `F0123ABCD`.
    """
    deps = agent_deps_var.get()
    try:
        runbooks = await channel_runbooks(deps)
    except SlackApiError as e:
        return f"Could not read the runbook: {e.response['error']}"

    if canvas_id not in {f["id"] for f in runbooks}:
        return "That runbook isn't available here."

    try:
        response = await deps.client.api_call(
            "canvases.getContent", params={"canvas_id": canvas_id}
        )
    except SlackApiError as e:
        return f"Could not read the runbook: {e.response['error']}"
    return response.get("content", "")
