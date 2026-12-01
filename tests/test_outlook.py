import pytest
from conftest import FakeResponse, FakeSession

from inboxlink.errors import AccountMismatchError, AuthError, ConfigError, ConnectionLostError, NotConnectedError
from inboxlink.providers.outlook import OutlookProvider


class FakeCache:
    def __init__(self):
        self.blob = "{}"
        self.has_state_changed = False

    def deserialize(self, blob):
        self.blob = blob

    def serialize(self):
        return self.blob


class FakeApp:
    silent_result = {"access_token": "AT-silent"}
    device_result = {"access_token": "AT-new", "id_token_claims": {"preferred_username": "anna@contoso.com"}}

    def __init__(self, client_id, authority, token_cache):
        self.client_id, self.authority, self.cache = client_id, authority, token_cache

    def initiate_device_flow(self, scopes):
        return {"user_code": "ABCD", "message": "Go to https://microsoft.com/devicelogin and enter ABCD"}

    def acquire_token_by_device_flow(self, flow):
        self.cache.blob = '{"refresh":"RT"}'
        return FakeApp.device_result

    def acquire_token_interactive(self, scopes, login_hint=None, prompt=None):
        return FakeApp.device_result

    def get_accounts(self, username=None):
        return [{"username": username}]

    def acquire_token_silent(self, scopes, account):
        return FakeApp.silent_result


class FakeMsal:
    SerializableTokenCache = FakeCache
    PublicClientApplication = FakeApp


def me_route(address="anna@contoso.com"):
    return FakeResponse(200, {"mail": address, "userPrincipalName": address})


@pytest.fixture
def session():
    return FakeSession({
        "/me/mailFolders/inbox/messages": FakeResponse(200, {"value": [{
            "id": "m1", "subject": "Invoice", "isRead": False, "bodyPreview": "Please find...",
            "receivedDateTime": "2026-12-01T08:00:00Z",
            "from": {"emailAddress": {"name": "Bob", "address": "bob@x.com"}}}]}),
        "/me": me_route(),
    })


@pytest.fixture
def provider(store, session):
    FakeApp.silent_result = {"access_token": "AT-silent"}
    return OutlookProvider(store, client_id="cid", msal_module=FakeMsal, session=session,
                           prompt=lambda m: None)


def test_connect_stores_cache_and_verifies_address(provider, store, session):
    assert provider.connect("u1") == "anna@contoso.com"
    rec = store.load("outlook", "u1")
    assert rec["email"] == "anna@contoso.com" and rec["token_cache"] == '{"refresh":"RT"}'
    assert session.calls[-1][2]["headers"]["Authorization"] == "Bearer AT-new"


def test_connect_rejects_other_account(provider, store):
    with pytest.raises(AccountMismatchError):
        provider.connect("u1", expected_email="someone@else.com")
    assert store.load("outlook", "u1") is None


def test_missing_client_id_is_config_error(store, monkeypatch):
    monkeypatch.delenv("INBOXLINK_MS_CLIENT_ID", raising=False)
    with pytest.raises(ConfigError):
        OutlookProvider(store, msal_module=FakeMsal).connect("u1")


def test_inbox_maps_messages(provider):
    provider.connect("u1")
    [m] = provider.list_inbox("u1", limit=5)
    assert (m.subject, m.unread, m.sender) == ("Invoice", True, "Bob <bob@x.com>")


def test_expired_session_asks_for_reconnect(provider):
    provider.connect("u1")
    FakeApp.silent_result = None
    with pytest.raises(AuthError, match="expired"):
        provider.verify("u1")


def test_http_401_is_auth_error(provider, session):
    provider.connect("u1")
    session.routes["/me"] = FakeResponse(401, {}, "unauthorized")
    with pytest.raises(AuthError):
        provider.verify("u1")


def test_503_is_retried_then_raises(provider, session, no_sleep):
    provider.connect("u1")
    session.routes["/me"] = FakeResponse(503, {}, "busy")
    before = len(session.calls)
    with pytest.raises(ConnectionLostError):
        provider.verify("u1")
    assert len(session.calls) - before == 3


def test_not_connected(provider):
    with pytest.raises(NotConnectedError):
        provider.list_inbox("nobody")


def test_disconnect_and_status(provider):
    provider.connect("u1")
    assert provider.status("u1").connected
    assert provider.disconnect("u1") is True
    assert not provider.status("u1").connected
    assert provider.disconnect("u1") is False
