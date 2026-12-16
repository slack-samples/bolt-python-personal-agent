import logging
from unittest.mock import AsyncMock, Mock, patch

import pytest
from slack_bolt.context.async_context import AsyncBoltContext
from slack_sdk.web.async_client import AsyncWebClient

from agent.soul import load_template
from listeners.events.app_home_opened import handle_app_home_opened

test_logger = logging.getLogger(__name__)

pytestmark = pytest.mark.asyncio


class TestAppHomeOpened:
    def setup_method(self):
        self.fake_client = Mock(AsyncWebClient)
        self.fake_context = Mock(AsyncBoltContext)
        self.fake_context.user_id = "U123"
        self.fake_context.user_token = None

    async def open(self, tab="home"):
        await handle_app_home_opened(
            client=self.fake_client,
            event={"tab": tab, "channel": "D123"},
            context=self.fake_context,
            logger=test_logger,
        )

    def view_text(self):
        return str(self.fake_client.views_publish.call_args.kwargs["view"])

    def prompt_titles(self):
        kwargs = self.fake_client.assistant_threads_setSuggestedPrompts.call_args.kwargs
        return [prompt["title"] for prompt in kwargs["prompts"]]

    async def test_publishes_home_view_when_tab_is_home(self):
        await self.open()

        self.fake_client.views_publish.assert_awaited_once()
        kwargs = self.fake_client.views_publish.call_args.kwargs
        assert kwargs["user_id"] == "U123"
        assert kwargs["view"]["type"] == "home"
        self.fake_client.assistant_threads_setSuggestedPrompts.assert_not_called()

    async def test_sets_suggested_prompts_when_tab_is_messages(self):
        await self.open("messages")

        self.fake_client.assistant_threads_setSuggestedPrompts.assert_awaited_once()
        kwargs = self.fake_client.assistant_threads_setSuggestedPrompts.call_args.kwargs
        assert kwargs["channel_id"] == "D123"
        assert isinstance(kwargs["prompts"], list)
        self.fake_client.views_publish.assert_not_called()

    async def test_views_publish_exception(self, caplog):
        self.fake_client.views_publish.side_effect = Exception("test exception")

        await self.open()

        self.fake_client.views_publish.assert_awaited_once()
        assert "test exception" in caplog.text

    async def test_messages_tab_owner_prompts(self, monkeypatch):
        monkeypatch.setenv("OWNER_USER_ID", "U123")

        await self.open("messages")

        assert "Write a Runbook" in self.prompt_titles()
        assert "Update my soul" in self.prompt_titles()

    async def test_messages_tab_guest_prompts(self, monkeypatch):
        monkeypatch.setenv("OWNER_USER_ID", "UOWNER")
        self.fake_context.user_id = "UGUEST"

        await self.open("messages")

        assert "Ask what they're working on" in self.prompt_titles()
        assert "Update my soul" not in self.prompt_titles()

    async def test_home_shows_template_soul_status_for_owner(self, monkeypatch):
        monkeypatch.setenv("OWNER_USER_ID", "U123")

        with patch(
            "listeners.events.app_home_opened.load_soul",
            AsyncMock(return_value=load_template()),
        ):
            await self.open()

        assert "isn't set up" in self.view_text()
        assert "Run `/brief`" in self.view_text()

    async def test_home_shows_personalized_soul_status_for_owner(self, monkeypatch):
        monkeypatch.setenv("OWNER_USER_ID", "U123")

        with patch(
            "listeners.events.app_home_opened.load_soul",
            AsyncMock(return_value="# Soul\n## Goals\nShip it"),
        ):
            await self.open()

        assert "Your soul is set up" in self.view_text()

    async def test_home_reads_the_soul_store(self, monkeypatch, soul_path):
        monkeypatch.setenv("OWNER_USER_ID", "U123")

        await self.open()
        assert "isn't set up" in self.view_text()

        soul_path.write_text("# Soul\n## Goals\nShip it")
        await self.open()
        assert "Your soul is set up" in self.view_text()

    async def test_home_hides_soul_status_for_guest(self, monkeypatch):
        monkeypatch.setenv("OWNER_USER_ID", "UOWNER")
        self.fake_context.user_id = "UGUEST"

        with patch("listeners.events.app_home_opened.load_soul", AsyncMock()) as load:
            await self.open()

        load.assert_not_called()
        assert "soul" not in self.view_text().lower()
        assert "Run `/brief`" not in self.view_text()

    async def test_home_shows_connected_with_oauth_and_a_user_token(self, monkeypatch):
        monkeypatch.setenv("SLACK_CLIENT_ID", "123.456")
        monkeypatch.setenv("SLACK_REDIRECT_URI", "https://example.com/oauth")
        self.fake_context.user_token = "xoxp-1"

        await self.open()

        assert "is connected" in self.view_text()
        assert "/slack/install" not in self.view_text()

    async def test_home_links_the_install_url_without_a_user_token(self, monkeypatch):
        monkeypatch.setenv("SLACK_CLIENT_ID", "123.456")
        monkeypatch.setenv("SLACK_REDIRECT_URI", "https://example.com/oauth")

        await self.open()

        assert "disconnected" in self.view_text()
        assert "https://example.com/slack/install" in self.view_text()

    async def test_home_is_disconnected_without_oauth(self, monkeypatch):
        monkeypatch.delenv("SLACK_CLIENT_ID", raising=False)
        self.fake_context.user_token = "xoxp-1"

        await self.open()

        assert "disconnected" in self.view_text()
        assert "Learn how to enable" in self.view_text()
