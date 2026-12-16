from logging import Logger

import ai
from slack_bolt.context.async_context import AsyncBoltContext
from slack_bolt.context.say.async_say import AsyncSay
from slack_bolt.context.say_stream.async_say_stream import AsyncSayStream
from slack_sdk.web.async_client import AsyncWebClient

from agent import run_agent
from agent.agent import ERROR_REPLY
from agent.reply_deps import build_reply_deps
from listeners.views.feedback_builder import build_feedback_blocks
from thread_context import conversation_store, stop_store

GREETING = "Hey there! How can I help you? Ask me anything and I'll do my best."


async def handle_app_mentioned(
    client: AsyncWebClient,
    context: AsyncBoltContext,
    event: dict,
    logger: Logger,
    say: AsyncSay,
    say_stream: AsyncSayStream,
):
    if event.get("bot_id"):
        return

    async def is_stopped() -> bool:
        return await stop_store.is_stopped(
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
            try:
                history = await conversation_store.get_history(
                    channel_id, thread_ts, user_id
                )
                await conversation_store.set_history(
                    channel_id,
                    thread_ts,
                    user_id,
                    [
                        *(history or []),
                        ai.user_message(text),
                        ai.assistant_message(GREETING),
                    ],
                )
            except Exception:
                logger.exception("Failed to save the conversation history")
            return

        await client.agents_sessions_setStatus(
            channel_id=channel_id, thread_ts=thread_ts, status="processing"
        )

        history = await conversation_store.get_history(channel_id, thread_ts, user_id)

        deps = build_reply_deps(client, context, event, is_private_reply=False)
        result = await run_agent(
            cleaned_text, deps, message_history=history, is_stopped=is_stopped
        )
        if await is_stopped():
            return

        streamer = await say_stream()
        await streamer.append(markdown_text=result.final_output)
        feedback_blocks = build_feedback_blocks()
        await streamer.stop(blocks=feedback_blocks)

        try:
            await conversation_store.set_history(
                channel_id, thread_ts, user_id, result.messages
            )
        except Exception:
            logger.exception("Failed to save the conversation history")

    except Exception:
        if await is_stopped():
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
