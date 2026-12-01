"""Command-line interface shared by the three provider scripts.

    python scripts/gmail_connect.py   --user alice connect
    python scripts/outlook_connect.py --user bob   inbox --limit 5
    python scripts/icloud_connect.py  --user carol disconnect

or, after ``pip install .``:  ``inboxlink gmail --user alice status``
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .errors import InboxLinkError
from .providers import PROVIDERS
from .store import get_store


def build_parser(provider_name: str | None) -> argparse.ArgumentParser:
    prog = f"{provider_name}_connect" if provider_name else "inboxlink"
    p = argparse.ArgumentParser(prog=prog, description="Secure per-user inbox access.")
    if provider_name is None:
        p.add_argument("provider", choices=sorted(PROVIDERS))
    p.add_argument("--user", required=True,
                   help="Your application's user id. Each user id has its own, separate connection.")
    p.add_argument("--store", choices=["keyring", "file"], default=None,
                   help="Credential backend (default: INBOXLINK_STORE or keyring).")
    p.add_argument("-v", "--verbose", action="store_true")

    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("connect", help="Authorize and store credentials for this user.")
    c.add_argument("--email", help="Expected address; sign-in with another account is rejected.")
    if provider_name in (None, "outlook"):
        c.add_argument("--flow", choices=["device", "browser"], default="device",
                       help="Outlook only: device code (default) or browser sign-in.")
    if provider_name in (None, "gmail"):
        c.add_argument("--no-browser", action="store_true",
                       help="Gmail only: print the sign-in URL instead of opening a browser.")
    sub.add_parser("verify", help="Confirm which address the stored connection belongs to.")
    i = sub.add_parser("inbox", help="List the newest inbox messages (read-only).")
    i.add_argument("--limit", type=int, default=10)
    i.add_argument("--json", action="store_true", help="Machine-readable output.")
    sub.add_parser("reconnect", help="Sign in again (same account) and replace stored credentials.")
    sub.add_parser("disconnect", help="Revoke (where possible) and delete stored credentials.")
    sub.add_parser("status", help="Show whether this user is connected.")
    return p


def make_provider(name: str, args, store):
    cls = PROVIDERS[name]
    if name == "outlook":
        return cls(store, flow=getattr(args, "flow", "device") or "device")
    if name == "gmail":
        return cls(store, open_browser=not getattr(args, "no_browser", False))
    return cls(store)


def run(provider, args, out=print) -> int:
    cmd = args.command
    if cmd == "connect":
        email = provider.connect(args.user, expected_email=args.email)
        out(f"Connected {provider.display_name} for user '{args.user}': {email}")
    elif cmd == "verify":
        out(f"Verified: user '{args.user}' is connected as {provider.verify(args.user)}")
    elif cmd == "inbox":
        msgs = provider.list_inbox(args.user, limit=args.limit)
        if args.json:
            out(json.dumps([m.to_dict() for m in msgs], ensure_ascii=False, indent=2))
        elif not msgs:
            out("Inbox is empty.")
        else:
            for m in msgs:
                flag = "*" if m.unread else " "
                out(f"{flag} {m.date[:25]:<25}  {m.sender[:32]:<32}  {m.subject}")
    elif cmd == "reconnect":
        out(f"Reconnected {provider.display_name} for user '{args.user}': {provider.reconnect(args.user)}")
    elif cmd == "disconnect":
        removed = provider.disconnect(args.user)
        out(f"Disconnected user '{args.user}' from {provider.display_name}."
            if removed else f"User '{args.user}' had no {provider.display_name} connection.")
    elif cmd == "status":
        st = provider.status(args.user)
        out(f"{provider.display_name} / '{args.user}': "
            + (f"connected as {st.email} (since {st.details.get('connected_at')})" if st.connected
               else "not connected"))
    return 0


def main(provider_name: str | None = None, argv=None) -> int:
    args = build_parser(provider_name).parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.WARNING,
                        format="%(levelname)s %(message)s")
    name = provider_name or args.provider
    try:
        provider = make_provider(name, args, get_store(args.store))
        return run(provider, args)
    except InboxLinkError as exc:
        print(f"ERROR: {exc.message}", file=sys.stderr)
        if exc.hint:
            print(f"  -> {exc.hint}", file=sys.stderr)
        return exc.exit_code
    except KeyboardInterrupt:
        print("\nCancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
