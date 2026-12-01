"""Per-user credential storage.

Tokens and app passwords are never written in plain text and never hardcoded.
Every (provider, user_id) pair gets its own encrypted record, so one user's
connection can never read or overwrite another user's.

Backends
--------
``keyring`` (default)
    A random 256-bit data key per (provider, user) is kept in the operating
    system's credential vault (Windows Credential Manager, macOS Keychain,
    Secret Service on Linux). The encrypted payload lives in a file. This
    avoids the size limits some vaults have (Windows: ~2.5 KB per secret,
    while a Microsoft token cache is often larger).

``file``
    For servers/containers without an OS vault. The data key is derived from
    the ``INBOXLINK_MASTER_KEY`` passphrase with scrypt and a per-record salt.

``memory``
    In-process only, for tests.

Encryption is Fernet (AES-128-CBC + HMAC-SHA256) from ``cryptography``.
Record files are written atomically with 0600 permissions where the OS
supports it. File names are hashes, so e-mail addresses do not leak into
directory listings.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
import tempfile
from abc import ABC, abstractmethod
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt

from .errors import ConfigError, InboxLinkError

USER_ID_RE = re.compile(r"^[A-Za-z0-9._@+-]{1,128}$")
KEYRING_SERVICE = "inboxlink"


def validate_user_id(user_id: str) -> str:
    """User ids separate connections. Keep them simple and predictable."""
    if not isinstance(user_id, str) or not USER_ID_RE.match(user_id):
        raise ConfigError(
            f"Invalid user id: {user_id!r}",
            hint="Use 1-128 characters: letters, digits and . _ @ + -",
        )
    return user_id


def record_name(provider: str, user_id: str) -> str:
    digest = hashlib.sha256(f"{provider}\0{user_id}".encode()).hexdigest()[:32]
    return f"{provider}-{digest}"


def default_store_dir() -> Path:
    env = os.environ.get("INBOXLINK_STORE_DIR")
    if env:
        return Path(env).expanduser()
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "InboxLink"
    return Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "inboxlink"


class CredentialStore(ABC):
    """Stores one JSON-serialisable dict per (provider, user_id)."""

    @abstractmethod
    def load(self, provider: str, user_id: str) -> dict | None: ...

    @abstractmethod
    def save(self, provider: str, user_id: str, data: dict) -> None: ...

    @abstractmethod
    def delete(self, provider: str, user_id: str) -> bool: ...


class MemoryStore(CredentialStore):
    def __init__(self) -> None:
        self._data: dict[tuple[str, str], str] = {}

    def load(self, provider, user_id):
        raw = self._data.get((provider, validate_user_id(user_id)))
        return json.loads(raw) if raw else None

    def save(self, provider, user_id, data):
        self._data[(provider, validate_user_id(user_id))] = json.dumps(data)

    def delete(self, provider, user_id):
        return self._data.pop((provider, validate_user_id(user_id)), None) is not None


class _EncryptedFileStore(CredentialStore):
    """Shared file handling; subclasses decide where the key comes from."""

    def __init__(self, directory: Path | None = None) -> None:
        self.directory = Path(directory) if directory else default_store_dir()

    # --- key handling (subclass) ---
    @abstractmethod
    def _key_for(self, name: str, salt: bytes | None, create: bool) -> tuple[bytes, bytes]:
        """Return (fernet_key, salt). ``salt`` is stored next to the ciphertext."""

    @abstractmethod
    def _forget_key(self, name: str) -> None: ...

    # --- file handling ---
    def _path(self, name: str) -> Path:
        return self.directory / f"{name}.json"

    def load(self, provider, user_id):
        name = record_name(provider, validate_user_id(user_id))
        path = self._path(name)
        if not path.exists():
            return None
        envelope = json.loads(path.read_text(encoding="utf-8"))
        salt = base64.b64decode(envelope["salt"]) if envelope.get("salt") else None
        key, _ = self._key_for(name, salt, create=False)
        try:
            plain = Fernet(key).decrypt(envelope["ciphertext"].encode())
        except InvalidToken as exc:
            raise InboxLinkError(
                "Stored credentials cannot be decrypted.",
                hint="The key changed or the file was modified. Run 'disconnect' then 'connect' again.",
            ) from exc
        return json.loads(plain)

    def save(self, provider, user_id, data):
        name = record_name(provider, validate_user_id(user_id))
        path = self._path(name)
        salt = None
        if path.exists():
            envelope = json.loads(path.read_text(encoding="utf-8"))
            salt = base64.b64decode(envelope["salt"]) if envelope.get("salt") else None
        key, salt = self._key_for(name, salt, create=True)
        token = Fernet(key).encrypt(json.dumps(data).encode()).decode()
        envelope = {
            "version": 1,
            "provider": provider,
            "salt": base64.b64encode(salt).decode() if salt else None,
            "ciphertext": token,
        }
        self._atomic_write(path, json.dumps(envelope))

    def delete(self, provider, user_id):
        name = record_name(provider, validate_user_id(user_id))
        path = self._path(name)
        existed = path.exists()
        if existed:
            path.unlink()
        self._forget_key(name)
        return existed

    def _atomic_write(self, path: Path, text: str) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        try:
            os.chmod(self.directory, 0o700)
        except OSError:  # pragma: no cover - Windows / shared dirs
            pass
        fd, tmp = tempfile.mkstemp(dir=self.directory, prefix=".tmp-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(text)
            try:
                os.chmod(tmp, 0o600)
            except OSError:  # pragma: no cover
                pass
            os.replace(tmp, path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise


class KeyringStore(_EncryptedFileStore):
    """Data key in the OS credential vault, ciphertext on disk."""

    def __init__(self, directory: Path | None = None, keyring_module=None) -> None:
        super().__init__(directory)
        if keyring_module is None:
            try:
                import keyring as keyring_module  # noqa: PLC0415
            except ImportError as exc:  # pragma: no cover
                raise ConfigError(
                    "The 'keyring' package is not installed.",
                    hint="pip install keyring, or set INBOXLINK_STORE=file",
                ) from exc
        self._keyring = keyring_module

    def _key_for(self, name, salt, create):
        try:
            key = self._keyring.get_password(KEYRING_SERVICE, name)
        except Exception as exc:  # backend missing / locked vault
            raise ConfigError(
                f"OS credential vault is not available: {exc}",
                hint="Set INBOXLINK_STORE=file and INBOXLINK_MASTER_KEY to use the encrypted-file backend.",
            ) from exc
        if key is None:
            if not create:
                raise InboxLinkError(
                    "Encryption key for this connection is missing from the OS vault.",
                    hint="Run 'disconnect' then 'connect' again.",
                )
            key = Fernet.generate_key().decode()
            self._keyring.set_password(KEYRING_SERVICE, name, key)
        return key.encode(), b""

    def _forget_key(self, name):
        try:
            self._keyring.delete_password(KEYRING_SERVICE, name)
        except Exception:  # already gone / backend error: file is deleted anyway
            pass


class PassphraseFileStore(_EncryptedFileStore):
    """Data key derived from a master passphrase (scrypt, per-record salt)."""

    def __init__(self, directory: Path | None = None, passphrase: str | None = None) -> None:
        super().__init__(directory)
        passphrase = passphrase or os.environ.get("INBOXLINK_MASTER_KEY")
        if not passphrase or len(passphrase) < 12:
            raise ConfigError(
                "INBOXLINK_MASTER_KEY is missing or shorter than 12 characters.",
                hint="Set a long random passphrase in the environment (never in code).",
            )
        self._passphrase = passphrase.encode()

    def _key_for(self, name, salt, create):
        if salt is None:
            salt = secrets.token_bytes(16)
        kdf = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1)
        return base64.urlsafe_b64encode(kdf.derive(self._passphrase)), salt

    def _forget_key(self, name):
        pass


def get_store(kind: str | None = None) -> CredentialStore:
    """Build the store selected by ``kind`` or ``INBOXLINK_STORE``."""
    kind = (kind or os.environ.get("INBOXLINK_STORE") or "keyring").lower()
    if kind == "keyring":
        return KeyringStore()
    if kind == "file":
        return PassphraseFileStore()
    if kind == "memory":
        return MemoryStore()
    raise ConfigError(f"Unknown store backend: {kind!r}", hint="Use keyring, file or memory.")
