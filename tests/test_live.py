"""Live connection tests against real accounts.

Skipped by default. Connect each account once with the scripts, then run:

    INBOXLINK_LIVE=1 INBOXLINK_LIVE_USER=demo pytest tests/test_live.py -v

Only providers that are connected for that user id are tested.
"""

import os

import pytest

from inboxlink.providers import PROVIDERS
from inboxlink.store import get_store

pytestmark = pytest.mark.skipif(os.environ.get("INBOXLINK_LIVE") != "1",
                                reason="set INBOXLINK_LIVE=1 to run against real accounts")

USER = os.environ.get("INBOXLINK_LIVE_USER", "demo")


@pytest.mark.parametrize("name", sorted(PROVIDERS))
def test_live_verify_and_inbox(name):
    provider = PROVIDERS[name](get_store())
    status = provider.status(USER)
    if not status.connected:
        pytest.skip(f"{name}: user '{USER}' not connected")
    assert provider.verify(USER).lower() == status.email.lower()
    messages = provider.list_inbox(USER, limit=3)
    assert isinstance(messages, list)
    for m in messages:
        assert m.id and isinstance(m.unread, bool)
