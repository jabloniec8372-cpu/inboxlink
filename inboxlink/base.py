"""The provider contract every mail backend implements."""

from __future__ import annotations

import logging
import time
from abc import ABC, abstractmethod
from typing import Callable, TypeVar

from .errors import AccountMismatchError, ConnectionLostError, NotConnectedError
from .models import ConnectionStatus, MessageSummary
from .store import CredentialStore, validate_user_id

log = logging.getLogger("inboxlink")
T = TypeVar("T")


def with_retry(fn: Callable[[], T], attempts: int = 3, base_delay: float = 1.0,
               sleep: Callable[[float], None] | None = None) -> T:
    """Retry only transient network failures, with exponential backoff."""
    sleep = sleep or time.sleep
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except ConnectionLostError as exc:
            if attempt == attempts:
                raise
            delay = base_delay * 2 ** (attempt - 1)
            log.warning("Connection problem (%s). Retry %d/%d in %.0fs", exc.message,
                        attempt, attempts - 1, delay)
            sleep(delay)
    raise AssertionError("unreachable")  # pragma: no cover


class Provider(ABC):
    """One mail provider. Instances are stateless; all state is in the store.

    That is what keeps connections separate per user: every call names the
    ``user_id`` whose credentials it may use, and nothing is cached between
    users in memory.
    """

    name: str = "base"
    display_name: str = "Base"

    def __init__(self, store: CredentialStore) -> None:
        self.store = store

    # ---- lifecycle -------------------------------------------------------
    @abstractmethod
    def connect(self, user_id: str, expected_email: str | None = None) -> str:
        """Run the authorization flow, store credentials, return the e-mail address."""

    @abstractmethod
    def verify(self, user_id: str) -> str:
        """Ask the provider which address the stored credentials belong to."""

    @abstractmethod
    def list_inbox(self, user_id: str, limit: int = 10) -> list[MessageSummary]:
        """Return the newest ``limit`` messages of the inbox (read-only)."""

    def reconnect(self, user_id: str) -> str:
        """Re-authorise the same account (e.g. after a revoked token).

        The old record is only replaced after the new sign-in succeeds and
        matches the same address, so a failed reconnect never loses data.
        """
        record = self._load(user_id)
        return self.connect(user_id, expected_email=record.get("email"))

    def disconnect(self, user_id: str) -> bool:
        """Revoke what can be revoked at the provider, then delete local credentials."""
        validate_user_id(user_id)
        record = self.store.load(self.name, user_id)
        if record is None:
            return False
        try:
            self._revoke(record)
        except Exception as exc:  # local deletion must still happen
            log.warning("Remote revoke failed (%s); local credentials removed anyway.", exc)
        return self.store.delete(self.name, user_id)

    def status(self, user_id: str) -> ConnectionStatus:
        validate_user_id(user_id)
        record = self.store.load(self.name, user_id)
        if record is None:
            return ConnectionStatus(self.name, user_id, connected=False)
        return ConnectionStatus(self.name, user_id, connected=True, email=record.get("email"),
                                details={"connected_at": record.get("connected_at")})

    # ---- helpers for subclasses -----------------------------------------
    def _revoke(self, record: dict) -> None:
        """Provider-side revoke. Default: nothing to revoke remotely."""

    def _load(self, user_id: str) -> dict:
        validate_user_id(user_id)
        record = self.store.load(self.name, user_id)
        if record is None:
            raise NotConnectedError(
                f"No {self.display_name} connection for user '{user_id}'.",
                hint="Run the 'connect' command first.",
            )
        return record

    @staticmethod
    def _check_expected(actual: str, expected: str | None) -> None:
        if expected and actual.strip().lower() != expected.strip().lower():
            raise AccountMismatchError(
                f"Signed in as {actual}, but {expected} was expected.",
                hint="Sign out in the browser and sign in with the expected account.",
            )

    @staticmethod
    def _now() -> str:
        return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
