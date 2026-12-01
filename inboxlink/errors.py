"""Error types shared by all providers.

Every error carries a short, human-readable message plus an optional ``hint``
telling the user what to do next. The CLI prints both and exits with a
provider-independent exit code, so scripts calling InboxLink can react to
failures without parsing text.
"""

from __future__ import annotations


class InboxLinkError(Exception):
    """Base class for all InboxLink errors."""

    exit_code = 1

    def __init__(self, message: str, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message if not self.hint else f"{self.message}\n  -> {self.hint}"


class ConfigError(InboxLinkError):
    """Missing or invalid provider configuration (client id, secrets file...)."""

    exit_code = 2


class NotConnectedError(InboxLinkError):
    """The user has no stored connection for this provider."""

    exit_code = 3


class AuthError(InboxLinkError):
    """Authorization failed, was cancelled, expired or was revoked."""

    exit_code = 4


class AccountMismatchError(AuthError):
    """The account that signed in is not the address the caller expected."""

    exit_code = 5


class ProviderError(InboxLinkError):
    """The provider answered with an unexpected error (HTTP 5xx, IMAP NO...)."""

    exit_code = 6


class ConnectionLostError(ProviderError):
    """Network problem or timeout. Usually worth a retry / reconnect."""

    exit_code = 7
