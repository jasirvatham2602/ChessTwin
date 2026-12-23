"""Web push: alerts that reach a phone or laptop with the site closed (RFC 8030, 8291 and 8292).

The message is encrypted for one device, so the browser maker's push service passes on something it can't read. The
address comes from the browser, so only the known push services are ever contacted.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import re
import time
from urllib.parse import urlsplit

import httpx
from sqlalchemy.orm import Session

from ..config import settings
from ..models import PushDevice, ServerKey

log = logging.getLogger(__name__)

HOSTS = re.compile(r"^(fcm\.googleapis\.com|updates\.push\.services\.mozilla\.com|([a-z0-9-]+\.)+push\.apple\.com|([a-z0-9-]+\.)+notify\.windows\.com)$")

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
except ImportError:  # an older install without the package: the app runs, and says alerts aren't available
    ec = None


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def available() -> bool:
    return ec is not None


def allowed(endpoint: str) -> bool:
    u = urlsplit(endpoint)
    try:
        port = u.port
    except ValueError:
        return False
    return u.scheme == "https" and port in (None, 443) and u.username is None and bool(HOSTS.match(u.hostname or ""))


def valid_keys(p256dh: str, auth: str) -> bool:
    try:
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), unb64(p256dh))
        return len(unb64(auth)) == 16
    except ValueError:
        return False


def _key(session: Session):
    """The server's own signing key, made on first use and kept in the database."""
    row = session.get(ServerKey, "vapid")
    if row is None:
        new = ec.generate_private_key(ec.SECP256R1())
        pem = new.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()).decode()
        row = ServerKey(name="vapid", value=pem)
        session.add(row)
        session.commit()
    return serialization.load_pem_private_key(row.value.encode(), None)


def _point(key) -> bytes:
    return key.public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)


def public_key(session: Session) -> str:
    return b64(_point(_key(session).public_key()))


def _hkdf(salt: bytes, key: bytes, info: bytes, n: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=n, salt=salt, info=info).derive(key)


def encrypt(message: bytes, p256dh: str, auth: str, salt: bytes | None = None, own=None) -> bytes:
    salt, own = salt or os.urandom(16), own or ec.generate_private_key(ec.SECP256R1())
    theirs = unb64(p256dh)
    shared = own.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), theirs))
    mine = _point(own.public_key())
    ikm = _hkdf(unb64(auth), shared, b"WebPush: info\0" + theirs + mine, 32)
    cek, nonce = _hkdf(salt, ikm, b"Content-Encoding: aes128gcm\0", 16), _hkdf(salt, ikm, b"Content-Encoding: nonce\0", 12)
    return salt + (4096).to_bytes(4, "big") + bytes([len(mine)]) + mine + AESGCM(cek).encrypt(nonce, message + b"\x02", None)


def _signed(key, endpoint: str) -> str:
    u = urlsplit(endpoint)
    contact = settings.push_contact or settings.public_url or "mailto:alerts@localhost.invalid"
    head = b64(json.dumps({"typ": "JWT", "alg": "ES256"}).encode())
    body = b64(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600, "sub": contact}).encode())
    r, s = decode_dss_signature(key.sign(f"{head}.{body}".encode(), ec.ECDSA(hashes.SHA256())))
    return f"{head}.{body}.{b64(r.to_bytes(32, 'big') + s.to_bytes(32, 'big'))}"


def send(session: Session, devices: list[PushDevice], title: str, text: str, url: str, client: httpx.Client | None = None) -> int:
    """How many devices took it. Devices that have unsubscribed are forgotten."""
    if not available() or not devices:
        return 0
    key, sent = _key(session), 0
    message = json.dumps({"title": title[:120], "body": text[:300], "url": url}).encode()
    own = client or httpx.Client(timeout=15)
    try:
        for d in devices:
            if not allowed(d.endpoint):
                continue
            try:
                r = own.post(d.endpoint, content=encrypt(message, d.p256dh, d.auth), headers={
                    "Content-Encoding": "aes128gcm", "Content-Type": "application/octet-stream", "TTL": "43200", "Urgency": "normal",
                    "Authorization": f"vapid t={_signed(key, d.endpoint)}, k={b64(_point(key.public_key()))}",
                })
            except httpx.HTTPError:
                log.warning("a push service could not be reached")
                continue
            if r.status_code in (404, 410):
                session.delete(d)
            elif r.is_success:
                sent += 1
            else:
                log.warning("a push service answered %s", r.status_code)
        session.commit()
    finally:
        if client is None:
            own.close()
    return sent
