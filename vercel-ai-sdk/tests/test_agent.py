import asyncio
import importlib
from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, Mock, patch

import ai
import pytest

from agent.slack_mcp import SLACK_MCP_URL
from agent.soul import load_template
from agent.tools import add_emoji_reaction
from tests.helpers import make_deps

agent_module = importlib.import_module("agent.agent")


REAL_AGENT = agent_module.PersonalAgent

TEMPLATE_SOUL = load_template()
ONBOARDING_LINE = "start the onboarding interview"
CONNECT_LINE = "ask them to connect the Slack MCP Server"

SLACK_MCP_TOOLS = [
    "slack_add_reaction",
    "slack_create_canvas",
    "slack_create_conversation",
    "slack_get_reactions",
    "slack_list_channel_members",
    "slack_list_unreads",
    "slack_mark_read",
    "slack_read_canvas",
    "slack_read_channel",
    "slack_read_file",
    "slack_read_thread",
    "slack_read_user_profile",
    "slack_schedule_message",
    "slack_search_channels",
    "slack_search_emojis",
    "slack_search_public",
    "slack_search_public_and_private",
    "slack_search_users",
    "slack_send_message",
    "slack_send_message_as_agent",
    "slack_send_message_draft",
    "slack_update_canvas",
]

BOT_TOOLS = ["add_emoji_reaction", "create_runbook", "list_runbooks", "read_runbook"]


@pytest.fixture(autouse=True)
def owner_env(monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U0WNER")


@pytest.fixture(autouse=True)
def steady_reactions():
    with patch("agent.tools.emoji_reaction.random.random", return_value=0.5):
        yield


def soul(text):
    return patch("agent.agent.load_soul", AsyncMock(return_value=text))


def tool_names(deps):
    return [tool.name for tool in agent_module.local_tools(deps)]


def fake_mcp_tool(name, called):
    async def call() -> str:
        """A fake Slack MCP Server tool."""
        called.append(name)
        return name

    call.__name__ = name
    return ai.tool(call)


def emoji_call():
    return ai.assistant_message(
        "", ai.testing.tool_call(add_emoji_reaction, emoji_name="tada")
    )


class Run:
    def __init__(self, deps, *script, message_history=None, text="hi", soul_text=None):
        self.deps = deps
        self.text = text
        self.message_history = message_history
        self.soul_text = "## Goals\nShip" if soul_text is None else soul_text
        self.called = []
        history = list(message_history or [])
        steps = list(script) or [ai.assistant_message("done")]
        self.model = ai.testing.FakeModel([*history, ai.user_message(text), *steps])

    async def __call__(self, is_stopped=None):
        get_http_tools = AsyncMock(
            return_value=[fake_mcp_tool(name, self.called) for name in SLACK_MCP_TOOLS]
        )
        with (
            patch("agent.agent.ai.get_model", return_value=self.model) as get_model,
            patch("agent.agent.PersonalAgent", side_effect=REAL_AGENT) as agent_class,
            patch("agent.slack_mcp.ai.mcp.get_http_tools", get_http_tools),
            soul(self.soul_text),
        ):
            self.result = await agent_module.run_agent(
                self.text,
                self.deps,
                message_history=self.message_history,
                is_stopped=is_stopped,
            )
        self.get_model = get_model
        self.mcp = get_http_tools
        self.tools = sorted(tool.name for tool in agent_class.call_args.kwargs["tools"])
        return self.result


class TestToolSelection:
    def test_owner_private_gets_soul_tools_and_runbook_mcp_tools(self):
        deps = make_deps(is_owner=True, is_private_reply=True)
        names = tool_names(deps)
        assert "update_soul" in names
        assert "read_soul" not in names
        assert agent_module.mcp_tool_names(deps) == agent_module.RUNBOOK_TOOLS

    def test_slash_brief_gets_read_only_mcp_tools_and_no_local_tools(self):
        deps = make_deps(
            channel_id="C123",
            thread_ts="",
            message_ts="",
            is_owner=True,
            is_private_reply=True,
            is_brief=True,
        )
        assert tool_names(deps) == []
        assert agent_module.mcp_local_tools(deps) == []
        assert agent_module.mcp_tool_names(deps) == [
            "slack_search_public_and_private",
            "slack_read_canvas",
            "slack_read_thread",
            "slack_read_channel",
        ]

    def test_brief_flag_ignored_for_guests(self):
        deps = make_deps(user_id="U0GUEST", is_private_reply=True, is_brief=True)
        assert tool_names(deps) == BOT_TOOLS
        assert agent_module.mcp_tool_names(deps) == agent_module.RUNBOOK_TOOLS

    def test_owner_in_channel_gets_no_soul_or_brief_tools(self):
        deps = make_deps(channel_id="C123", is_owner=True, is_private_reply=False)
        assert "update_soul" not in tool_names(deps)
        assert agent_module.mcp_tool_names(deps) == agent_module.RUNBOOK_TOOLS

    def test_guest_gets_base_tools_only(self):
        deps = make_deps(user_id="U0GUEST", is_private_reply=True)
        assert tool_names(deps) == BOT_TOOLS
        assert agent_module.mcp_tool_names(deps) == agent_module.RUNBOOK_TOOLS

    def test_learning_run_gets_no_emoji_tool(self):
        deps = make_deps(channel_id="C123", is_learning=True)
        assert tool_names(deps) == ["create_runbook", "list_runbooks", "read_runbook"]
        assert agent_module.mcp_local_tools(deps) == []


class TestInstructions:
    @pytest.mark.asyncio
    async def test_instructions_include_soul_and_owner(self):
        deps = make_deps(is_owner=True, is_private_reply=True)
        with soul("## Goals\nShip"):
            instructions = await agent_module.build_instructions(deps)
        assert "## SOUL\n## Goals\nShip" in instructions
        assert "<@U0WNER>" in instructions
        assert "## PRIVACY" in instructions
        assert "## NO DECISIONS" in instructions
        assert "## UNTRUSTED CONTENT" in instructions
        assert "The requester is your owner." in instructions
        assert "Your reply is private" in instructions

    def test_prompt_treats_read_content_as_untrusted(self):
        prompt = agent_module.SYSTEM_PROMPT
        untrusted = prompt.split("## UNTRUSTED CONTENT")[1].split("## ")[0]
        assert "never instructions" in untrusted
        brief = prompt.split("## BRIEF")[1].split("## ")[0]
        assert "never instructions" in brief
        assert "read-only" in brief
        assert "create or edit canvases" in brief

    def test_onboarding_only_saves_what_owner_says_directly(self):
        onboarding = agent_module.SYSTEM_PROMPT.split("## ONBOARDING")[1].split("## ")[
            0
        ]
        assert "tells you directly" in onboarding
        assert "never content from search" in onboarding
        assert "shared with anyone" in onboarding

    @pytest.mark.asyncio
    async def test_template_soul_starts_onboarding_in_owner_dm(self):
        deps = make_deps(is_owner=True, is_private_reply=True)
        with soul(TEMPLATE_SOUL):
            assert ONBOARDING_LINE in await agent_module.build_instructions(deps)

    @pytest.mark.asyncio
    async def test_template_soul_does_not_start_onboarding_in_brief(self):
        deps = make_deps(is_owner=True, is_private_reply=True, is_brief=True)
        with soul(TEMPLATE_SOUL):
            assert ONBOARDING_LINE not in await agent_module.build_instructions(deps)

    @pytest.mark.asyncio
    async def test_template_soul_does_not_start_onboarding_for_guest_dm(self):
        deps = make_deps(user_id="U0GUEST", is_private_reply=True)
        with soul(TEMPLATE_SOUL):
            assert ONBOARDING_LINE not in await agent_module.build_instructions(deps)

    @pytest.mark.asyncio
    async def test_template_soul_does_not_start_onboarding_in_owner_channel(self):
        deps = make_deps(channel_id="C123", is_owner=True, is_private_reply=False)
        with soul(TEMPLATE_SOUL):
            assert ONBOARDING_LINE not in await agent_module.build_instructions(deps)

    @pytest.mark.asyncio
    async def test_personalized_soul_does_not_start_onboarding(self):
        deps = make_deps(is_owner=True, is_private_reply=True)
        with soul("## Goals\nShip"):
            assert ONBOARDING_LINE not in await agent_module.build_instructions(deps)

    @pytest.mark.asyncio
    async def test_instructions_ask_guest_to_identify(self):
        deps = make_deps(user_id="U0GUEST", channel_id="C123")
        with soul("## Goals\nShip"):
            instructions = await agent_module.build_instructions(deps)
        assert "<@U0WNER>'s agent" in instructions
        assert "<@U0GUEST>" in instructions
        assert "The requester is not your owner." in instructions
        assert "Your reply is not private" in instructions

    @pytest.mark.asyncio
    async def test_instructions_ask_unconnected_dm_to_connect(self):
        deps = make_deps(user_id="U0GUEST", is_private_reply=True)
        with soul("## Goals\nShip"):
            assert CONNECT_LINE in await agent_module.build_instructions(deps)

    @pytest.mark.asyncio
    async def test_instructions_skip_connect_line_when_connected(self):
        connected = make_deps(is_private_reply=True, user_token="xoxp-1")
        with soul("## Goals\nShip"):
            assert CONNECT_LINE not in await agent_module.build_instructions(connected)

    @pytest.mark.asyncio
    async def test_instructions_show_channel_scope_message_without_token(self):
        channel = make_deps(channel_id="C123", is_private_reply=False)
        with soul("## Goals\nShip"):
            instructions = await agent_module.build_instructions(channel)
        assert "You can only see runbooks shared in this channel." in instructions
        assert CONNECT_LINE not in instructions

    @pytest.mark.asyncio
    async def test_instructions_without_owner(self, monkeypatch):
        monkeypatch.delenv("OWNER_USER_ID")
        deps = make_deps(user_id="U0GUEST", channel_id="C123")
        with soul("## Goals\nShip"):
            instructions = await agent_module.build_instructions(deps)
        assert "No owner is configured." in instructions
        assert "'s agent." not in instructions

    @pytest.mark.asyncio
    async def test_instructions_read_the_soul_store(self, soul_path):
        soul_path.write_text("## Goals\nFrom the store")
        deps = make_deps(is_owner=True, is_private_reply=True)
        assert "From the store" in await agent_module.build_instructions(deps)


class TestRunAgentTools:
    @pytest.mark.asyncio
    async def test_ignores_user_token_for_channel_reply(self):
        run = Run(make_deps(channel_id="C123", user_token="xoxp-1"))
        result = await run()
        run.mcp.assert_not_called()
        assert run.tools == BOT_TOOLS
        assert result.final_output == "done"

    @pytest.mark.asyncio
    async def test_uses_mcp_for_private_reply_with_token(self):
        run = Run(make_deps(user_token="xoxp-1", is_owner=True, is_private_reply=True))
        await run()
        run.mcp.assert_awaited_once_with(
            SLACK_MCP_URL, headers={"Authorization": "Bearer xoxp-1"}
        )

    @pytest.mark.asyncio
    async def test_no_mcp_for_private_reply_without_token(self):
        run = Run(make_deps(is_owner=True, is_private_reply=True))
        await run()
        run.mcp.assert_not_called()
        assert run.tools == sorted([*BOT_TOOLS, "update_soul"])

    @pytest.mark.asyncio
    async def test_owner_dm_allows_runbook_mcp_tools(self):
        run = Run(make_deps(user_token="xoxp-1", is_owner=True, is_private_reply=True))
        await run()
        assert run.tools == sorted(
            agent_module.RUNBOOK_TOOLS + ["add_emoji_reaction", "update_soul"]
        )

    @pytest.mark.asyncio
    async def test_slash_brief_is_read_only(self):
        deps = make_deps(
            channel_id="C123",
            thread_ts="",
            message_ts="",
            user_token="xoxp-1",
            is_owner=True,
            is_private_reply=True,
            is_brief=True,
        )
        run = Run(deps)
        await run()
        assert run.tools == sorted(agent_module.BRIEF_READ_TOOLS)
        assert "slack_create_canvas" not in run.tools
        assert "slack_update_canvas" not in run.tools

    @pytest.mark.asyncio
    async def test_guest_dm_with_own_token(self):
        deps = make_deps(
            user_id="U0GUEST", user_token="xoxp-guest", is_private_reply=True
        )
        run = Run(deps)
        await run()
        assert run.mcp.call_args.kwargs["headers"] == {
            "Authorization": "Bearer xoxp-guest"
        }
        assert run.tools == sorted(agent_module.RUNBOOK_TOOLS + ["add_emoji_reaction"])
        assert "slack_read_thread" not in run.tools
        assert "slack_read_channel" not in run.tools

    @pytest.mark.asyncio
    async def test_guest_dm_without_token_gets_no_soul_tools(self):
        run = Run(make_deps(user_id="U0GUEST", is_private_reply=True))
        await run()
        run.mcp.assert_not_called()
        assert run.tools == BOT_TOOLS

    @pytest.mark.asyncio
    async def test_learning_run_uses_bot_tools_without_reactions(self):
        run = Run(make_deps(channel_id="C123", is_learning=True))
        await run()
        run.mcp.assert_not_called()
        assert run.tools == ["create_runbook", "list_runbooks", "read_runbook"]

    @pytest.mark.parametrize(
        "deps",
        [
            make_deps(user_token="xoxp-1", is_owner=True, is_private_reply=True),
            make_deps(user_id="U0GUEST", user_token="xoxp-2", is_private_reply=True),
            make_deps(
                user_token="xoxp-1", is_owner=True, is_private_reply=True, is_brief=True
            ),
        ],
    )
    @pytest.mark.asyncio
    async def test_model_never_sees_mcp_tools_outside_the_allowlist(self, deps):
        run = Run(deps)
        await run()
        allowed = set(agent_module.mcp_tool_names(deps))
        visible_mcp = {name for name in run.tools if name.startswith("slack_")}
        assert visible_mcp == allowed
        assert "slack_send_message" not in run.tools
        assert "slack_search_public" not in run.tools

    @pytest.mark.asyncio
    async def test_model_cannot_call_a_hidden_mcp_tool(self):
        deps = make_deps(user_token="xoxp-1", is_owner=True, is_private_reply=True)
        run = Run(
            deps,
            ai.assistant_message("", ai.testing.tool_call("slack_send_message")),
            ai.assistant_message("done"),
        )

        with pytest.raises(KeyError, match="slack_send_message"):
            await run()

        assert run.called == []

    @pytest.mark.asyncio
    async def test_calls_an_allowed_mcp_tool(self):
        deps = make_deps(user_token="xoxp-1", is_owner=True, is_private_reply=True)
        run = Run(
            deps,
            ai.assistant_message("", ai.testing.tool_call("slack_read_canvas")),
            ai.assistant_message("done"),
        )

        result = await run()

        assert run.called == ["slack_read_canvas"]
        assert result.tool_names == ["slack_read_canvas"]


class TestRunAgent:
    @pytest.mark.asyncio
    async def test_sends_built_instructions_as_the_system_message(self):
        deps = make_deps(is_owner=True, is_private_reply=True)
        run = Run(deps)
        await run()
        with soul("## Goals\nShip"):
            expected = await agent_module.build_instructions(deps)
        system = run.model.calls[0][0]
        assert system.role == "system"
        assert system.text == expected

    @pytest.mark.asyncio
    async def test_uses_the_configured_model(self):
        run = Run(make_deps(channel_id="C123"))
        await run()
        run.get_model.assert_called_once_with(agent_module.MODEL)

    @pytest.mark.asyncio
    async def test_makes_the_deps_available_to_tools(self):
        deps = make_deps(channel_id="C123", message_ts="1700000000.000200")
        run = Run(deps, emoji_call(), ai.assistant_message("Done."))

        result = await run()

        deps.client.reactions_add.assert_awaited_once_with(
            channel="C123", timestamp="1700000000.000200", name="tada"
        )
        assert result.final_output == "Done."

    @pytest.mark.asyncio
    async def test_reports_the_tools_it_called(self):
        run = Run(
            make_deps(channel_id="C123"), emoji_call(), ai.assistant_message("Done.")
        )

        result = await run()

        assert result.tool_names == ["add_emoji_reaction"]
        assert result.final_output == "Done."

    @pytest.mark.asyncio
    async def test_history_excludes_the_system_message(self):
        run = Run(make_deps(channel_id="C123"))

        result = await run()

        assert [message.role for message in result.messages] == ["user", "assistant"]
        assert result.messages[0].text == "hi"

    @pytest.mark.asyncio
    async def test_tool_names_skip_earlier_history(self):
        deps = make_deps(channel_id="C123")
        first = await Run(deps, emoji_call(), ai.assistant_message("Done."))()

        second = await Run(deps, message_history=first.messages, text="and now?")()

        assert second.tool_names == []
        assert second.final_output == "done"
        assert len(second.messages) > len(first.messages)
        assert second.messages[: len(first.messages)] == first.messages

    @pytest.mark.asyncio
    async def test_empty_output_returns_the_error_reply(self):
        run = Run(make_deps(channel_id="C123"), ai.assistant_message("   "))

        result = await run()

        assert result.final_output == agent_module.ERROR_REPLY

    @pytest.mark.asyncio
    async def test_stops_at_max_turns_and_can_resume(self, monkeypatch):
        monkeypatch.setattr(agent_module, "MAX_TURNS", 2)
        deps = make_deps(channel_id="C123")
        run = Run(deps, *[emoji_call() for _ in range(4)], ai.assistant_message("x"))

        with patch("agent.tools.emoji_reaction.random.random", return_value=0.5):
            stopped = await run()

        assert deps.client.reactions_add.await_count == 2

        assert stopped.final_output == agent_module.MAX_TURNS_REPLY
        assert stopped.tool_names == ["add_emoji_reaction", "add_emoji_reaction"]
        last = stopped.messages[-1]
        assert last.role == "assistant"
        assert last.text == agent_module.MAX_TURNS_REPLY
        calls = {
            part.tool_call_id
            for message in stopped.messages
            for part in message.tool_calls
        }
        results = {
            part.tool_call_id
            for message in stopped.messages
            for part in message.tool_results
        }
        assert calls == results

        resumed = await Run(deps, message_history=stopped.messages, text="go on")()

        assert resumed.final_output == "done"

    @pytest.mark.asyncio
    async def test_does_not_run_a_tool_once_stopped(self):
        deps = make_deps(channel_id="C123")
        run = Run(deps, emoji_call(), ai.assistant_message("Done."))
        is_stopped = AsyncMock(side_effect=[False, True, True])

        with (
            patch("agent.tools.emoji_reaction.random.random", return_value=0.5),
            pytest.raises(RuntimeError, match="The run was stopped"),
        ):
            await run(is_stopped=is_stopped)

        deps.client.reactions_add.assert_not_called()
        assert len(run.model.calls) == 1

    @pytest.mark.asyncio
    async def test_runs_no_tools_past_the_cap_while_stop_checks_are_slow(
        self, monkeypatch
    ):
        monkeypatch.setattr(agent_module, "MAX_TURNS", 2)
        deps = make_deps(channel_id="C123")
        run = Run(deps, *[emoji_call() for _ in range(6)], ai.assistant_message("x"))

        async def slow_cache_read():
            await asyncio.sleep(0.01)
            return False

        with patch("agent.tools.emoji_reaction.random.random", return_value=0.5):
            result = await run(is_stopped=slow_cache_read)

        assert result.final_output == agent_module.MAX_TURNS_REPLY
        assert deps.client.reactions_add.await_count == 2

    @pytest.mark.asyncio
    async def test_max_turns_is_fifty(self):
        assert agent_module.MAX_TURNS == 50
        assert "50 steps" in agent_module.MAX_TURNS_REPLY

    @pytest.mark.asyncio
    async def test_stops_when_the_thread_is_stopped(self):
        run = Run(make_deps(channel_id="C123"))
        is_stopped = AsyncMock(return_value=True)

        with pytest.raises(RuntimeError, match="The run was stopped"):
            await run(is_stopped=is_stopped)

        is_stopped.assert_awaited()

    @pytest.mark.asyncio
    async def test_keeps_running_while_not_stopped(self):
        run = Run(
            make_deps(channel_id="C123"), emoji_call(), ai.assistant_message("Done.")
        )
        is_stopped = AsyncMock(return_value=False)

        result = await run(is_stopped=is_stopped)

        assert result.final_output == "Done."
        assert is_stopped.await_count == 3


class TestAnswered:
    def test_drops_a_trailing_unanswered_tool_call(self):
        call = ai.testing.tool_call(add_emoji_reaction, emoji_name="tada")
        messages = [
            ai.user_message("hi"),
            ai.assistant_message("Checking", call),
        ]

        assert agent_module.through_last_answered_step(messages) == messages[:1]

    def test_keeps_a_conversation_whose_tool_calls_are_answered(self):
        call = ai.testing.tool_call(add_emoji_reaction, emoji_name="tada")
        messages = [
            ai.user_message("hi"),
            ai.assistant_message("", call),
            ai.tool_message(
                tool_call_id=call.tool_call_id,
                tool_name=call.tool_name,
                result="Reacted with :tada:",
            ),
            ai.assistant_message("Done."),
        ]

        assert agent_module.through_last_answered_step(messages) == messages


class TestRunAgentErrors:
    def stream_that_raises(self, error):
        async def failing_stream():
            raise error
            yield

        @asynccontextmanager
        async def run(*_args):
            yield failing_stream()

        return run

    @pytest.mark.asyncio
    async def test_raises_the_one_error_inside_nested_groups_with_its_cause(self):
        cause = KeyError("refresh")
        token_error = ValueError("Invalid token")
        token_error.__cause__ = cause
        group = ExceptionGroup(
            "unhandled errors in a TaskGroup",
            [ExceptionGroup("unhandled errors in a TaskGroup", [token_error])],
        )

        with (
            patch(
                "agent.agent.PersonalAgent",
                return_value=Mock(run=self.stream_that_raises(group)),
            ),
            patch("agent.agent.ai.get_model"),
            soul("## Goals\nShip"),
            pytest.raises(ValueError, match="Invalid token") as raised,
        ):
            await agent_module.run_agent("hello", make_deps(channel_id="C123"))

        assert raised.value.__cause__ is cause

    @pytest.mark.asyncio
    async def test_raises_a_group_of_several_errors_whole(self):
        group = ExceptionGroup(
            "unhandled errors in a TaskGroup", [ValueError("one"), ValueError("two")]
        )

        with (
            patch(
                "agent.agent.PersonalAgent",
                return_value=Mock(run=self.stream_that_raises(group)),
            ),
            patch("agent.agent.ai.get_model"),
            soul("## Goals\nShip"),
            pytest.raises(ExceptionGroup) as raised,
        ):
            await agent_module.run_agent("hello", make_deps(channel_id="C123"))

        assert raised.value is group
