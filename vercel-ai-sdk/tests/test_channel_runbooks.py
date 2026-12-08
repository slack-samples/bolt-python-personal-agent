from unittest.mock import Mock

import pytest
from slack_sdk.web.async_client import AsyncWebClient

from agent.deps import AgentDeps
from agent.tools.channel_runbooks import channel_runbooks

pytestmark = pytest.mark.asyncio


def make_deps(files, channel_id="C123"):
    client = Mock(AsyncWebClient)
    client.files_list.return_value = {"files": files}
    return AgentDeps(
        client=client,
        user_id="U123",
        channel_id=channel_id,
        thread_ts="1234.56",
        message_ts="1234.56",
    )


async def test_channel_runbooks_calls_files_list_with_channel():
    deps = make_deps([])
    await channel_runbooks(deps)
    deps.client.files_list.assert_awaited_once_with(types="canvas", channel="C123")


async def test_channel_runbooks_filters_by_title_and_channel():
    deps = make_deps(
        [
            {"title": "Runbook: Deploy", "channels": ["C123"], "groups": []},
            {"title": "Not a runbook", "channels": ["C123"], "groups": []},
            {"title": "Runbook: Other", "channels": ["C456"], "groups": []},
            {"title": "Runbook: Shared", "channels": [], "groups": ["C123"]},
        ]
    )
    runbooks = await channel_runbooks(deps)
    assert [runbook["title"] for runbook in runbooks] == [
        "Runbook: Deploy",
        "Runbook: Shared",
    ]


async def test_channel_runbooks_includes_runbooks_shared_in_the_current_dm():
    deps = make_deps(
        [
            {"title": "Runbook: Mine", "channels": [], "groups": [], "ims": ["D123"]},
            {"title": "Runbook: Theirs", "channels": [], "ims": ["D456"]},
        ],
        channel_id="D123",
    )
    runbooks = await channel_runbooks(deps)
    assert [runbook["title"] for runbook in runbooks] == ["Runbook: Mine"]
