from unittest.mock import Mock

from slack_sdk.errors import SlackApiError
from slack_sdk.web.async_client import AsyncWebClient

from agent.context import agent_deps_var
from agent.deps import AgentDeps


def slack_error(error: str, detail: str | None = None) -> SlackApiError:
    response = {"ok": False, "error": error}
    if detail:
        response["detail"] = detail
    return SlackApiError(message=error, response=response)


async def invoke(tool, deps: AgentDeps, **args) -> str:
    agent_deps_var.set(deps)
    return await tool.fn(**args)


def make_deps(**overrides) -> AgentDeps:
    values = {
        "client": Mock(AsyncWebClient),
        "user_id": "U0WNER",
        "channel_id": "D123",
        "thread_ts": "1700000000.000100",
        "message_ts": "1700000000.000100",
    }
    values.update(overrides)
    return AgentDeps(**values)
