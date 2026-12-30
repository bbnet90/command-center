import io
from importlib import resources
import os
from pathlib import Path
import re
from urllib import request
from urllib.error import URLError

import pytest

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from command_center import catalog_store as store, signing, state
from command_center.catalog import MAX_BYTES, parse
from command_center.paths import cache_dir, config_dir, state_dir

KEY = Ed25519PrivateKey.generate()
PUBLIC = KEY.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
HEADER = b"format = 1\nsequence = 5\nexpires = 2999-01-01\n"
ROW = b'''[[module]]
id = "alpha"
title = "Alpha"
description = "Local data."
kind = "panel"
source = "Alpha.Project"
'''
DATA = HEADER + ROW


def save(path, data):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_bytes(data)


def sign(data, key=KEY):
    public = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return signing.signature_line(public, key.sign(data))


def save_cache(data):
    save(cache_dir() / "catalog.toml", data)
    save(cache_dir() / "catalog.toml.sig", sign(data))


@pytest.fixture(autouse=True)
def trusted_key(monkeypatch):
    monkeypatch.setattr(signing, "TRUSTED_KEYS", (PUBLIC.hex(),))


def test_parser():
    data = DATA + b'unknown = "ok"\nref = "1.2"\n' + ROW
    modules, dropped = parse(data)
    assert dropped == 1 and modules["alpha"].ref == "1.2"
    assert not modules["alpha"].featured
    modules, _ = parse(DATA.replace(b"Alpha\"", br"A\u001bl\u0080pha" + b'"'))
    assert modules["alpha"].title == "Alpha"


@pytest.mark.parametrize(("original", "invalid"), [
    ('id = "alpha"', 'id = 2'), ('id = "alpha"', 'id = "-x"'),
    ('title = "Alpha"', 'title = 1'), ('title = "Alpha"', 'title = ""'),
    ('description = "Local data."', 'description = []'),
    ('description = "Local data."', 'description = "' + "x"*201 + '"'),
    ('kind = "panel"', "kind = {}"), ('kind = "panel"', 'kind = "other"'),
    ('source = "Alpha.Project"', 'source = 12'),
    ('source = "Alpha.Project"', 'source = "name"\nfeatured = 1'),
    ('source = "Alpha.Project"', 'source = "name"\nref = 1'),
    ('source = "Alpha.Project"', 'source = "name"\nref = "-branch"'),
])
def test_invalid_entries(original, invalid):
    modules, dropped = parse(HEADER + ROW.replace(original.encode(), invalid.encode()) + ROW)
    assert dropped == 1 and set(modules) == {"alpha"}
    assert modules["alpha"].title == "Alpha"


@pytest.mark.parametrize("source", ["http://host/a", "file:///a", "-e", "git+http://host/a",
                                    "git+https://x@y/z", "git+https://host/a b",
                                    "git+https://host/a?q", "git+https://host/a#frag"])
def test_forbidden_sources(source):
    assert parse(DATA.replace(b"Alpha.Project", source.encode())) == ({}, 1)


@pytest.mark.parametrize("data", [b"format = true", b"format = 2", b"bad", b"x"*(MAX_BYTES+1),
                                  HEADER + ROW*501])
def test_invalid_file(data):
    with pytest.raises(ValueError):
        parse(data)


@pytest.fixture(autouse=True)
def low_bundled_sequence(monkeypatch):
    """Keep these tests independent of the sequence number of the shipped catalog."""
    monkeypatch.setattr(store, "_bundled_sequence", lambda: 1)


def test_layers():
    snapshot = resources.files("command_center").joinpath("data", "catalog.toml")
    bundled, dropped = parse(snapshot.read_bytes(), "bundled")
    assert dropped == 0 and bundled and store.load_catalog().modules == bundled
    assert bundled["todo"].data_file_env is None
    for module in bundled.values():
        if module.kind == "panel" and module.source.startswith("git+"):
            assert re.fullmatch(r"[0-9a-fA-F]{40}", module.ref or ""), module.id
    cache = cache_dir() / "catalog.toml"
    save_cache(DATA)
    os.utime(cache, (10, 10))
    result = store.load_catalog(clock=lambda: 10 + 2*86400)
    assert result.age_days == 2 and result.modules["alpha"].origin == "remote"
    local = config_dir() / "catalog.local.toml"
    save(local, DATA.replace(b'"Alpha"', b'"Override"') + ROW.replace(b'"alpha"', b'"beta"'))
    result = store.load_catalog()
    assert set(result.modules) == {"alpha", "beta"}
    assert result.modules["alpha"].title == "Override"
    assert result.modules["alpha"].origin == "local"
    save(local, b"bad")
    assert store.load_catalog().modules["alpha"].origin == "remote"
    save(cache, b"bad")
    assert store.load_catalog().modules == bundled


class Response(io.BytesIO):
    def __init__(self, data, url):
        super().__init__(data)
        self.url = url

    def geturl(self):
        return self.url

    def read(self, size):
        assert size in (MAX_BYTES + 1, signing.SIGNATURE_MAX_BYTES + 1)
        return super().read(size)


def serve(monkeypatch, data, signature=None, url="https://host/a"):
    files = {store.CATALOG_URL: data,
             store.SIGNATURE_URL: sign(data) if signature is None and isinstance(data, bytes) else signature}

    def fetch(address, *, timeout):
        assert timeout == 5
        item = data if isinstance(data, Exception) else files[address]
        if isinstance(item, Exception):
            raise item
        return Response(item, url)

    monkeypatch.setattr(request, "urlopen", fetch)
    return request.urlopen


@pytest.mark.parametrize(("payload", "url", "status"), [
    (DATA, "https://host/a", store.Status.UPDATED),
    (DATA + b"[[module]]", "https://host/a", store.Status.UPDATED),
    (HEADER, "https://host/a", store.Status.INVALID),
    (HEADER + b"module = []", "https://host/a", store.Status.INVALID),
    (HEADER + b"[[module]]", "https://host/a", store.Status.INVALID),
    (b"format = 2", "https://host/a", store.Status.INVALID),
    (b"?", "https://host/a", store.Status.INVALID),
    (DATA, "http://host/a", store.Status.INVALID),
    (b"x"*(MAX_BYTES+1), "https://host/a", store.Status.INVALID),
    (URLError("offline"), "", store.Status.OFFLINE),
    (TimeoutError(), "", store.Status.OFFLINE),
])
def test_refresh(monkeypatch, payload, url, status):
    cache = cache_dir() / "catalog.toml"
    original = DATA.replace(b"Alpha.Project", b"Previous.Project")
    save_cache(original)
    assert store.refresh(serve(monkeypatch, payload, url=url)) == status
    assert cache.read_bytes() == (payload if status == store.Status.UPDATED else original)
    if status == store.Status.UPDATED:
        assert (cache_dir() / "catalog.toml.sig").read_bytes() == sign(payload)
        assert store.load_catalog().modules["alpha"].origin == "remote"


def test_disabled(monkeypatch):
    save(config_dir() / "config.toml", b"catalog_refresh=false")
    monkeypatch.setattr(request, "urlopen", lambda *a, **kw: pytest.fail("network"))
    monkeypatch.setattr(request, "build_opener", lambda *a: pytest.fail("network"))
    assert store.refresh() == store.Status.DISABLED


def test_seen():
    assert state.read_seen(["a"]) == {"a"}
    assert state.read_seen(["a", "b"]) == {"a"}
    state.mark_seen({"a", "b"})
    assert state.read_seen([]) == {"a", "b"}
    save(state_dir() / "state.json", b"!")
    assert state.read_seen(["b"]) == {"b"}


def test_generic_core():
    for path in (Path(__file__).parents[1] / "src/command_center").glob("*.py"):
        for forbidden in ("home_inventory", "home-inventory", "budget", "wallet", "todo", "ollama", "openai", "anthropic", "llama", "qwen"):
            assert forbidden not in path.read_text().lower(), path


def test_production_transport(monkeypatch):
    calls = []

    def open_request(self, address, *, timeout):
        calls.append(address)
        handlers = [h for h in self.handlers if isinstance(h, request.HTTPRedirectHandler)]
        assert len(handlers) == 1
        assert handlers[0].redirect_request(None, None, 302, "", {}, "http://host") is None
        raise URLError("offline")

    monkeypatch.setattr(request.OpenerDirector, "open", open_request)
    assert store.refresh() == store.Status.OFFLINE
    assert calls == [store.CATALOG_URL]


def test_mark_adds_ids():
    state.mark_seen(["alpha"])
    state.mark_seen(["beta"])
    assert state.read_seen([]) == {"alpha", "beta"}


@pytest.mark.parametrize("size, expected", [
    (1, "0.1 KB"), (52_300, "52.3 KB"), (999_949, "999.9 KB"), (999_999, "1.0 MB"),
    (7_300_000_000, "7.3 GB"), (2_500_000_000_000, "2500.0 GB")])
def test_format_size(size, expected):
    from command_center.catalog import format_size
    assert format_size(size) == expected


@pytest.mark.parametrize("value, label", [
    ("7300000000", " | 7.3 GB"), (None, ""), ("0", ""), ("-5", ""), ("true", ""), ('"7 GB"', ""), ("1.5", "")])
def test_size_is_optional_and_a_bad_value_does_not_hide_the_module(value, label):
    from command_center.catalog import parse
    row = 'format = 1\n[[module]]\nid = "a"\ntitle = "A"\ndescription = "d"\nkind = "panel"\nsource = "demo"\n'
    modules, dropped = parse((row + (f"size = {value}\n" if value else "")).encode())
    assert dropped == 0 and modules["a"].size_label == label


def test_size_is_shown_in_the_catalog_list_and_before_installing(monkeypatch, capsys):
    import asyncio
    from types import SimpleNamespace
    from command_center import cli, installer
    from command_center.catalog import Module
    item = Module("a", "A", "Kısa açıklama", "panel", "demo", size=7_300_000_000)
    catalog = SimpleNamespace(modules={"a": item}, invalid={}, app=None)
    monkeypatch.setattr(cli.catalog_store, "load_catalog", lambda: catalog)
    monkeypatch.setattr(cli.catalog_store, "footer", lambda *a: [])
    cli.show_catalog({})
    assert "  Kısa açıklama | 7.3 GB\n" in capsys.readouterr().out
    rows = []

    async def decline():
        return False

    asyncio.run(installer.manage("add", "a", False, {}, emit=lambda text, **_: rows.append(text),
                                 confirm=decline, catalog=catalog))
    assert "A | 7.3 GB" in rows


@pytest.mark.parametrize("android", [True, False])
def test_unsupported_module_warns_and_cannot_be_installed_only_on_android(monkeypatch, android):
    import asyncio
    from types import SimpleNamespace
    from command_center import installer
    from command_center.catalog import parse
    monkeypatch.setenv("PREFIX", "/data/data/com.termux/files/usr" if android else "/usr")
    modules, _ = parse(b'format = 1\n[[module]]\nid = "a"\ntitle = "A"\ndescription = "d"\nkind = "panel"\n'
                       b'source = "demo"\nsize = 2000\nunsupported = ["android"]\n')
    warning = "Android'de uyumlu değil"
    assert modules["a"].summary == "d | 2.0 KB" + (f" | ! {warning}" if android else "")
    rows, asked = [], []

    async def confirm():
        asked.append(True)
        return False

    code = asyncio.run(installer.manage("add", "a", True, {}, emit=lambda text, **_: rows.append(text),
                                        confirm=confirm, catalog=SimpleNamespace(modules=modules, invalid={})))
    assert (code, bool(asked)) == ((1, False) if android else (0, True))
    assert any(warning in row for row in rows) is android


def test_malformed_unsupported_is_rejected():
    from command_center.catalog import parse
    row = b'format = 1\n[[module]]\nid = "a"\ntitle = "A"\ndescription = "d"\nkind = "panel"\nsource = "demo"\n'
    assert parse(row + b'unsupported = "android"\n') == ({}, 1)
