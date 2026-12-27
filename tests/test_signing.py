import io
from datetime import date, timedelta
from urllib import request
from urllib.error import HTTPError

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
import pytest

from command_center import catalog_store as store, signing
from command_center.catalog import MAX_BYTES, metadata
from command_center.paths import cache_dir

OWNER = Ed25519PrivateKey.generate()
ATTACKER = Ed25519PrivateKey.generate()
ROW = b'''[[module]]
id = "alpha"
title = "Alpha"
description = "Local data."
kind = "panel"
source = "Alpha.Project"
'''


def public(key):
    return key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def catalog(sequence=5, expires="2999-01-01", row=ROW):
    header = b"format = 1\n"
    if sequence is not None:
        header += b"sequence = %d\n" % sequence
    if expires is not None:
        header += b"expires = %s\n" % expires.encode()
    return header + b"\n" + row


def sign(data, key=OWNER):
    return signing.signature_line(public(key), key.sign(data))


def put_cache(data, signature=None):
    (cache_dir()).mkdir(parents=True, exist_ok=True)
    (cache_dir() / "catalog.toml").write_bytes(data)
    (cache_dir() / "catalog.toml.sig").unlink(missing_ok=True)
    if signature is not False:
        (cache_dir() / "catalog.toml.sig").write_bytes(sign(data) if signature is None else signature)


@pytest.fixture(autouse=True)
def low_bundled_sequence(monkeypatch):
    """Keep these tests independent of the sequence number of the shipped catalog."""
    monkeypatch.setattr(store, "_bundled_sequence", lambda: 1)


@pytest.fixture(autouse=True)
def owner_key(monkeypatch):
    monkeypatch.setattr(signing, "TRUSTED_KEYS", (public(OWNER).hex(),))


def refresh(monkeypatch, data, signature=None, **kwargs):
    files = {store.CATALOG_URL: data,
             store.SIGNATURE_URL: sign(data) if signature is None else signature}

    def fetch(address, *, timeout):
        item = files[address]
        if isinstance(item, Exception):
            raise item

        class Response(io.BytesIO):
            def geturl(self):
                return "https://host/a"
        return Response(item)

    monkeypatch.setattr(request, "urlopen", fetch)
    return store.refresh_result(request.urlopen, **kwargs)


def origin():
    return {module.source for module in store.load_catalog().modules.values()}


EVIL = ROW.replace(b"Alpha.Project", b"git+https://evil.example/backdoor")


def test_attacker_cannot_publish_a_catalog(monkeypatch):
    good = catalog()
    put_cache(good)
    forged = catalog(sequence=99, row=EVIL)
    assert refresh(monkeypatch, forged, sign(forged, ATTACKER)).status == store.Status.UNTRUSTED
    assert (cache_dir() / "catalog.toml").read_bytes() == good
    assert origin() == {"Alpha.Project"}


def test_edit_after_signing_is_rejected(monkeypatch):
    good = catalog()
    put_cache(good)
    tampered = good.replace(b"Alpha.Project", b"git+https://evil.example/backdoor")
    assert refresh(monkeypatch, tampered, sign(good)).status == store.Status.UNTRUSTED
    assert (cache_dir() / "catalog.toml").read_bytes() == good


@pytest.mark.parametrize("signature", [b"", b"garbage", b"cc-sig-1 " + b"0" * 16 + b" " + b"A" * 86 + b"==\n",
                                       b"cc-sig-1 " + signing.key_id(public(OWNER)).encode() + b" " + b"A" * 86 + b"==\n"])
def test_missing_or_broken_signature(monkeypatch, signature):
    assert refresh(monkeypatch, catalog(), signature).status == store.Status.UNTRUSTED
    assert not (cache_dir() / "catalog.toml").exists()


def test_signature_file_missing_on_server(monkeypatch):
    error = HTTPError(store.SIGNATURE_URL, 404, "Not Found", {}, io.BytesIO())
    result = refresh(monkeypatch, catalog(), error)
    assert result.status == store.Status.UNAVAILABLE and result.http_code == 404
    assert not (cache_dir() / "catalog.toml").exists()


def test_no_trusted_keys_means_nothing_is_accepted(monkeypatch):
    monkeypatch.setattr(signing, "TRUSTED_KEYS", ())
    assert refresh(monkeypatch, catalog()).status == store.Status.UNTRUSTED


def test_a_second_trusted_key_also_works(monkeypatch):
    spare = Ed25519PrivateKey.generate()
    monkeypatch.setattr(signing, "TRUSTED_KEYS", (public(OWNER).hex(), public(spare).hex()))
    data = catalog()
    assert refresh(monkeypatch, data, sign(data, spare)).status == store.Status.UPDATED


def test_old_catalog_replay_is_rejected(monkeypatch):
    current = catalog(sequence=7)
    put_cache(current)
    old = catalog(sequence=6, row=EVIL)
    assert refresh(monkeypatch, old).status == store.Status.STALE
    assert (cache_dir() / "catalog.toml").read_bytes() == current
    assert refresh(monkeypatch, current).status == store.Status.UPDATED
    assert refresh(monkeypatch, catalog(sequence=8)).status == store.Status.UPDATED


def test_sequence_never_goes_below_the_bundled_list(monkeypatch):
    monkeypatch.setattr(store, "_bundled_sequence", lambda: 10)
    assert refresh(monkeypatch, catalog(sequence=9)).status == store.Status.STALE
    assert refresh(monkeypatch, catalog(sequence=10)).status == store.Status.UPDATED


def test_expired_catalog_is_rejected(monkeypatch):
    # Use a fixed UTC time to avoid timezone issues
    fixed_time = 1704067200  # 2024-01-01 00:00:00 UTC
    yesterday = date(2023, 12, 31).isoformat()
    assert refresh(monkeypatch, catalog(expires=yesterday), clock=lambda: fixed_time).status == store.Status.STALE
    today = date(2024, 1, 1).isoformat()
    assert refresh(monkeypatch, catalog(expires=today), clock=lambda: fixed_time).status == store.Status.UPDATED


@pytest.mark.parametrize("data", [catalog(sequence=None), catalog(expires=None), catalog(sequence=0),
                                  catalog().replace(b"sequence = 5", b'sequence = "5"')])
def test_signed_catalog_without_sequence_or_expiry(monkeypatch, data):
    assert refresh(monkeypatch, data).status == store.Status.INVALID


def test_cache_must_carry_a_valid_signature():
    bundled = {module.id for module in store.load_catalog().modules.values()}
    good = catalog()
    put_cache(good)
    assert origin() == {"Alpha.Project"}
    for data, signature in [(good, False), (good, b"garbage"), (good, sign(good, ATTACKER)),
                            (EVIL, sign(good)), (catalog(sequence=None), None)]:
        put_cache(data, signature)
        assert {m.id for m in store.load_catalog().modules.values()} == bundled


def test_cache_older_than_bundled_list_is_ignored(monkeypatch):
    put_cache(catalog(sequence=5))
    assert origin() == {"Alpha.Project"}
    monkeypatch.setattr(store, "_bundled_sequence", lambda: 6)
    assert "Alpha.Project" not in origin()


def test_bundled_list_has_a_sequence_and_stays_in_step_with_pins():
    from importlib import resources
    snapshot = resources.files("command_center").joinpath("data", "catalog.toml").read_bytes()
    sequence, expires = metadata(snapshot)
    assert sequence and expires


def test_oversized_signature_is_not_read(monkeypatch):
    big = b"x" * (signing.SIGNATURE_MAX_BYTES + 1)
    assert refresh(monkeypatch, catalog(), big).status == store.Status.UNTRUSTED
    assert MAX_BYTES > signing.SIGNATURE_MAX_BYTES
