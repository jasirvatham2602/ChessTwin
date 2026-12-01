# The app on your iPhone

Two free ways, neither through the App Store.

## Home screen app (the website as an app)

Works anywhere, without your Mac, once the site is deployed (see `APPSERVICE.md` or `AZURE.md`).

1. Open the site in **Safari** and sign in.
2. **Share → Add to Home Screen → Add**. If it offers **Open as Web App**, leave that on.
3. Open **Repertoire** from the home screen. It may ask for the password once more, then remembers it for 90 days,
   renewed while you use it.

It updates whenever the site does, and needs an internet connection. To remove it, delete it like any app. If you change
the site's password, everyone is asked to sign in again.

## Expo Go (the native app, while your Mac is running)

For trying the native version. Set up once:

1. Install **Expo Go** from the App Store on your iPhone.
2. Make a free account at expo.dev and sign in to it **in Expo Go**.
3. Sign in to the same account on your Mac: `cd apps/mobile && npx expo login`

Each time:

1. Turn on **Personal Hotspot** on your iPhone and connect your Mac to it (or use the same home Wi-Fi). Campus Wi-Fi usually
   keeps devices apart, and others on it may be able to reach your backend, which has no password locally.
2. Start the backend: in `services/api`, `source .venv/bin/activate && uvicorn app.main:app --host 0.0.0.0`
3. In the project folder: `sh scripts/phone.sh`, and scan the code with the iPhone's camera.
4. If the iPhone asks to find devices on the local network, allow it; if macOS asks about incoming connections, allow that too.

Expo Go talks to your Mac's backend and its own database, not the deployed site: the two don't share players or drills.
Stop both with Ctrl+C when you're done.
