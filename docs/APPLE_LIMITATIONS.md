# Apple iCloud Mail – setup and limitations

## What Apple supports (and what it does not)

| | Microsoft 365 | Gmail | **iCloud Mail** |
|---|---|---|---|
| OAuth 2.0 sign-in for third-party mail apps | ✅ | ✅ | ❌ not offered |
| REST API for mail | ✅ Graph | ✅ Gmail API | ❌ none |
| Supported access method | OAuth + API | OAuth + API | **IMAP + app-specific password** |
| Revoke access via API | partly | ✅ | ❌ (user revokes on the website) |
| Verify address via API | ✅ `/me` | ✅ `getProfile` | only via successful IMAP login |

"Sign in with Apple" is an identity service; it does **not** grant access to a user's mailbox.

## Consequences

1. **Users must create an app-specific password themselves.** This requires
   two-factor authentication on the Apple Account. There is no browser
   consent screen that a script could open for them.
2. **The app password is a long-lived secret.** It does not expire on its own,
   so InboxLink stores it encrypted (OS vault or passphrase-encrypted file),
   never in code, logs or plain-text files.
3. **No remote revoke.** `disconnect` deletes InboxLink's copy; the user revokes
   the password at <https://account.apple.com> → *Sign-In and Security →
   App-Specific Passwords*.
4. **Address verification** is implicit: IMAP has no "who am I" call, so a
   successful LOGIN with the address + its app password is the proof.
5. **Changing the main Apple password revokes all app-specific passwords** –
   users then need `reconnect` with a new one.
6. Custom e-mail domains hosted on iCloud+ work; the IMAP login is still done
   with the address and the app-specific password.

## Setup for a user

1. <https://account.apple.com> → sign in → **Sign-In and Security → App-Specific Passwords**.
2. Generate a password, label it e.g. `InboxLink`. It looks like `abcd-efgh-ijkl-mnop`.
3. Run:

```bash
python scripts/icloud_connect.py --user carol connect
# iCloud e-mail address: carol@icloud.com
# App-specific password (input hidden): ****
python scripts/icloud_connect.py --user carol inbox
```

InboxLink refuses anything that does not have the app-password format, so a
user cannot store their main Apple password by mistake.

Server: `imap.mail.me.com`, port `993`, TLS with certificate verification;
the inbox is opened **read-only** (messages are not marked as read).
