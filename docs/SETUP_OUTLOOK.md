# Microsoft Outlook / Microsoft 365 – provider configuration

InboxLink uses **MSAL** (Microsoft Authentication Library) and **Microsoft Graph**.
The app is a *public client*: no client secret is stored on users' machines.

## 1. Register the app (one time, ~5 minutes)

1. Open <https://entra.microsoft.com> → **Applications → App registrations → New registration**.
2. Name: e.g. `InboxLink`.
3. **Supported account types** – choose one:
   - *Accounts in any organizational directory and personal Microsoft accounts* – work/school **and** outlook.com / hotmail.com (use tenant `common`).
   - *Accounts in this organizational directory only* – only your company (use your tenant id).
4. **Redirect URI**: platform **Public client/native (mobile & desktop)**, value `http://localhost`
   (needed only for `--flow browser`).
5. Click **Register** and copy the **Application (client) ID**.
6. **Authentication** → *Advanced settings* → **Allow public client flows = Yes** (required for the device-code flow) → Save.
7. **API permissions** → *Add a permission* → Microsoft Graph → **Delegated** → add `User.Read` and `Mail.Read`.
   Some organisations require an admin to grant consent; if users see *"Need admin approval"*, an admin clicks **Grant admin consent**.

## 2. Configure InboxLink

```bash
export INBOXLINK_MS_CLIENT_ID=<application-client-id>
export INBOXLINK_MS_TENANT=common        # or your tenant id / domain
```

## 3. Connect a user

```bash
python scripts/outlook_connect.py --user alice connect            # device code (default)
python scripts/outlook_connect.py --user alice connect --flow browser
python scripts/outlook_connect.py --user alice verify
python scripts/outlook_connect.py --user alice inbox --limit 5
```

The device-code flow prints a short code; the user opens <https://microsoft.com/devicelogin>
on any device and signs in. This works on servers and over SSH.

## Notes

- Scopes: `User.Read` (verify the address via `/me`) and `Mail.Read` (read-only).
  `offline_access` is added by MSAL so tokens refresh silently.
- **Disconnect**: Microsoft offers no API for a public client to revoke a refresh
  token. InboxLink deletes the encrypted token cache; users can additionally
  remove the app's consent at <https://myapps.microsoft.com> (work) or
  <https://account.live.com/consent/Manage> (personal).
- Basic authentication (username + password over IMAP) is disabled by Microsoft
  for Exchange Online, which is why OAuth is the only supported method.
