import json

import pytest
from conftest import FakeResponse, FakeSession

from inboxlink.errors import AccountMismatchError, AuthError, ConfigError
from inboxlink.providers.gmail import GmailProvider


class FakeCreds:
    refresh_fails = False

    def __init__(self, token="AT", refresh_token="RT", valid=True):
        self.token, self.refresh_token, self.valid = token, refresh_token, valid

    def to_json(self):
        return json.dumps({"token": self.token, "refresh_token": self.refresh_token, "valid": self.valid})

    @classmethod
    def from_authorized_user_info(cls, info, scopes):
        return cls(info["token"], info["refresh_token"], info["valid"])

    def refresh(self, request):
        if FakeCreds.refresh_fails:
            raise RuntimeError("invalid_grant")
        self.token, self.valid = "AT-refreshed", True


class FakeFlow:
    creds = FakeCreds()
    last_kwargs = None

    def run_local_server(self, **kwargs):
        FakeFlow.last_kwargs = kwargs
        return FakeFlow.creds


@pytest.fixture
def secrets_file(tmp_path):
    f = tmp_path / "client_secret.json"
    f.write_text("{}")
    return str(f)


@pytest.fixture
def session():
    msg = {"id": "g1", "labelIds": ["INBOX", "UNREAD"], "snippet": "Hello there",
           "payload": {"headers": [{"name": "Subject", "value": "Hi"},
                                   {"name": "From", "value": "Eve <eve@x.com>"},
                                   {"name": "Date", "value": "Mon, 1 Dec 2026 08:00:00 +0000"}]}}
    return FakeSession({
        "/profile": FakeResponse(200, {"emailAddress": "tom@gmail.com"}),
        "/messages/g1": FakeResponse(200, msg),
        "/messages": FakeResponse(200, {"messages": [{"id": "g1"}]}),
        "oauth2.googleapis.com/revoke": FakeResponse(200, {}),
    })


@pytest.fixture
def provider(store, session, secrets_file):
    FakeCreds.refresh_fails = False
    FakeFlow.creds = FakeCreds()
    return GmailProvider(store, client_secrets=secrets_file, flow_factory=lambda f, s: FakeFlow(),
                         credentials_cls=FakeCreds, refresh_request=object(), session=session)


def test_connect_verifies_and_stores(provider, store):
    assert provider.connect("alice", expected_email="tom@gmail.com") == "tom@gmail.com"
    assert FakeFlow.last_kwargs["login_hint"] == "tom@gmail.com"
    assert store.load("gmail", "alice")["email"] == "tom@gmail.com"


def test_connect_wrong_account(provider, store):
    with pytest.raises(AccountMismatchError):
        provider.connect("alice", expected_email="other@gmail.com")
    assert store.load("gmail", "alice") is None


def test_no_refresh_token_rejected(provider):
    FakeFlow.creds = FakeCreds(refresh_token=None)
    with pytest.raises(AuthError, match="refresh token"):
        provider.connect("alice")


def test_missing_secrets_file(store):
    with pytest.raises(ConfigError):
        GmailProvider(store, client_secrets="/nope.json").connect("alice")


def test_expired_token_is_refreshed_and_saved(provider, store):
    provider.connect("alice")
    rec = store.load("gmail", "alice")
    rec["credentials"] = FakeCreds(token="old", valid=False).to_json()
    store.save("gmail", "alice", rec)
    assert provider.verify("alice") == "tom@gmail.com"
    assert json.loads(store.load("gmail", "alice")["credentials"])["token"] == "AT-refreshed"


def test_revoked_token_gives_reconnect_hint(provider, store):
    provider.connect("alice")
    rec = store.load("gmail", "alice")
    rec["credentials"] = FakeCreds(valid=False).to_json()
    store.save("gmail", "alice", rec)
    FakeCreds.refresh_fails = True
    with pytest.raises(AuthError) as e:
        provider.list_inbox("alice")
    assert "reconnect" in e.value.hint


def test_inbox(provider):
    provider.connect("alice")
    [m] = provider.list_inbox("alice", 3)
    assert (m.subject, m.sender, m.unread, m.snippet) == ("Hi", "Eve <eve@x.com>", True, "Hello there")


def test_disconnect_revokes_remotely(provider, session, store):
    provider.connect("alice")
    assert provider.disconnect("alice")
    assert any("revoke" in url for _, url, _ in session.calls)
    assert store.load("gmail", "alice") is None


def test_disconnect_deletes_locally_even_if_revoke_fails(provider, session, store):
    provider.connect("alice")
    def boom(url, kw):
        raise OSError("offline")
    session.routes["oauth2.googleapis.com/revoke"] = boom
    assert provider.disconnect("alice")
    assert store.load("gmail", "alice") is None
