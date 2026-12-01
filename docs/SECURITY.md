# Security model

- **No hardcoded credentials.** Configuration (client ids, path to the Google client
  file) comes from environment variables; user secrets come from the sign-in flow
  or are typed at runtime with hidden input.
- **Per-user isolation.** Every `(provider, user id)` pair has its own encrypted
  record and its own key. Provider objects keep no state between calls, so one
  user's tokens are never used for another user.
- **Encryption at rest.** Fernet (AES-128-CBC + HMAC-SHA256).
  - `keyring` backend: random key per record in the OS vault (Windows Credential
    Manager / macOS Keychain / Secret Service), ciphertext in a file.
  - `file` backend: key derived with scrypt (n=2^15) from `INBOXLINK_MASTER_KEY`
    with a random salt per record.
- **Files** are written atomically with `0600` permissions; file names are hashes,
  so addresses do not appear in directory listings.
- **Least privilege.** Read-only scopes (`Mail.Read`, `gmail.readonly`); iCloud
  inbox opened with `EXAMINE` (read-only).
- **Account pinning.** `connect --email` and `reconnect` reject a sign-in with a
  different account than expected.
- **Safe reconnect.** Old credentials are replaced only after the new sign-in
  succeeded.
- **Disconnect** revokes remotely where the provider allows it (Google) and always
  deletes local data, even if the remote call fails.
- Tokens and passwords are never printed or logged.
