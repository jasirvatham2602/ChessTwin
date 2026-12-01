# Deploying to Hugging Face Spaces

One Docker Space serves the web app and the API. It needs a PRO, Team or Enterprise plan. The Space's disk is wiped
whenever it restarts, so the database is copied to a private storage bucket every 5 minutes (when something changed)
and restored at startup. A crash can lose up to the last 5 minutes.

## Set up once

1. **Create a storage bucket** on huggingface.co, set to **private**.
2. **Create a Space**: SDK **Docker**, blank template, hardware **CPU Basic**. Choose **private** unless you want the public to use it.
3. **Attach the bucket** in the Space's settings, mounted at `/data`, read-write.
4. In the Space's settings, add the variable `CHESSAPP_USER_AGENT`: something like `RepertoireCoach (contact: ...)`. Lichess asks API clients to identify themselves.
5. Leave `OPENAI_API_KEY` unset for a public Space: anyone could spend your credit. To use it, add it as a **secret** and set a spending cap at OpenAI.

## Upload (first time and every update)

```bash
sh deploy/huggingface/build.sh
```

```bash
hf auth login
```

```bash
hf upload YOUR_NAME/YOUR_SPACE build/huggingface . --repo-type space --delete "*"
```

`--delete "*"` removes files from the Space that are no longer in the app. Hugging Face then builds the image.

## Check it

- `https://YOUR_NAME-YOUR_SPACE.hf.space/health` should show `{"ok":true,"backups_ok":true}`. (The embed address is in the Space's menu.)
- Import a player, wait 5 minutes, use **Restart this Space**, and check the player is still there. Do this once before relying on it.
- If `backups_ok` is `false`, the Space's log says why.
- If the Space stops with "Backup storage /data isn't there", the bucket isn't attached at `/data`.

## Good to know

- The newest 5 snapshots are kept, plus one a day for 7 days. Deleting a player replaces them all with one new snapshot,
  so nothing of that player remains in the backups, and the deletion can't be undone.
- Updating while a job is running interrupts it; the app then shows it as interrupted. Changes made in the moments
  while the old and new containers swap can be lost.
- Only run one copy of the Space against a bucket.
