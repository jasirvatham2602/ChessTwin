# Deploying to an Azure virtual machine

One small Linux machine runs the app, its SQLite database and HTTPS, behind a shared password. At list prices in
East US 2 (30 November 2026) the machine, disk and address come to about $12.91 a month; about $6.05 if your
subscription includes free hours for this size. When Azure for Students credit runs out, the subscription is disabled.

## 1. Create the machine (Azure portal)

First check that **Subscriptions** says *Azure for Students* (Pay-As-You-Go charges you for real), and add a budget
alert in **Cost Management**.

**Virtual machines → Create**:

| Setting | Value |
| --- | --- |
| Resource group | new: `repertoire` (deleting this group later removes everything) |
| Region | one that offers the size below |
| Image | Ubuntu Server 24.04 LTS, x64 |
| Size | **B2ats v2** (2 CPUs, 1 GB, AMD). Not B2**pt**s: that is Arm |
| Authentication | SSH public key; user `azureuser`; generate a new key pair |
| Inbound ports | allow SSH (22), HTTP (80), HTTPS (443) |
| OS disk | Standard SSD, 32 GB or the smallest offered |
| Advanced → Custom data | paste all of `deploy/azure/cloud-init.yaml` |

Download the private key when asked. Review the price, then create. Afterwards:

- **Limit SSH:** machine → **Network settings** → the SSH rule → Source: **My IP address**. Update it when your network changes.
- **Address:** open the machine's public IP → **Configuration** → static, and set a **DNS name label**. Your site is then
  `LABEL.REGION.cloudapp.azure.com`.

## 2. Deploy (first time and every update)

Wait about 5 minutes for the machine to prepare itself. On your Mac, in the project folder:

```bash
chmod 600 ~/Downloads/YOUR_KEY.pem
```

```bash
sh deploy/azure/deploy.sh azureuser@LABEL.REGION.cloudapp.azure.com ~/Downloads/YOUR_KEY.pem
```

The first time, it asks for the site address, a password for the site, and a contact for Lichess. The contact is
sent to Lichess and Chess.com with each import. The first build takes several minutes on this machine.

## 3. Check it

- `https://YOUR-SITE/health` shows `{"ok":true,"backups_ok":true}`. The certificate can take a minute.
- The site asks for the password, then works. To add it to an iPhone, see `IPHONE.md`.
- Once: import a player, restart the machine in the portal, and check the player is still there.

## Looking after it

- **Data** is in `/opt/repertoire/data` on the machine. Hourly snapshots (when something changed) go to
  `/opt/repertoire/backups`: the newest 5, plus one a day for 7 days. They are on the **same disk**, so they help with a
  damaged database, not a lost disk. Deleting a player also removes that player from the snapshots.
- **Copy the backups to your Mac** now and then (the copy keeps players you delete later):
  `scp -i KEY -r azureuser@HOST:/opt/repertoire/backups ./repertoire-backups`
- **Change the password** (signs everyone out): on the server, `sudo sh ~/repertoire-release/setup.sh`.
- **Logs:** `cd ~/repertoire-release && sudo docker compose logs --tail 100 app`
- **Restore an older snapshot:** stop the app, move `chessapp.db*` out of the data folder, remove the newer snapshots you
  don't want, and start the app; it restores the newest one left.
- **Stopping charges:** "Stopped (deallocated)" stops machine charges, not disk and address charges. Delete the
  resource group to stop everything; this deletes the data too.
- The password is shared: everyone who has it can see and delete every player. The native app in Expo Go can't sign in
  to this server; use the home screen app (`IPHONE.md`).
- No OpenAI key is set, so the coach runs in offline mode.
