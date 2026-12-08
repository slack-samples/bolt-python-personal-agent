import ai
from vercel.blob import BlobError

from agent.context import agent_deps_var
from agent.soul import save_soul


@ai.tool
async def update_soul(markdown: str) -> str:
    """Update the owner's soul file.

    Args:
        markdown: The new soul content as markdown.
    """
    deps = agent_deps_var.get()

    if not deps.is_owner or not deps.is_private_reply:
        return "Only the owner can change the soul, in a direct message."

    if not markdown.strip():
        return "The soul can't be empty."

    try:
        await save_soul(markdown)
    except (OSError, BlobError) as e:
        return f"Could not save your soul: {e}"
    return "Saved your soul."
