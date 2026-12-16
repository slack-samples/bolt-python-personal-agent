import asyncio
from logging import Logger

from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart
from slack_bolt import BoltContext, Say, SayStream
from slack_sdk import WebClient

from agent import run_agent
from agent.agent import ERROR_REPLY
from agent.reply_deps import build_reply_deps
from listeners.views.feedback_builder import build_feedback_blocks
from thread_context import conversation_store, run_store

GREETING = "Hey there! How can I help you? Ask me anything and I'll do my best."


def handle_app_mentioned(
    client: WebClient,
    context: BoltContext,
    event: dict,
    logger: Logger,
    say: Say,
    say_stream: SayStream,
):
    """Handle @mentions in channels."""
    if event.get("bot_id"):
        return

    run = run_store.start(
        context.channel_id, event.get("thread_ts") or event["ts"], event["ts"]
    )
    try:
        channel_id = context.channel_id
        text = event.get("text", "")
        thread_ts = event.get("thread_ts") or event["ts"]
        user_id = context.user_id

        cleaned_text = text.replace(f"<@{context.bot_user_id}>", "").strip()

        if not cleaned_text:
            say(text=GREETING, thread_ts=thread_ts)
            history = conversation_store.get_history(channel_id, thread_ts, user_id)
            conversation_store.set_history(
                channel_id,
                thread_ts,
                user_id,
                [
                    *(history or []),
                    ModelRequest(parts=[UserPromptPart(content=text)]),
                    ModelResponse(parts=[TextPart(content=GREETING)]),
                ],
            )
            return

        client.agents_sessions_setStatus(
            channel_id=channel_id, thread_ts=thread_ts, status="processing"
        )

        history = conversation_store.get_history(channel_id, thread_ts, user_id)

        deps = build_reply_deps(client, context, event, is_private_reply=False)
        result = asyncio.run(
            run_agent(
                cleaned_text, deps, message_history=history, cancellation_token=run
            )
        )
        if run.cancelled:
            return

        streamer = say_stream()
        streamer.append(markdown_text=result.final_output)
        feedback_blocks = build_feedback_blocks()
        streamer.stop(blocks=feedback_blocks)

        conversation_store.set_history(channel_id, thread_ts, user_id, result.messages)

    except Exception:
        if run.cancelled:
            return
        logger.exception("Failed to handle app mention")
        try:
            say(
                text=ERROR_REPLY,
                thread_ts=event.get("thread_ts") or event["ts"],
            )
        finally:
            client.agents_sessions_setStatus(
                channel_id=context.channel_id,
                thread_ts=event.get("thread_ts") or event["ts"],
                status="active",
            )
    finally:
        run_store.finish(context.channel_id, event.get("thread_ts") or event["ts"], run)
