# Release checklist

Everything in the repo is ready for these steps; they need your accounts, so they can't be automated from here.

## 1. Deploy the API and web app (Render, free tier to start)

1. Push the repo to GitHub. CI in `.github/workflows/ci.yml` runs the API, ML and app checks on every push. If that file is missing from your copy, run `mkdir -p .github/workflows && cp docs/github-ci.yml .github/workflows/ci.yml` first.
2. In Render: **New → Blueprint**, pick the repo. `render.yaml` creates the API (Docker image with Stockfish), a Postgres database and the static web app.
3. In the API service's environment, set `OPENAI_API_KEY` (optional) and change `CHESSAPP_USER_AGENT` to include your contact email (Lichess and Chess.com ask API clients to identify themselves).
4. If the API's URL differs from `https://repertoire-coach-api.onrender.com`, update it in `render.yaml` (web build) and `apps/mobile/eas.json`.
5. Check `https://<api>/health` and `/docs`, then open the web app and tap **Try demo data**.

Free Render services sleep when idle; the first request after a pause takes about a minute.

## 2. Phone builds (Expo EAS)

```bash
npm install -g eas-cli
cd apps/mobile
eas login
eas init                                   # links the project; adds the project id to app.json
eas build --profile preview --platform all # installable test builds (internal distribution)
```

## 3. App Store (iOS)

- Apple Developer Program: $99/year.
- `eas build --profile production --platform ios`, then `eas submit --platform ios` → TestFlight.
- App Store Connect:
  - **Privacy policy URL:** host `docs/PRIVACY.md` (e.g. GitHub Pages) and fill in the contact email.
  - **App privacy:** no tracking. Declare "Other User Content" (chat questions, sent to OpenAI only after consent), not linked to identity.
  - **Account deletion:** not applicable (no accounts); data deletion is in the app anyway.
  - **Export compliance:** `ITSAppUsesNonExemptEncryption` is already `false` in `app.json` (HTTPS only).
- Review notes: explain that **Try demo data** works without any account, so the reviewer can see every screen.

## 4. Google Play (Android)

- Play Console: $25 one-time.
- `eas build --profile production --platform android`, then `eas submit --platform android` → internal testing track.
- **Data safety form:** same answers as Apple's. Privacy policy URL as above.
- New personal developer accounts must run a closed test with testers for a period before production access; check the Play Console's current requirement.

## 5. Store listing wording

- Don't use "Lichess" or "Chess.com" in the app name or icon. Saying the app imports games from them in the description is fine.
- Screenshots: demo data on Overview, Profile, Tree, Game review and Coach.
