import logging

from agent.access import is_owner, owner_user_id, reply_user_token, warn_if_no_owner


def test_is_owner_matches_owner_user_id(monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "U0WNER")
    assert is_owner("U0WNER") is True
    assert is_owner("U0THER") is False


def test_no_owner_when_env_unset(monkeypatch):
    monkeypatch.delenv("OWNER_USER_ID", raising=False)
    assert owner_user_id() is None
    assert is_owner("U0WNER") is False
    assert is_owner(None) is False


def test_no_owner_when_env_empty(monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "")
    assert owner_user_id() is None


def test_reply_user_token_only_for_private_replies():
    assert reply_user_token("xoxp-1", True) == "xoxp-1"
    assert reply_user_token("xoxp-1", False) is None
    assert reply_user_token(None, True) is None


def test_warns_when_owner_unset(monkeypatch, caplog):
    monkeypatch.delenv("OWNER_USER_ID", raising=False)
    warn_if_no_owner(logging.getLogger(__name__))
    assert "OWNER_USER_ID is not set" in caplog.text
    assert "/brief" in caplog.text


def test_warns_when_owner_is_the_placeholder(monkeypatch, caplog):
    monkeypatch.setenv("OWNER_USER_ID", "YOUR_SLACK_USER_ID")
    warn_if_no_owner(logging.getLogger(__name__))
    assert "still the placeholder YOUR_SLACK_USER_ID" in caplog.text


def test_no_warning_when_owner_set(monkeypatch, caplog):
    monkeypatch.setenv("OWNER_USER_ID", "U0WNER")
    warn_if_no_owner(logging.getLogger(__name__))
    assert caplog.text == ""


def test_placeholder_owner_counts_as_no_owner(monkeypatch):
    monkeypatch.setenv("OWNER_USER_ID", "YOUR_SLACK_USER_ID")
    assert owner_user_id() is None
    assert not is_owner("YOUR_SLACK_USER_ID")
