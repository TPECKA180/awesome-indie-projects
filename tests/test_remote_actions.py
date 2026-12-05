from datetime import datetime, timedelta, timezone
import hashlib

import pytest

from engine.aip.core import Decision
from engine.aip.store import CatalogStore


NOW = datetime(2026, 12, 5, tzinfo=timezone.utc)
ACTION_KEY = hashlib.sha256(b"issue-1:comment:accepted").hexdigest()
PAYLOAD_HASH = hashlib.sha256(b"approved project snapshot").hexdigest()


def store_with_submission(tmp_path):
    store = CatalogStore(tmp_path / "remote-actions.sqlite3")
    store.record_submission(
        issue_id=1, user_id=42, created_at=NOW - timedelta(days=1),
        repository_id=99, body_sha256=PAYLOAD_HASH,
    )
    store.save_decision(1, Decision("accepted", ()), PAYLOAD_HASH, NOW)
    return store


def test_remote_action_is_claimed_then_completed_once(tmp_path):
    store = store_with_submission(tmp_path)
    args = {
        "action_key": ACTION_KEY, "issue_id": 1, "action_type": "comment",
        "payload_sha256": PAYLOAD_HASH, "now": NOW,
    }

    assert store.begin_remote_action(**args) is True
    assert store.begin_remote_action(**args) is False
    store.complete_remote_action(ACTION_KEY, remote_id="comment-55", now=NOW + timedelta(seconds=2))
    assert store.begin_remote_action(**args) is False
    assert store.remote_action(ACTION_KEY)["remote_id"] == "comment-55"
    assert store.pending_remote_actions() == []


def test_interrupted_remote_action_can_be_reclaimed_after_lease_expiry(tmp_path):
    store = store_with_submission(tmp_path)
    args = {
        "action_key": ACTION_KEY, "issue_id": 1, "action_type": "publish",
        "payload_sha256": PAYLOAD_HASH, "now": NOW,
    }

    assert store.begin_remote_action(**args) is True
    assert store.begin_remote_action(**args) is False
    assert store.begin_remote_action(**{**args, "now": NOW + timedelta(minutes=3)}) is True
    assert store.pending_remote_actions()[0]["state"] == "running"


def test_action_key_cannot_be_reused_for_another_payload(tmp_path):
    store = store_with_submission(tmp_path)
    args = {
        "action_key": ACTION_KEY, "issue_id": 1, "action_type": "comment",
        "payload_sha256": PAYLOAD_HASH, "now": NOW,
    }
    store.begin_remote_action(**args)

    with pytest.raises(ValueError, match="payload changed"):
        store.begin_remote_action(**{**args, "payload_sha256": hashlib.sha256(b"different").hexdigest()})


def test_retry_journal_sanitizes_errors_and_supports_retry(tmp_path):
    store = store_with_submission(tmp_path)
    args = {
        "action_key": ACTION_KEY, "issue_id": 1, "action_type": "comment",
        "payload_sha256": PAYLOAD_HASH, "now": NOW,
    }
    store.begin_remote_action(**args)
    store.retry_remote_action(
        ACTION_KEY, error_code="GitHubAPIError_503 token=secret value", now=NOW + timedelta(seconds=1),
    )
    row = store.remote_action(ACTION_KEY)
    assert row["state"] == "retry"
    assert row["error_code"] == "remote_error"
    assert store.begin_remote_action(**{**args, "now": NOW + timedelta(seconds=2)}) is True
