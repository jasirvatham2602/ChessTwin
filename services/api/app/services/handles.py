"""Player handles: "name" (Lichess), "chesscom:name", or "pgn:name" (uploaded games)."""

PLATFORMS = ("lichess", "chesscom", "pgn")


def parse_handle(handle: str) -> tuple[str, str]:
    h = handle.strip()
    prefix, sep, rest = h.partition(":")
    if sep and prefix.lower() in PLATFORMS and rest.strip():
        return prefix.lower(), rest.strip()
    return "lichess", h


def make_handle(platform: str, username: str) -> str:
    return username if platform == "lichess" else f"{platform}:{username}"
