"""Provider-independent data models."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class MessageSummary:
    """One inbox message, reduced to what every provider can deliver."""

    id: str
    subject: str
    sender: str
    date: str
    unread: bool
    snippet: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class ConnectionStatus:
    """What we know about one user's connection to one provider."""

    provider: str
    user_id: str
    connected: bool
    email: str | None = None
    details: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)
