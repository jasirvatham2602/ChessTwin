"""Serves the built web app from the API's own address (see deploy/huggingface)."""

from pathlib import PurePosixPath

from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles

API_PREFIXES = {"players", "chat", "demo", "health", "session", "login", "logout", "auth", "me", "docs", "openapi.json", "redoc"}


class WebApp(StaticFiles):
    """Static files, with index.html for the app's own page addresses so direct links and reloads work."""

    async def get_response(self, path, scope):
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            p = PurePosixPath(path)
            is_api = bool(p.parts) and p.parts[0] in API_PREFIXES
            if exc.status_code != 404 or is_api or p.suffix or scope["method"] not in ("GET", "HEAD"):
                raise
            response = await super().get_response("index.html", scope)
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"  # a new deploy must not leave old pages behind
        return response
