import os
from logging import Logger

OWNER_PLACEHOLDER = "YOUR_SLACK_USER_ID"


def owner_user_id() -> str | None:
    return os.environ.get("OWNER_USER_ID") or None


def is_owner(user_id: str | None) -> bool:
    owner = owner_user_id()
    return owner is not None and user_id == owner


def reply_user_token(user_token: str | None, is_private_reply: bool) -> str | None:
    return user_token if is_private_reply else None


def warn_if_no_owner(logger: Logger) -> None:
    owner = owner_user_id()
    if owner is None:
        problem = "OWNER_USER_ID is not set"
    elif owner == OWNER_PLACEHOLDER:
        problem = f"OWNER_USER_ID is still the placeholder {OWNER_PLACEHOLDER}"
    else:
        return
    logger.warning(
        "%s, so nobody owns this agent. Onboarding and /brief are locked until you "
        "set OWNER_USER_ID to your Slack user ID.",
        problem,
    )
