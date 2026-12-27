"""The web app's files: small on the way, and kept by the browser where that is safe."""

import gzip

import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from app.web import WebApp

JS = "/_expo/static/js/web/entry-" + "ab" * 16 + ".js"
WAV = "/assets/assets/sounds/move." + "0f" * 16 + ".wav"
CODE = b"console.log('chess');" * 500


@pytest.fixture
def site(tmp_path):
    for path, data in {JS: CODE, WAV: b"RIFF" * 100, "/fonts/Inter.ttf": b"glyph" * 900, "/index.html": b"<html><head></head></html>", "/sw.js": b"self"}.items():
        f = tmp_path / path[1:]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    app = Starlette()
    app.mount("/", WebApp(directory=tmp_path, html=True))
    return TestClient(app)


def raw(site, path, **headers):
    with site.stream("GET", path, headers={"accept-encoding": "gzip", **headers}) as r:
        return r, b"".join(r.iter_raw())


def test_code_is_compressed_and_kept(site):
    r, body = raw(site, JS)
    assert r.headers["content-encoding"] == "gzip" and gzip.decompress(body) == CODE
    assert int(r.headers["content-length"]) == len(body) < len(CODE) / 10
    assert "immutable" in r.headers["cache-control"] and "javascript" in r.headers["content-type"]
    assert r.headers["vary"].lower() == "accept-encoding"


def test_plain_for_who_cannot_unpack_it(site):
    r = site.get(JS, headers={"accept-encoding": "identity"})
    assert "content-encoding" not in r.headers and r.content == CODE


def test_unchanged_files_are_not_sent_again(site):
    r, _ = raw(site, JS)
    assert raw(site, JS, **{"if-none-match": r.headers["etag"]})[0].status_code == 304


def test_part_of_a_file(site):
    r, body = raw(site, JS, range="bytes=0-9")
    assert r.status_code == 206 and body == CODE[:10]


def test_what_may_change_is_asked_for_again(site):
    for path in ("/", "/play", "/sw.js"):
        assert "immutable" not in raw(site, path)[0].headers.get("cache-control", "")
    assert raw(site, "/fonts/Inter.ttf")[0].headers["cache-control"] == "public, max-age=604800"
    assert "immutable" in raw(site, WAV)[0].headers["cache-control"]


def test_head_has_no_body(site):
    r = site.head(JS)
    assert r.status_code == 200 and r.content == b""
