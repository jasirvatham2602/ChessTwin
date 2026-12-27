"""Serves the built web app from the API's own address (see deploy/huggingface)."""

import gzip
import re
from functools import lru_cache
from html import escape
from pathlib import Path, PurePosixPath

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, HTMLResponse, Response
from starlette.staticfiles import StaticFiles

from .config import settings

API_PREFIXES = {"players", "chat", "demo", "health", "session", "login", "logout", "auth", "me", "public", "docs", "openapi.json", "redoc"}


# What a chat app shows for a shared link. The same words for everyone: a preview must not say who shares, or whether
# a code exists.
PREVIEW = {
    "t": ("Can you beat this twin?", "It learned to play chess from one real player’s games. Play it now, without an account."),
    "g": ("Guess the human", "Two clips from the same position. One was played by a person, one by their twin."),
}


# The build puts a hash of the contents in these names, so a changed file always has a new address.
HASHED = re.compile(r"(^|/)(_expo/static|assets)/.*[.-][0-9a-f]{32}\.\w+$")
PACKED = {".js", ".css", ".ttf", ".svg", ".wasm"}
YEAR = "public, max-age=31536000, immutable"


@lru_cache(maxsize=256)
def _packed(file: str, mtime: float) -> bytes:
    """Compressed once per file and then kept in memory: a small server shouldn't do it again for every visitor."""
    return gzip.compress(Path(file).read_bytes(), 9, mtime=0)


def _shared(path: str) -> tuple[str, str] | None:
    parts = PurePosixPath(path).parts
    return PREVIEW.get(parts[0]) if len(parts) == 2 else None


class WebApp(StaticFiles):
    """Static files, with index.html for the app's own page addresses so direct links and reloads work."""

    def _with_preview(self, page: tuple[str, str]) -> str:
        title, text = (escape(x, quote=True) for x in page)
        site = (settings.public_url or "").rstrip("/")
        picture = f'<meta property="og:image" content="{escape(site)}/icon-512.png" />' if site else ""
        doc = (Path(str(self.directory)) / "index.html").read_text(encoding="utf-8")
        tags = f'<meta property="og:title" content="{title}" /><meta property="og:description" content="{text}" /><meta property="og:site_name" content="ChessTwin" />{picture}<meta name="robots" content="noindex" />'
        return doc.replace("</head>", tags + "</head>", 1)

    def file_response(self, full_path, stat_result, scope, status_code=200):
        response = super().file_response(full_path, stat_result, scope, status_code)
        name = PurePosixPath(scope["path"]).as_posix()
        if HASHED.search(name):
            response.headers["Cache-Control"] = YEAR
        elif name.startswith("/fonts/"):
            response.headers["Cache-Control"] = "public, max-age=604800"
        if Path(full_path).suffix not in PACKED:
            return response
        response.headers.add_vary_header("Accept-Encoding")
        asked = Headers(scope=scope)
        if not isinstance(response, FileResponse) or "range" in asked or "gzip" not in asked.get("accept-encoding", ""):
            return response
        keep = {k: v for k, v in response.headers.items() if k not in ("content-length", "accept-ranges")}
        keep["etag"] = "W/" + keep["etag"].removeprefix("W/")
        return Response(_packed(str(full_path), stat_result.st_mtime), status_code, {**keep, "content-encoding": "gzip"})

    async def get_response(self, path, scope):
        try:
            response = await super().get_response(path, scope)
        except HTTPException as exc:
            p = PurePosixPath(path)
            is_api = bool(p.parts) and p.parts[0] in API_PREFIXES
            if exc.status_code != 404 or is_api or p.suffix or scope["method"] not in ("GET", "HEAD"):
                raise
            response = await super().get_response("index.html", scope)
        if (page := _shared(path)) and scope["method"] == "GET" and response.headers.get("content-type", "").startswith("text/html"):
            return HTMLResponse(self._with_preview(page), headers={"Cache-Control": "no-cache"})
        if response.headers.get("content-type", "").startswith("text/html"):
            response.headers["Cache-Control"] = "no-cache"  # a new deploy must not leave old pages behind
        return response
