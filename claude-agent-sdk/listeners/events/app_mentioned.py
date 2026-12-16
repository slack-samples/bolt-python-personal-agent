from logging import Logger

from slack_bolt.context.async_context import AsyncBoltContext
from slack_bolt.context.say.async_say import AsyncSay
from slack_bolt.context.say_stream.async_say_stream import AsyncSayStream
from slack_sdk.web.async_client import AsyncWebClient

from agent import run_agent
from agent.agent import ERROR_REPLY
from agent.reply_deps import build_reply_deps
from listeners.views.feedback_builder import build_feedback_blocks
from thread_context import run_store, session_store

GREETING = "Hey there! How can I help you? Ask me anything and I'll do my best."


async def handle_app_mentioned(
    client: AsyncWebClient,
    context: AsyncBoltContext,
    event: dict,
    logger: Logger,
    say: AsyncSay,
    say_stream: AsyncSayStream,
):
    """Handle @mentions in channels."""
    if event.get("bot_id"):
        return

    stopped = run_store.start(
        context.channel_id, event.get("thread_ts") or event["ts"], event["ts"]
    )
    try:
        channel_id = context.channel_id
        text = event.get("text", "")
        thread_ts = event.get("thread_ts") or event["ts"]
        user_id = context.user_id

        cleaned_text = text.replace(f"<@{context.bot_user_id}>", "").strip()

        if not cleaned_text:
            await say(text=GREETING, thread_ts=thread_ts)
            session_store.engage_thread(channel_id, thread_ts, user_id)
            return

        await client.agents_sessions_setStatus(
            channel_id=channel_id, thread_ts=thread_ts, status="processing"
        )

        session_id = session_store.get_session(channel_id, thread_ts, user_id)

        deps = build_reply_deps(client, context, event, is_private_reply=False)
        result = await run_agent(
            cleaned_text, deps, session_id=session_id, stopped=stopped
        )
        if stopped.is_set():
            return

        streamer = await say_stream()
        await streamer.append(markdown_text=result.final_output)
        feedback_blocks = build_feedback_blocks()
        await streamer.stop(blocks=feedback_blocks)

        if result.session_id:
            session_store.set_session(channel_id, thread_ts, user_id, result.session_id)

    except Exception:
        if stopped.is_set():
            return
        logger.exception("Failed to handle app mention")
        try:
            await say(
                text=ERROR_REPLY,
                thread_ts=event.get("thread_ts") or event["ts"],
            )
        finally:
            await client.agents_sessions_setStatus(
                channel_id=context.channel_id,
                thread_ts=event.get("thread_ts") or event["ts"],
                status="active",
            )
    finally:
        run_store.finish(
            context.channel_id, event.get("thread_ts") or event["ts"], stopped
        )
