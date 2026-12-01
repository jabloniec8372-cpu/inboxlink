import json

import pytest

from inboxlink.errors import ConfigError, InboxLinkError
from inboxlink.store import KeyringStore, MemoryStore, PassphraseFileStore, record_name


class FakeKeyring:
    def __init__(self):
        self.vault = {}

    def get_password(self, service, name):
        return self.vault.get((service, name))

    def set_password(self, service, name, value):
        self.vault[(service, name)] = value

    def delete_password(self, service, name):
        self.vault.pop((service, name))


@pytest.fixture(params=["keyring", "file", "memory"])
def any_store(request, tmp_path):
    if request.param == "keyring":
        return KeyringStore(tmp_path, keyring_module=FakeKeyring())
    if request.param == "file":
        return PassphraseFileStore(tmp_path, passphrase="correct horse battery staple")
    return MemoryStore()


def test_roundtrip_and_delete(any_store):
    any_store.save("gmail", "alice", {"email": "a@x.com", "token": "secret"})
    assert any_store.load("gmail", "alice") == {"email": "a@x.com", "token": "secret"}
    assert any_store.delete("gmail", "alice") is True
    assert any_store.load("gmail", "alice") is None
    assert any_store.delete("gmail", "alice") is False


def test_users_and_providers_are_isolated(any_store):
    any_store.save("gmail", "alice", {"email": "alice@x.com"})
    any_store.save("gmail", "bob", {"email": "bob@x.com"})
    any_store.save("outlook", "alice", {"email": "alice@corp.com"})
    assert any_store.load("gmail", "alice")["email"] == "alice@x.com"
    assert any_store.load("gmail", "bob")["email"] == "bob@x.com"
    assert any_store.load("outlook", "alice")["email"] == "alice@corp.com"
    any_store.delete("gmail", "alice")
    assert any_store.load("gmail", "bob") is not None
    assert any_store.load("outlook", "alice") is not None


@pytest.mark.parametrize("bad", ["", "a b", "../etc", "x" * 129, "a/b", "a;b"])
def test_invalid_user_ids_rejected(any_store, bad):
    with pytest.raises(ConfigError):
        any_store.save("gmail", bad, {})


def test_nothing_secret_on_disk_in_plain_text(tmp_path):
    store = PassphraseFileStore(tmp_path, passphrase="correct horse battery staple")
    store.save("icloud", "alice@example.com", {"app_password": "abcd-efgh-ijkl-mnop"})
    files = list(tmp_path.iterdir())
    assert len(files) == 1
    content = files[0].read_text()
    assert "abcd-efgh" not in content
    assert "alice" not in content and "alice" not in files[0].name  # no address leaks
    assert files[0].name == record_name("icloud", "alice@example.com") + ".json"


def test_wrong_passphrase_fails_cleanly(tmp_path):
    PassphraseFileStore(tmp_path, passphrase="correct horse battery staple").save("gmail", "u", {"a": 1})
    with pytest.raises(InboxLinkError, match="cannot be decrypted"):
        PassphraseFileStore(tmp_path, passphrase="another long passphrase").load("gmail", "u")


def test_short_master_key_rejected(tmp_path):
    with pytest.raises(ConfigError):
        PassphraseFileStore(tmp_path, passphrase="short")


def test_keyring_key_removed_on_delete(tmp_path):
    kr = FakeKeyring()
    store = KeyringStore(tmp_path, keyring_module=kr)
    store.save("outlook", "u1", {"big": "x" * 10_000})  # larger than Windows vault limit
    assert len(kr.vault) == 1 and len(next(iter(kr.vault.values()))) < 100
    store.delete("outlook", "u1")
    assert kr.vault == {}


def test_file_is_valid_envelope(tmp_path):
    store = PassphraseFileStore(tmp_path, passphrase="correct horse battery staple")
    store.save("gmail", "u", {"a": 1})
    env = json.loads(next(tmp_path.iterdir()).read_text())
    assert env["version"] == 1 and env["salt"] and env["ciphertext"]
