from slack_bolt.async_app import AsyncApp
from slack_bolt.context.ack.async_ack import AsyncAck

from listeners.commands.brief import handle_brief


async def ack_command(ack: AsyncAck):
    await ack()


def register(app: AsyncApp):
    app.command("/brief")(ack=ack_command, lazy=[handle_brief])
