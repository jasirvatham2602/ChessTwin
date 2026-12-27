# Deploying to Azure App Service

App Service runs the app's container for you: no server to maintain, HTTPS included. The **B1** plan (1 CPU, 1.75 GB) was
about **$12.41 a month** in December 2026, so $100 of Azure for Students credit lasts about 8 months. When the credit runs
out, Azure disables the subscription.

GitHub builds and tests the container (`.github/workflows/image.yml`); Azure downloads it from GitHub.

## 1. Build the container

1. Push the code to GitHub. The **Image** workflow starts by itself (**Actions** tab) and takes about 10 minutes. It
   tests accounts, twin training, Stockfish and surviving a restart before publishing.
2. Make the image downloadable: your GitHub profile → **Packages → repertoire-coach → Package settings → Change
   visibility → Public**. It contains the same code as the public repository, and no passwords or data.

## 2. Find an allowed region

In Azure Cloud Shell (Bash), first switch to your own subscription; Cloud Shell can start in your university's:

```text
az account set --subscription "Azure for Students"
```

Student subscriptions can often use only some regions:

```text
az policy assignment list --disable-scope-strict-match --query "[].{name:displayName, parameters:parameters}" -o json
```

Use a region from the list it shows. If it prints `[]`, try `eastus2`.

## 3. Create the site (starts using credit)

In Cloud Shell, with your own site name (part of its address), region and GitHub name in lowercase:

```text
curl -fsSLO https://raw.githubusercontent.com/GITHUB_NAME/ChessTwin/main/deploy/appservice/create.sh
```

```text
bash create.sh SITE_NAME REGION ghcr.io/github_name/repertoire-coach:latest
```

It shows what it will create and asks first, then asks for a contact for Lichess and a site password (used only for invite-only mode). Add a budget
alert under **Cost Management → Budgets** ($15 a month).

## 4. Check it

- `/health` shows `{"ok":true,"backups_ok":true}`.
- Sign in, import a player, wait **2 minutes**, press **Restart** in the portal, and check the player is still there. Do
  this once before relying on it.
- Add it to your iPhone: see `IPHONE.md`.

## Looking after it

- **Data:** the database is on the container's own disk, copied to permanent storage (`/home/repertoire/backups`) every
  minute when something changed and restored at startup. A crash can lose up to a minute. Kept: the newest 5 copies,
  plus one a day for 7 days. Deleting a player removes it from them all.
- **Update:** push to GitHub, wait for the Image workflow, then press **Restart** in the portal.
- **Accounts:** anyone can sign up (at most 60 a day and 500 in all: `CHESSAPP_MAX_SIGN_UPS_PER_DAY`,
  `CHESSAPP_MAX_ACCOUNTS`), and each account's players, drills, twins and chats are private to it. Everyone shares one CPU, so
  imports and analyses are limited to 3 at a time (`CHESSAPP_MAX_RUNNING_JOBS`).
- **How many people use it:** set `CHESSAPP_OWNER` to your username and restart; **People and numbers** then appears on your Account
  page (`/stats`): totals, and a list of accounts with what each of them uses. To leave out test accounts, list their usernames in `CHESSAPP_STATS_IGNORE`, with commas.
  Share the site as `/?from=reddit` to count its visitors separately (the known names are in `app/services/usage.py`).
- **Players from before accounts:** sign in, open **Account**, and enter the old site password to move them to your account.
- **Invite-only instead:** set `CHESSAPP_INVITE_ONLY=1`; the site password (`CHESSAPP_SITE_PASSWORD_HASH`) is then the invite code. To
  change it, in `services/api` on your Mac with the virtual environment active, run `python -m app.auth`, type the new
  code and press Return (it shows on screen), and put only the `CHESSAPP_SITE_PASSWORD_HASH` value into the site's settings.
- **Forgotten passwords:** people use their recovery code, or Google if they linked it. Without either, the account can't be opened.
- **Logs:** `az webapp log tail -g repertoire -n SITE_NAME`
- **Keep one instance.** Don't scale out: two copies would overwrite each other's data. Azure's own maintenance can
  still overlap two copies briefly; changes made in those moments can be lost.
- **Stop all charges:** delete the `repertoire` resource group. This deletes the data too. Stopping the site alone does
  **not** stop the plan's charge.
- No OpenAI key is set, so the coach works offline. If you add one, each account gets 50 questions a day and everyone together
  300 (`CHESSAPP_CHAT_DAILY_LIMIT`, `CHESSAPP_CHAT_DAILY_LIMIT_TOTAL`; counts restart with the server). Set a spending cap at
  OpenAI too.

## Google sign-in (optional)

1. In the [Google Cloud console](https://console.cloud.google.com/), make a project, then **Google Auth Platform**: app name,
   support email, audience **External**. The app asks only for `openid` and `profile`. Press **Publish app**, or only test users can sign in.
2. **Clients → Create client → Web application**. Authorized redirect URI, exactly:
   `https://YOUR-SITE/auth/google/callback`
3. In Azure Cloud Shell, run this and paste the client ID and secret when asked (the secret doesn't show):

   ```text
   curl -fsSLO https://raw.githubusercontent.com/GITHUB_NAME/ChessTwin/main/deploy/appservice/google.sh
   ```

   ```text
   bash google.sh SITE_NAME
   ```

To add Google to an account with a password, use **Account → Link Google**.
