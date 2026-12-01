import imaplib

import pytest

from inboxlink.errors import AuthError, ConfigError, ConnectionLostError
from inboxlink.providers.icloud import ICloudProvider, normalize_app_password

HEADER = (b"From: =?utf-8?q?Zo=C5=9Bka?= <zoska@icloud.com>\r\n"
          b"Subject: =?utf-8?q?Cze=C5=9B=C4=87?=\r\nDate: Mon, 1 Dec 2026 08:00:00 +0000\r\n\r\n")


class FakeIMAP:
    accept = {("me@icloud.com", "abcd-efgh-ijkl-mnop")}
    logins = []

    def login(self, user, pw):
        FakeIMAP.logins.append((user, pw))
        if (user, pw) not in self.accept:
            raise imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    def logout(self):
        pass

    def select(self, box, readonly=False):
        assert readonly is True
        return "OK", [b"2"]

    def uid(self, cmd, *args):
        if cmd == "SEARCH":
            return "OK", [b"1 2"]
        uid = args[0]
        seen = b"\\Seen" if uid == b"1" else b""
        return "OK", [(b"%s (UID %s FLAGS (%s) BODY[...] {100}" % (uid, uid, seen), HEADER), b")"]


def make(store, password="abcd-efgh-ijkl-mnop", address="me@icloud.com", factory=FakeIMAP):
    return ICloudProvider(store, imap_factory=factory, ask=lambda p: address,
                          ask_secret=lambda p: password)


@pytest.mark.parametrize("raw,expected", [
    ("abcd-efgh-ijkl-mnop", "abcd-efgh-ijkl-mnop"),
    (" ABCD-EFGH-IJKL-MNOP ", "abcd-efgh-ijkl-mnop"),
    ("abcdefghijklmnop", "abcd-efgh-ijkl-mnop"),
])
def test_app_password_normalised(raw, expected):
    assert normalize_app_password(raw) == expected


@pytest.mark.parametrize("raw", ["MyMainPassword123!", "abcd-efgh", ""])
def test_main_password_refused(raw):
    with pytest.raises(ConfigError, match="app-specific"):
        normalize_app_password(raw)


def test_connect_verify_inbox(store):
    p = make(store)
    assert p.connect("carol") == "me@icloud.com"
    assert p.verify("carol") == "me@icloud.com"
    msgs = p.list_inbox("carol", 10)
    assert [m.id for m in msgs] == ["2", "1"]  # newest first
    assert msgs[0].subject == "Cześć" and "Zośka" in msgs[0].sender
    assert msgs[0].unread is True and msgs[1].unread is False


def test_wrong_password_not_stored(store):
    with pytest.raises(AuthError):
        make(store, password="zzzz-zzzz-zzzz-zzzz").connect("carol")
    assert store.load("icloud", "carol") is None


def test_unreachable_server_retries_then_fails(store, no_sleep):
    calls = []
    def factory():
        calls.append(1)
        raise OSError("network unreachable")
    with pytest.raises(ConnectionLostError):
        make(store, factory=factory).connect("carol")
    assert len(calls) == 3


def test_reconnect_keeps_old_credentials_if_new_login_fails(store):
    make(store).connect("carol")
    with pytest.raises(AuthError):
        make(store, password="zzzz-zzzz-zzzz-zzzz").reconnect("carol")
    assert store.load("icloud", "carol")["app_password"] == "abcd-efgh-ijkl-mnop"


def test_two_users_separate(store):
    FakeIMAP.accept = FakeIMAP.accept | {("you@me.com", "qqqq-wwww-eeee-rrrr")}
    make(store).connect("carol")
    make(store, password="qqqq-wwww-eeee-rrrr", address="you@me.com").connect("dave")
    FakeIMAP.logins.clear()
    make(store).verify("dave")
    assert FakeIMAP.logins == [("you@me.com", "qqqq-wwww-eeee-rrrr")]
