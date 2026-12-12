"""Ed25519 signatures for the downloaded catalog.

A catalog from the network is used only if it carries a valid signature made
with one of the public keys below. Anyone who can write to the catalog
repository can change the list, but without the private key (kept offline by
the maintainer) they cannot produce a signature the app accepts.
"""
import base64
import binascii
import hashlib
import re

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

SIGNATURE_MAX_BYTES = 1024
SIGNATURE_LINE = re.compile(rb"cc-sig-1 ([0-9a-f]{16}) ([A-Za-z0-9+/]{86}==)\n?")

# Raw 32-byte Ed25519 public keys as 64 hex characters, one per entry. Keep a
# spare key here so a lost or leaked key can be rotated with a normal update.
# While this is empty every downloaded catalog is rejected and the list that
# ships with the app is used; see tools/catalog_sign.py for how to fill it.
TRUSTED_KEYS: tuple[str, ...] = (
    "add8c27631138bfb8e6a0733c873b03280fd2870d1bfe0b41c08c8399648bfd7",
    "dc740ce126fcb4eeca9a14216c3258ac3cd76de1127435e85b3175342380a639",
)


def key_id(public_key: bytes) -> str:
    return hashlib.sha256(public_key).hexdigest()[:16]


def trusted() -> dict[str, bytes]:
    return {key_id(raw): raw for raw in map(bytes.fromhex, TRUSTED_KEYS)}


def signature_line(public_key: bytes, signature: bytes) -> bytes:
    return b"cc-sig-1 %s %s\n" % (key_id(public_key).encode(), base64.b64encode(signature))


def verify(data: bytes, signature_file: bytes, keys: dict[str, bytes] | None = None) -> None:
    """Raise ValueError unless signature_file is a valid signature of data by a trusted key."""
    keys = trusted() if keys is None else keys
    match = SIGNATURE_LINE.fullmatch(signature_file)
    if match is None:
        raise ValueError("imza biçimi geçersiz")
    raw = keys.get(match[1].decode())
    if raw is None:
        raise ValueError("imza güvenilen bir anahtarla atılmamış")
    try:
        Ed25519PublicKey.from_public_bytes(raw).verify(base64.b64decode(match[2], validate=True), data)
    except (InvalidSignature, ValueError, binascii.Error):
        raise ValueError("imza doğrulanamadı") from None
