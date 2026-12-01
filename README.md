# InboxLink

**Secure, per-user inbox access for Microsoft Outlook / Microsoft 365, Google Gmail and Apple iCloud Mail – in Python.**

[![tests](https://github.com/jabloniec8372-cpu/inboxlink/actions/workflows/tests.yml/badge.svg)](https://github.com/jabloniec8372-cpu/inboxlink/actions/workflows/tests.yml)

![InboxLink demo](docs/demo.png)

▶ **Interactive demo (click through every flow, no account needed):**
<https://jabloniec8372-cpu.github.io/inboxlink/>

Three separate scripts, one shared and tested core:

| Script | Provider | Auth method |
|---|---|---|
| `scripts/outlook_connect.py` | Outlook / Microsoft 365 | OAuth 2.0 (MSAL) – device code or browser + PKCE → Microsoft Graph |
| `scripts/gmail_connect.py` | Gmail | OAuth 2.0 installed-app flow (PKCE) → Gmail API |
| `scripts/icloud_connect.py` | iCloud Mail | IMAP over TLS + app-specific password ([why](docs/APPLE_LIMITATIONS.md)) |

## Features

- **User authorization** with each provider's supported method – no passwords in code.
- **Address verification** – asks the provider which account actually connected; `--email` pins the expected account.
- **Inbox access** – newest messages (sender, subject, date, unread flag, preview), read-only, text or `--json`.
- **Separate connections per user** – every `--user` id has its own encrypted record and key.
- **Secure storage** – OS credential vault (Windows / macOS / Linux) or passphrase-encrypted files for servers.
- **Clear error handling** – typed errors with a hint and a stable exit code for each failure class.
- **Reconnect / disconnect** – automatic token refresh, network retry with backoff, safe reconnect, revoke + delete.
- **Tests** – 60+ offline unit tests (CI on Linux and Windows) plus opt-in live connection tests.

## Quick start

```bash
git clone https://github.com/jabloniec8372-cpu/inboxlink.git
cd inboxlink
pip install -r requirements.txt
cp .env.example .env      # fill in provider configuration (see docs)
```

```bash
# Outlook / Microsoft 365
python scripts/outlook_connect.py --user alice connect
python scripts/outlook_connect.py --user alice verify
python scripts/outlook_connect.py --user alice inbox --limit 5

# Gmail
python scripts/gmail_connect.py --user alice connect --email alice@gmail.com
python scripts/gmail_connect.py --user alice inbox --json

# iCloud Mail
python scripts/icloud_connect.py --user bob connect
python scripts/icloud_connect.py --user bob status
python scripts/icloud_connect.py --user bob disconnect
```

Commands (same for all three scripts): `connect`, `verify`, `inbox`, `reconnect`, `disconnect`, `status`.

## Provider configuration

- [Microsoft Outlook / 365 – app registration](docs/SETUP_OUTLOOK.md)
- [Gmail – Google Cloud OAuth client, restricted-scope notes](docs/SETUP_GMAIL.md)
- [iCloud Mail – app-specific password and Apple's limitations](docs/APPLE_LIMITATIONS.md)
- [Security model](docs/SECURITY.md)

## Exit codes

| Code | Meaning | Typical fix |
|---|---|---|
| 0 | OK | |
| 2 | Configuration error (missing client id / secrets file, invalid user id) | see setup docs |
| 3 | User not connected | `connect` |
| 4 | Authorization failed / expired / revoked | `reconnect` |
| 5 | Signed in with a different account than expected | sign in with the right account |
| 6 | Provider error | retry later |
| 7 | Network problem (after 3 retries) | check connection |

## Using it from your own code

```python
from inboxlink.store import get_store
from inboxlink.providers import GmailProvider

gmail = GmailProvider(get_store())
gmail.connect("user-42")                 # opens the browser once
for msg in gmail.list_inbox("user-42", limit=10):
    print(msg.unread, msg.sender, msg.subject)
```

## Tests

```bash
pytest -q                                                   # offline, mocked providers
INBOXLINK_LIVE=1 INBOXLINK_LIVE_USER=alice pytest tests/test_live.py -v   # real accounts
```

## Project layout

```
inboxlink/
  base.py         provider contract, retry, reconnect/disconnect
  store.py        encrypted per-user credential storage
  errors.py       typed errors + exit codes
  cli.py          shared command-line interface
  providers/      outlook.py, gmail.py, icloud.py
scripts/          the three standalone scripts
docs/             setup guides, Apple limitations, security, interactive demo
tests/            unit tests + opt-in live tests
```

License: MIT · Author: Tomasz Dembiński
