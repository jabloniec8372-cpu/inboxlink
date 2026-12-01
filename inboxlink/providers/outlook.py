"""Microsoft Outlook / Microsoft 365 via MSAL + Microsoft Graph.

Auth: OAuth 2.0 public client (no client secret on the user's machine).
  * ``device`` flow (default): the script prints a short code, the user opens
    https://microsoft.com/devicelogin on any device and signs in. Works over
    SSH, on servers and in terminals without a browser.
  * ``browser`` flow: authorization code + PKCE with a localhost redirect.

Scopes: ``User.Read`` (to verify the address) and ``Mail.Read`` (read-only
inbox). MSAL adds ``offline_access`` so a refresh token is issued; the whole
MSAL token cache is stored encrypted per user.
"""

from __future__ import annotations

import os

import requests

from ..base import Provider, with_retry
from ..errors import AuthError, ConfigError
from ..http import request_json
from ..models import MessageSummary

GRAPH = "https://graph.microsoft.com/v1.0"
SCOPES = ["User.Read", "Mail.Read"]


class OutlookProvider(Provider):
    name = "outlook"
    display_name = "Microsoft Outlook / 365"

    def __init__(self, store, client_id: str | None = None, tenant: str | None = None,
                 flow: str = "device", msal_module=None, session=None, prompt=print) -> None:
        super().__init__(store)
        self.client_id = client_id or os.environ.get("INBOXLINK_MS_CLIENT_ID")
        self.tenant = tenant or os.environ.get("INBOXLINK_MS_TENANT", "common")
        self.flow = flow
        self._msal = msal_module
        self.session = session or requests.Session()
        self.prompt = prompt

    # ---- MSAL plumbing ---------------------------------------------------
    def _msal_mod(self):
        if self._msal is None:
            import msal  # noqa: PLC0415
            self._msal = msal
        return self._msal

    def _app(self, cache_blob: str | None):
        if not self.client_id:
            raise ConfigError(
                "Microsoft client id is not configured.",
                hint="Register an app in Microsoft Entra ID and set INBOXLINK_MS_CLIENT_ID (see docs/SETUP_OUTLOOK.md).",
            )
        msal = self._msal_mod()
        cache = msal.SerializableTokenCache()
        if cache_blob:
            cache.deserialize(cache_blob)
        app = msal.PublicClientApplication(
            self.client_id,
            authority=f"https://login.microsoftonline.com/{self.tenant}",
            token_cache=cache,
        )
        return app, cache

    def _token(self, user_id: str) -> str:
        """Silent token acquisition (uses/refreshes the stored refresh token)."""
        record = self._load(user_id)
        app, cache = self._app(record["token_cache"])
        accounts = app.get_accounts(username=record.get("username"))
        result = app.acquire_token_silent(SCOPES, account=accounts[0]) if accounts else None
        if not result or "access_token" not in result:
            raise AuthError(
                "Microsoft session expired or was revoked.",
                hint="Run 'reconnect' to sign in again.",
            )
        if cache.has_state_changed:
            record["token_cache"] = cache.serialize()
            self.store.save(self.name, user_id, record)
        return result["access_token"]

    def _graph(self, token: str, path: str, **params) -> dict:
        return with_retry(lambda: request_json(
            self.session, "GET", f"{GRAPH}{path}", self.display_name,
            headers={"Authorization": f"Bearer {token}"}, params=params or None))

    # ---- Provider API ----------------------------------------------------
    def connect(self, user_id: str, expected_email: str | None = None) -> str:
        self.status(user_id)  # validates user id
        app, cache = self._app(None)
        if self.flow == "browser":
            result = app.acquire_token_interactive(SCOPES, login_hint=expected_email,
                                                   prompt="select_account")
        else:
            flow = app.initiate_device_flow(scopes=SCOPES)
            if "user_code" not in flow:
                raise AuthError(f"Could not start device sign-in: {flow.get('error_description', flow)}")
            self.prompt(flow["message"])
            result = app.acquire_token_by_device_flow(flow)

        if "access_token" not in result:
            raise AuthError(
                f"Microsoft sign-in failed: {result.get('error_description') or result.get('error', 'unknown error')}",
                hint="Try again; check that the app registration allows public client flows.",
            )
        email = self._address_from_me(self._graph(result["access_token"], "/me",
                                                  **{"$select": "mail,userPrincipalName"}))
        self._check_expected(email, expected_email)
        claims = result.get("id_token_claims") or {}
        self.store.save(self.name, user_id, {
            "email": email,
            "username": claims.get("preferred_username") or email,
            "token_cache": cache.serialize(),
            "connected_at": self._now(),
        })
        return email

    def verify(self, user_id: str) -> str:
        token = self._token(user_id)
        email = self._address_from_me(self._graph(token, "/me", **{"$select": "mail,userPrincipalName"}))
        record = self._load(user_id)
        self._check_expected(email, record.get("email"))
        return email

    def list_inbox(self, user_id: str, limit: int = 10) -> list[MessageSummary]:
        token = self._token(user_id)
        data = self._graph(token, "/me/mailFolders/inbox/messages", **{
            "$top": str(max(1, min(limit, 100))),
            "$select": "id,subject,from,receivedDateTime,isRead,bodyPreview",
            "$orderby": "receivedDateTime desc",
        })
        out = []
        for m in data.get("value", []):
            sender = (m.get("from") or {}).get("emailAddress") or {}
            out.append(MessageSummary(
                id=m["id"],
                subject=m.get("subject") or "(no subject)",
                sender=f"{sender.get('name', '')} <{sender.get('address', '')}>".strip(),
                date=m.get("receivedDateTime", ""),
                unread=not m.get("isRead", True),
                snippet=(m.get("bodyPreview") or "")[:140],
            ))
        return out

    def _revoke(self, record: dict) -> None:
        # Public clients cannot revoke a refresh token through an API call.
        # We remove every account from the cache (done by deleting the record);
        # the user can withdraw consent at https://myapps.microsoft.com or
        # https://account.live.com/consent/Manage (personal accounts).
        return None

    @staticmethod
    def _address_from_me(me: dict) -> str:
        email = me.get("mail") or me.get("userPrincipalName")
        if not email:
            raise AuthError("Microsoft Graph did not return an e-mail address for this account.")
        return email
