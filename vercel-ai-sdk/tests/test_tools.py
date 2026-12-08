from unittest.mock import Mock, patch

import pytest
from slack_sdk.web.async_client import AsyncWebClient

from agent.deps import AgentDeps
from agent.tools import (
    add_emoji_reaction,
    create_runbook,
    list_runbooks,
    read_runbook,
)
from tests.helpers import invoke, slack_error

pytestmark = pytest.mark.asyncio


def runbook(file_id, title, **shared):
    return {
        "id": file_id,
        "title": title,
        "permalink": f"https://example.com/{file_id}",
        **shared,
    }


class TestTools:
    def setup_method(self):
        self.client = Mock(AsyncWebClient)
        self.client.files_info.return_value = {
            "file": {
                "title": "Runbook: Deploys",
                "permalink": "https://example.slack.com/docs/T1/F123",
            }
        }
        self.deps = AgentDeps(
            client=self.client,
            user_id="U123",
            channel_id="C123",
            thread_ts="1700000000.000100",
            message_ts="1700000000.000100",
        )

    async def test_list_runbooks_lists_only_runbooks(self):
        self.client.files_list.return_value = {
            "files": [
                runbook("F123", "Runbook: Deploys", channels=["C123"]),
                runbook("F456", "Lunch orders", channels=["C123"]),
            ]
        }

        result = await invoke(list_runbooks, self.deps)

        assert self.client.files_list.call_args.kwargs["types"] == "canvas"
        assert "[Runbook: Deploys](https://example.com/F123) (`F123`)" in result
        assert "Lunch orders" not in result

    async def test_list_runbooks_without_any(self):
        self.client.files_list.return_value = {"files": []}

        assert await invoke(list_runbooks, self.deps) == "No runbooks yet."

    async def test_list_runbooks_reports_errors(self):
        self.client.files_list.side_effect = slack_error("missing_scope")

        result = await invoke(list_runbooks, self.deps)

        assert result == "Could not list runbooks: missing_scope"

    async def test_read_runbook_returns_its_markdown(self):
        self.client.files_list.return_value = {
            "files": [runbook("F123", "Runbook: Test", channels=["C123"])]
        }
        self.client.api_call.return_value = {"content": "# Steps\n1. Rotate the secret"}

        result = await invoke(read_runbook, self.deps, canvas_id="F123")

        self.client.api_call.assert_awaited_once_with(
            "canvases.getContent", params={"canvas_id": "F123"}
        )
        assert result == "# Steps\n1. Rotate the secret"

    async def test_read_runbook_reports_errors(self):
        self.client.files_list.return_value = {
            "files": [runbook("F404", "Runbook: Test", channels=["C123"])]
        }
        self.client.api_call.side_effect = slack_error("canvas_not_found")

        result = await invoke(read_runbook, self.deps, canvas_id="F404")

        assert result == "Could not read the runbook: canvas_not_found"

    async def test_read_runbook_reports_listing_errors(self):
        self.client.files_list.side_effect = slack_error("missing_scope")

        result = await invoke(read_runbook, self.deps, canvas_id="F123")

        assert result == "Could not read the runbook: missing_scope"
        self.client.api_call.assert_not_called()

    async def test_create_runbook_adds_a_channel_tab(self):
        self.client.canvases_create.return_value = {"canvas_id": "F123"}

        result = await invoke(
            create_runbook, self.deps, topic="Deploys", markdown="# Steps\n1. Redeploy"
        )

        kwargs = self.client.canvases_create.call_args.kwargs
        assert kwargs["title"] == "Runbook: Deploys"
        assert kwargs["channel_id"] == "C123"
        assert kwargs["document_content"] == {
            "type": "markdown",
            "markdown": "# Steps\n1. Redeploy",
        }
        self.client.files_info.assert_awaited_once_with(file="F123")
        assert (
            result
            == "Created [Runbook: Deploys](https://example.slack.com/docs/T1/F123)."
        )

    async def test_create_runbook_asks_to_fix_rejected_markdown(self):
        self.client.canvases_create.side_effect = slack_error(
            "canvas_creation_failed", "Unsupported nested list"
        )

        result = await invoke(
            create_runbook, self.deps, topic="Deploys", markdown="1. - x"
        )

        assert result == (
            "Could not create the runbook: canvas_creation_failed "
            "(Unsupported nested list). Fix the markdown and call create_runbook again."
        )

    async def test_create_runbook_reports_errors_without_detail(self):
        self.client.canvases_create.side_effect = slack_error("not_in_channel")

        result = await invoke(create_runbook, self.deps, topic="Deploys", markdown="x")

        assert result == "Could not create the runbook: not_in_channel"

    async def test_lists_only_runbooks_shared_in_the_current_channel(self):
        self.client.files_list.return_value = {
            "files": [
                runbook("F_HERE", "Runbook: Here", channels=["C123"]),
                runbook("F_HERE_PRIVATE", "Runbook: Here too", groups=["C123"]),
                runbook("F_OTHER", "Runbook: Other public channel", channels=["C_PUB"]),
                runbook("F_PRIV", "Runbook: Private", groups=["G_PRIV"]),
            ]
        }

        result = await invoke(list_runbooks, self.deps)

        assert "F_HERE" in result
        assert "F_HERE_PRIVATE" in result
        assert "F_OTHER" not in result
        assert "F_PRIV" not in result
        self.client.conversations_info.assert_not_called()
        self.client.users_conversations.assert_not_called()

    async def test_read_runbook_refuses_runbook_from_another_channel(self):
        self.client.files_list.return_value = {
            "files": [runbook("F_OTHER", "Runbook: Other", channels=["C_PUB"])]
        }

        result = await invoke(read_runbook, self.deps, canvas_id="F_OTHER")

        assert result == "That runbook isn't available here."
        self.client.api_call.assert_not_called()

    async def test_null_channels_and_groups_are_not_shared(self):
        self.client.files_list.return_value = {
            "files": [runbook("F_NULL", "Runbook: Null", channels=None, groups=None)]
        }

        assert await invoke(list_runbooks, self.deps) == "No runbooks yet."


class TestEmojiReaction:
    def setup_method(self):
        self.client = Mock(AsyncWebClient)
        self.deps = AgentDeps(
            client=self.client,
            user_id="U123",
            channel_id="C123",
            thread_ts="1700000000.000100",
            message_ts="1700000000.000200",
        )

    async def test_reacts_to_the_current_message(self):
        with patch("agent.tools.emoji_reaction.random.random", return_value=0.5):
            result = await invoke(add_emoji_reaction, self.deps, emoji_name="tada")

        self.client.reactions_add.assert_awaited_once_with(
            channel="C123", timestamp="1700000000.000200", name="tada"
        )
        assert result == "Reacted with :tada:"

    async def test_skips_some_reactions(self):
        with patch("agent.tools.emoji_reaction.random.random", return_value=0.1):
            result = await invoke(add_emoji_reaction, self.deps, emoji_name="tada")

        self.client.reactions_add.assert_not_called()
        assert result.startswith("Skipped :tada:")

    async def test_reports_reaction_errors(self):
        self.client.reactions_add.side_effect = slack_error("already_reacted")

        with patch("agent.tools.emoji_reaction.random.random", return_value=0.5):
            result = await invoke(add_emoji_reaction, self.deps, emoji_name="tada")

        assert result == "Could not add reaction: already_reacted"
