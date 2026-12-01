# Deploying to Azure App Service

App Service runs the app's container for you: no server to maintain, HTTPS included. The **B1** plan (1 CPU, 1.75 GB) was
about **$12.41 a month** in December 2026, so $100 of Azure for Students credit lasts about 8 months. When the credit runs
out, Azure disables the subscription.

GitHub builds and tests the container (`.github/workflows/image.yml`); Azure downloads it from GitHub.

## 1. Build the container

1. Push the code to GitHub. The **Image** workflow starts by itself (**Actions** tab) and takes about 10 minutes. It
   tests sign-in, twin training, Stockfish and surviving a restart before publishing.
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
curl -fsSLO https://raw.githubusercontent.com/GITHUB_NAME/ChessPrint/main/deploy/appservice/create.sh
```

```text
bash create.sh SITE_NAME REGION ghcr.io/github_name/repertoire-coach:latest
```

It shows what it will create and asks first, then asks for a contact for Lichess and a site password. Add a budget
alert under **Cost Management → Budgets** ($15 a month).

## 4. Check it

- `/health` shows `{"ok":true,"backups_ok":true}`.
- Sign in, import a player, wait **6 minutes**, press **Restart** in the portal, and check the player is still there. Do
  this once before relying on it.
- Add it to your iPhone: see `IPHONE.md`.

## Looking after it

- **Data:** the database is on the container's own disk, copied to permanent storage (`/home/repertoire/backups`) every 5
  minutes when something changed and restored at startup. A crash can lose up to 5 minutes. Kept: the newest 5 copies,
  plus one a day for 7 days. Deleting a player removes it from them all.
- **Update:** push to GitHub, wait for the Image workflow, then press **Restart** in the portal.
- **Change the password** (signs everyone out): in `services/api` on your Mac, with the virtual environment active,
  run `python -m app.auth`, type the new password and press Return (it shows on screen). Put the two values it prints
  into the site's **Environment variables**.
- **Logs:** `az webapp log tail -g repertoire -n SITE_NAME`
- **Keep one instance.** Don't scale out: two copies would overwrite each other's data. Azure's own maintenance can
  still overlap two copies briefly; changes made in those moments can be lost.
- **Stop all charges:** delete the `repertoire` resource group. This deletes the data too. Stopping the site alone does
  **not** stop the plan's charge.
- The password is shared: everyone who has it can see and delete every player. No OpenAI key is set, so the coach
  works offline.
