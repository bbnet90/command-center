import importlib.util
import io
from pathlib import Path
import stat
import sys
from urllib import request

import pytest

from command_center import catalog_store as store, signing
from command_center.catalog import metadata

spec = importlib.util.spec_from_file_location("catalog_sign", Path(__file__).parents[1] / "tools" / "catalog_sign.py")
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)

ROW = '''[[module]]
id = "alpha"
title = "Alpha"
description = "Local data."
kind = "panel"
source = "Alpha.Project"
'''


def run(monkeypatch, *args):
    monkeypatch.setattr(sys, "argv", ["catalog_sign.py", *map(str, args)])
    return tool.main()


@pytest.fixture
def keyfile(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(tool, "getpass", lambda prompt="": "")
    path = tmp_path / "signing.key"
    assert run(monkeypatch, "keygen", path) == 0
    public = capsys.readouterr().out.strip().splitlines()[-1]
    monkeypatch.setattr(signing, "TRUSTED_KEYS", (public,))
    return path


def test_keygen_never_overwrites_and_locks_permissions(keyfile, monkeypatch):
    if sys.platform != "win32":
        assert stat.S_IMODE(keyfile.stat().st_mode) == 0o600
    before = keyfile.read_bytes()
    with pytest.raises(SystemExit):
        run(monkeypatch, "keygen", keyfile)
    assert keyfile.read_bytes() == before


def test_passphrase_protected_key(tmp_path, monkeypatch, capsys):
    answers = iter(["secret", "secret", "secret"])
    monkeypatch.setattr(tool, "getpass", lambda prompt="": next(answers))
    key = tmp_path / "locked.key"
    run(monkeypatch, "keygen", key)
    assert b"ENCRYPTED" in key.read_bytes()
    catalog = tmp_path / "catalog.toml"
    catalog.write_text("format = 1\n\n" + ROW)
    assert run(monkeypatch, "sign", catalog, key) == 0


def test_sign_sets_sequence_and_expiry_and_verifies(keyfile, tmp_path, monkeypatch, capsys):
    catalog = tmp_path / "catalog.toml"
    catalog.write_text("format = 1\n\n" + ROW)
    assert run(monkeypatch, "sign", catalog, keyfile, "--days", "30") == 0
    data = catalog.read_bytes()
    assert metadata(data)[0] == 1 and data.startswith(b"format = 1\nsequence = 1\nexpires = ")
    assert run(monkeypatch, "verify", catalog) == 0
    assert run(monkeypatch, "sign", catalog, keyfile) == 0
    assert metadata(catalog.read_bytes())[0] == 2
    assert catalog.read_bytes().count(b"sequence") == 1 and catalog.read_bytes().count(b"expires") == 1
    assert run(monkeypatch, "verify", catalog) == 0
    catalog.write_bytes(catalog.read_bytes().replace(b"Alpha.Project", b"Evil.Project"))
    assert run(monkeypatch, "verify", catalog) == 1


def test_signed_output_is_accepted_by_the_app(keyfile, tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.toml"
    snapshot = tmp_path / "snapshot.toml"
    # Seed a sequence far above any realistic bundled floor: refresh() rejects a
    # catalog below the sequence shipped in the installed package
    # (catalog_store._bundled_sequence), which this test must not depend on.
    catalog.write_text("format = 1\nsequence = 1000000\n\n" + ROW)
    run(monkeypatch, "sign", catalog, keyfile, "--bundle", snapshot)
    assert snapshot.read_bytes() == catalog.read_bytes()
    assert metadata(catalog.read_bytes())[0] == 1000001
    files = {store.CATALOG_URL: catalog.read_bytes(), store.SIGNATURE_URL: (tmp_path / "catalog.toml.sig").read_bytes()}

    def fetch(address, *, timeout):
        class Response(io.BytesIO):
            def geturl(self):
                return address
        return Response(files[address])

    monkeypatch.setattr(request, "urlopen", fetch)
    assert store.refresh(request.urlopen) == store.Status.UPDATED


def test_refuses_to_sign_an_invalid_catalog(keyfile, tmp_path, monkeypatch):
    catalog = tmp_path / "catalog.toml"
    catalog.write_text("format = 1\n\n" + ROW + ROW.replace('"alpha"', '"-bad"'))
    with pytest.raises(SystemExit):
        run(monkeypatch, "sign", catalog, keyfile)
    assert not (tmp_path / "catalog.toml.sig").exists()
    assert "sequence" not in catalog.read_text()


def test_with_header_replaces_existing_lines():
    from datetime import date
    text = "format = 1\nsequence = 3\nexpires = 2020-01-01\n\n" + ROW + 'description = "sequence = 9"\n'
    result = tool.with_header(text, 4, date(2030, 1, 2))
    assert result.startswith("format = 1\nsequence = 4\nexpires = 2030-01-02\n\n[[module]]")
    assert 'description = "sequence = 9"' in result
