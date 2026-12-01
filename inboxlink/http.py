"""Small HTTP helper that maps transport and status errors to InboxLink errors."""

from __future__ import annotations

import requests

from .errors import AuthError, ConnectionLostError, ProviderError

DEFAULT_TIMEOUT = 20


def request_json(session, method: str, url: str, provider: str, **kwargs) -> dict:
    kwargs.setdefault("timeout", DEFAULT_TIMEOUT)
    try:
        resp = session.request(method, url, **kwargs)
    except (requests.ConnectionError, requests.Timeout) as exc:
        raise ConnectionLostError(f"{provider}: network error ({exc.__class__.__name__}).",
                                  hint="Check the internet connection; the call will be retried.") from exc

    if resp.status_code in (401, 403):
        raise AuthError(f"{provider}: access denied (HTTP {resp.status_code}).",
                        hint="The token expired or was revoked. Run 'reconnect'.")
    if resp.status_code == 429 or resp.status_code >= 500:
        raise ConnectionLostError(f"{provider}: service busy or unavailable (HTTP {resp.status_code}).")
    if resp.status_code >= 400:
        raise ProviderError(f"{provider}: request failed (HTTP {resp.status_code}): {resp.text[:200]}")
    if not resp.content:
        return {}
    return resp.json()
