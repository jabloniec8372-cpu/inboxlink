"""Google Gmail via OAuth 2.0 (installed-app flow) + Gmail REST API.

Auth: the user signs in in the browser; the script receives the code on a
temporary localhost port (PKCE is handled by google-auth-oauthlib). Only the
``gmail.readonly`` scope is requested - it is enough to read the inbox and to
verify the address through ``users.getProfile``.

Note: ``gmail.readonly`` is a *restricted* scope. See docs/SETUP_GMAIL.md for
what that means for testing vs. production (test users, 7-day refresh tokens
in "Testing" mode, Google verification / CASA assessment for public apps).
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import requests

from ..base import Provider, with_retry
from ..errors import AuthError, ConfigError
from ..http import request_json
from ..models import MessageSummary

API = "https://gmail.googleapis.com/gmail/v1/users/me"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]


class GmailProvider(Provider):
    name = "gmail"
    display_name = "Google Gmail"

    def __init__(self, store, client_secrets: str | None = None, open_browser: bool = True,
                 flow_factory=None, credentials_cls=None, refresh_request=None, session=None) -> None:
        super().__init__(store)
        self.client_secrets = client_secrets or os.environ.get("INBOXLINK_GOOGLE_CLIENT_SECRETS")
        self.open_browser = open_browser
        self._flow_factory = flow_factory
        self._credentials_cls = credentials_cls
        self._refresh_request = refresh_request
        self.session = session or requests.Session()

    # ---- google-auth plumbing -------------------------------------------
    def _flow(self):
        if not self.client_secrets or not Path(self.client_secrets).is_file():
            raise ConfigError(
                "Google OAuth client file not found.",
                hint="Create a 'Desktop app' OAuth client in Google Cloud Console and point "
                     "INBOXLINK_GOOGLE_CLIENT_SECRETS to the downloaded JSON (see docs/SETUP_GMAIL.md).",
            )
        if self._flow_factory:
            return self._flow_factory(self.client_secrets, SCOPES)
        from google_auth_oauthlib.flow import InstalledAppFlow  # noqa: PLC0415
        return InstalledAppFlow.from_client_secrets_file(self.client_secrets, SCOPES)

    def _creds_cls(self):
        if self._credentials_cls is None:
            from google.oauth2.credentials import Credentials  # noqa: PLC0415
            self._credentials_cls = Credentials
        return self._credentials_cls

    def _request(self):
        if self._refresh_request is None:
            from google.auth.transport.requests import Request  # noqa: PLC0415
            self._refresh_request = Request()
        return self._refresh_request

    def _token(self, user_id: str) -> str:
        record = self._load(user_id)
        creds = self._creds_cls().from_authorized_user_info(json.loads(record["credentials"]), SCOPES)
        if not creds.valid:
            if not creds.refresh_token:
                raise AuthError("Google session has no refresh token.", hint="Run 'reconnect'.")
            try:
                creds.refresh(self._request())
            except Exception as exc:  # google.auth.exceptions.RefreshError and transport errors
                raise AuthError(
                    f"Google refused to refresh the session ({exc.__class__.__name__}).",
                    hint="Access was revoked or expired (apps in 'Testing' mode expire after 7 days). Run 'reconnect'.",
                ) from exc
            record["credentials"] = creds.to_json()
            self.store.save(self.name, user_id, record)
        return creds.token

    def _get(self, token: str, path: str, params=None) -> dict:
        return with_retry(lambda: request_json(
            self.session, "GET", f"{API}{path}", self.display_name,
            headers={"Authorization": f"Bearer {token}"}, params=params))

    # ---- Provider API ----------------------------------------------------
    def connect(self, user_id: str, expected_email: str | None = None) -> str:
        self.status(user_id)  # validates user id
        flow = self._flow()
        kwargs = {"port": 0, "open_browser": self.open_browser,
                  "authorization_prompt_message": "Open this URL to authorize Gmail access:\n{url}"}
        if expected_email:
            kwargs["login_hint"] = expected_email
        try:
            creds = flow.run_local_server(**kwargs)
        except Exception as exc:
            raise AuthError(f"Google sign-in did not complete ({exc}).", hint="Run 'connect' again.") from exc
        if not getattr(creds, "refresh_token", None):
            raise AuthError("Google did not return a refresh token.",
                            hint="Remove the app at https://myaccount.google.com/permissions and connect again.")
        email = self._get(creds.token, "/profile")["emailAddress"]
        self._check_expected(email, expected_email)
        self.store.save(self.name, user_id, {
            "email": email,
            "credentials": creds.to_json(),
            "connected_at": self._now(),
        })
        return email

    def verify(self, user_id: str) -> str:
        token = self._token(user_id)
        email = self._get(token, "/profile")["emailAddress"]
        self._check_expected(email, self._load(user_id).get("email"))
        return email

    def list_inbox(self, user_id: str, limit: int = 10) -> list[MessageSummary]:
        token = self._token(user_id)
        listing = self._get(token, "/messages", {"labelIds": "INBOX",
                                                 "maxResults": max(1, min(limit, 100))})
        out = []
        for ref in listing.get("messages", []):
            m = self._get(token, f"/messages/{ref['id']}", [
                ("format", "metadata"), ("metadataHeaders", "From"),
                ("metadataHeaders", "Subject"), ("metadataHeaders", "Date"),
            ])
            headers = {h["name"].lower(): h["value"] for h in m.get("payload", {}).get("headers", [])}
            out.append(MessageSummary(
                id=m["id"],
                subject=headers.get("subject") or "(no subject)",
                sender=headers.get("from", ""),
                date=headers.get("date", ""),
                unread="UNREAD" in m.get("labelIds", []),
                snippet=(m.get("snippet") or "")[:140],
            ))
        return out

    def _revoke(self, record: dict) -> None:
        info = json.loads(record["credentials"])
        token = info.get("refresh_token") or info.get("token")
        if token:
            # 200 = revoked, 400 = already invalid; both are fine for us.
            self.session.post(REVOKE_URL, params={"token": token}, timeout=15,
                              headers={"Content-Type": "application/x-www-form-urlencoded"})
