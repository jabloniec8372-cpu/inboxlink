"""Apple iCloud Mail via IMAP + app-specific password.

Apple does not offer OAuth or a REST API for third-party access to iCloud
Mail. The only supported method is IMAP/SMTP with an *app-specific password*
generated at https://account.apple.com (requires two-factor authentication on
the Apple Account). See docs/APPLE_LIMITATIONS.md.

Safety rules enforced here:
  * credentials are typed by the user at runtime (getpass), never hardcoded;
  * the password must look like an Apple app-specific password
    (``xxxx-xxxx-xxxx-xxxx``), which prevents users from pasting their main
    Apple Account password by mistake;
  * TLS with certificate verification, inbox opened read-only.
"""

from __future__ import annotations

import email
import getpass
import imaplib
import re
import socket
import ssl
from email.header import decode_header, make_header

from ..base import Provider, with_retry
from ..errors import AuthError, ConfigError, ConnectionLostError, ProviderError
from ..models import MessageSummary

HOST = "imap.mail.me.com"
PORT = 993
APP_PASSWORD_RE = re.compile(r"^[a-z]{4}-[a-z]{4}-[a-z]{4}-[a-z]{4}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_app_password(raw: str) -> str:
    pw = raw.strip().lower().replace(" ", "")
    if re.fullmatch(r"[a-z]{16}", pw):
        pw = "-".join(pw[i:i + 4] for i in range(0, 16, 4))
    if not APP_PASSWORD_RE.match(pw):
        raise ConfigError(
            "This does not look like an Apple app-specific password.",
            hint="Generate one at https://account.apple.com -> Sign-In and Security -> "
                 "App-Specific Passwords (format xxxx-xxxx-xxxx-xxxx). Never use your main Apple password.",
        )
    return pw


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        return str(make_header(decode_header(value)))
    except Exception:  # malformed encoded-words: show raw text
        return value


class ICloudProvider(Provider):
    name = "icloud"
    display_name = "Apple iCloud Mail"

    def __init__(self, store, imap_factory=None, ask=input, ask_secret=getpass.getpass,
                 timeout: int = 20) -> None:
        super().__init__(store)
        self._imap_factory = imap_factory or self._default_imap
        self.ask = ask
        self.ask_secret = ask_secret
        self.timeout = timeout

    def _default_imap(self):
        return imaplib.IMAP4_SSL(HOST, PORT, ssl_context=ssl.create_default_context(),
                                 timeout=self.timeout)

    def _session(self, address: str, password: str):
        """Open an authenticated IMAP session, mapping errors to InboxLink errors."""
        def attempt():
            try:
                imap = self._imap_factory()
            except (OSError, socket.timeout) as exc:
                raise ConnectionLostError(f"Cannot reach {HOST}:{PORT} ({exc}).") from exc
            try:
                imap.login(address, password)
            except imaplib.IMAP4.error as exc:
                try:
                    imap.logout()
                except Exception:
                    pass
                raise AuthError(
                    "iCloud rejected the login.",
                    hint="Check the address and the app-specific password; it may have been revoked "
                         "at https://account.apple.com. Run 'reconnect' with a new one.",
                ) from exc
            except (OSError, socket.timeout) as exc:
                raise ConnectionLostError(f"Connection to iCloud dropped during login ({exc}).") from exc
            return imap
        return with_retry(attempt)

    # ---- Provider API ----------------------------------------------------
    def connect(self, user_id: str, expected_email: str | None = None) -> str:
        self.status(user_id)  # validates user id
        address = (expected_email or self.ask("iCloud e-mail address: ")).strip()
        if not EMAIL_RE.match(address):
            raise ConfigError(f"Not a valid e-mail address: {address!r}")
        password = normalize_app_password(self.ask_secret("App-specific password (input hidden): "))
        imap = self._session(address, password)
        try:
            imap.logout()
        except Exception:
            pass
        self.store.save(self.name, user_id, {
            "email": address,
            "app_password": password,
            "connected_at": self._now(),
        })
        return address

    def verify(self, user_id: str) -> str:
        record = self._load(user_id)
        imap = self._session(record["email"], record["app_password"])
        try:
            imap.logout()
        except Exception:
            pass
        # IMAP has no "who am I" call; a successful LOGIN with this address
        # and its app password proves the connected address.
        return record["email"]

    def list_inbox(self, user_id: str, limit: int = 10) -> list[MessageSummary]:
        record = self._load(user_id)
        imap = self._session(record["email"], record["app_password"])
        try:
            typ, _ = imap.select("INBOX", readonly=True)
            if typ != "OK":
                raise ProviderError("iCloud: cannot open INBOX.")
            typ, data = imap.uid("SEARCH", None, "ALL")
            if typ != "OK":
                raise ProviderError("iCloud: inbox search failed.")
            uids = data[0].split()[-max(1, min(limit, 100)):]
            out = []
            for uid in reversed(uids):
                typ, parts = imap.uid("FETCH", uid,
                                      "(FLAGS BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE)])")
                if typ != "OK" or not parts or not isinstance(parts[0], tuple):
                    continue
                meta, raw = parts[0]
                msg = email.message_from_bytes(raw)
                flags = imaplib.ParseFlags(meta) if meta else ()
                out.append(MessageSummary(
                    id=uid.decode(),
                    subject=_decode(msg.get("Subject")) or "(no subject)",
                    sender=_decode(msg.get("From")),
                    date=msg.get("Date", ""),
                    unread=b"\\Seen" not in flags,
                ))
            return out
        except (OSError, socket.timeout) as exc:
            raise ConnectionLostError(f"Connection to iCloud dropped ({exc}).") from exc
        finally:
            try:
                imap.logout()
            except Exception:
                pass

    def _revoke(self, record: dict) -> None:
        # Apple has no API to revoke an app-specific password. The user revokes
        # it at https://account.apple.com; we delete our encrypted copy.
        return None
