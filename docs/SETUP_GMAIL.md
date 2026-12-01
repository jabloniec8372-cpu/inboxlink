# Google Gmail – provider configuration

InboxLink uses **OAuth 2.0 for installed apps** (browser sign-in, PKCE, localhost
redirect) and the **Gmail REST API**. Only one scope is requested:
`https://www.googleapis.com/auth/gmail.readonly`.

## 1. Google Cloud project (one time, ~10 minutes)

1. <https://console.cloud.google.com> → create/select a project.
2. **APIs & Services → Library** → enable **Gmail API**.
3. **Google Auth Platform → Branding / Audience** (formerly *OAuth consent screen*):
   - User type **External** (or *Internal* for a Google Workspace organisation).
   - While in **Testing**, add every account that will connect under **Test users** (max. 100).
4. **Data access** → add scope `.../auth/gmail.readonly`.
5. **Clients → Create client** → type **Desktop app** → download the JSON file.
   Keep it outside the repository (it is git-ignored by default).

## 2. Configure InboxLink

```bash
export INBOXLINK_GOOGLE_CLIENT_SECRETS=/secure/path/client_secret.json
```

## 3. Connect a user

```bash
python scripts/gmail_connect.py --user alice connect --email alice@gmail.com
python scripts/gmail_connect.py --user alice connect --no-browser   # prints the URL
python scripts/gmail_connect.py --user alice verify
python scripts/gmail_connect.py --user alice inbox --json
```

## Important: restricted scope

`gmail.readonly` is a **restricted** scope. What that means in practice:

| Situation | What Google requires |
|---|---|
| Your own accounts / a team, app in **Testing** | Nothing extra – but only listed test users can connect and **refresh tokens expire after 7 days** (users must reconnect weekly). |
| Google Workspace org, app type **Internal** | No verification; only users of that organisation. |
| Public app for any Gmail user (**In production**) | OAuth app verification; for restricted scopes typically also an annual **CASA security assessment**, depending on how mail data is handled and stored. |

InboxLink detects a refused refresh and tells the user to run `reconnect`.

**Disconnect** calls Google's revoke endpoint and deletes the local record.
Users can also remove access at <https://myaccount.google.com/permissions>.
