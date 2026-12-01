"""InboxLink - secure, per-user inbox access for Outlook/Microsoft 365, Gmail and iCloud Mail."""

from .errors import (AccountMismatchError, AuthError, ConfigError, ConnectionLostError,
                     InboxLinkError, NotConnectedError, ProviderError)
from .models import ConnectionStatus, MessageSummary
from .store import get_store

__version__ = "1.0.0"

__all__ = [
    "AccountMismatchError", "AuthError", "ConfigError", "ConnectionLostError", "InboxLinkError",
    "NotConnectedError", "ProviderError", "ConnectionStatus", "MessageSummary", "get_store",
]
