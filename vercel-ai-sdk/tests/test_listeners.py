from slack_bolt.async_app import AsyncApp

from listeners import register_listeners
from listeners.actions.feedback_buttons import handle_feedback_button
from listeners.commands.brief import handle_brief
from listeners.events.agent_session_stopped import handle_agent_session_stopped
from listeners.events.app_home_opened import handle_app_home_opened
from listeners.events.app_mentioned import handle_app_mentioned
from listeners.events.message import handle_message


def registered_app():
    app = AsyncApp(token="xoxb-test", signing_secret="test-secret")
    register_listeners(app)
    return app


def test_registers_long_listeners_and_brief_as_lazy():
    app = registered_app()

    lazy_functions = [
        function
        for listener in app._async_listeners
        for function in listener.lazy_functions
    ]
    assert lazy_functions == [
        handle_brief,
        handle_agent_session_stopped,
        handle_app_mentioned,
        handle_message,
    ]


def test_lazy_listeners_ack_right_away():
    app = registered_app()

    for listener in app._async_listeners:
        if listener.lazy_functions:
            assert listener.ack_function.__name__ in {"ack_command", "ack_event"}


def test_quick_listeners_run_inline():
    app = registered_app()

    inline = [
        listener.ack_function
        for listener in app._async_listeners
        if not listener.lazy_functions
    ]
    assert inline == [handle_feedback_button, handle_app_home_opened]
