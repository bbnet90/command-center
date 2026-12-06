from command_center import updates
from command_center.catalog import Module
from command_center.catalog_store import Catalog


def module(ref="a" * 40, source="git+https://github.com/example/project"):
    return Module("sample", "Sample", "Test module", "panel", source, ref)


def test_target_requires_immutable_commit():
    assert updates._target(module())[1] == "a" * 40
    assert updates._target(module(ref="main")) == (None, None)


def test_check_updates_uses_recorded_revision_for_wheel_installs(monkeypatch):
    entry = object()
    monkeypatch.setattr(updates, "_dist_info",
                        lambda _: ("sample-dist", "https://github.com/example/project", None))
    monkeypatch.setattr(updates, "read_manifest", lambda: {
        "format": 1, "modules": {"sample": {
            "current": {"revision": "b" * 40, "source": "https://github.com/example/project"}
        }}
    })
    catalog = Catalog({"sample": module()}, None)
    rows = updates.check_updates({"sample": entry}, catalog)
    assert [(row.status, row.installed, row.available) for row in rows] == [
        ("available", "b" * 40, "a" * 40)
    ]


def test_check_updates_blocks_source_change(monkeypatch):
    monkeypatch.setattr(updates, "_dist_info",
                        lambda _: ("sample-dist", "https://github.com/other/project", "b" * 40))
    monkeypatch.setattr(updates, "read_manifest", lambda: {"format": 1, "modules": {}})
    rows = updates.check_updates({"sample": object()}, Catalog({"sample": module()}, None))
    assert rows[0].status == "source-changed"


def test_check_updates_never_guesses_unknown_revision(monkeypatch):
    monkeypatch.setattr(updates, "_dist_info", lambda _: ("sample-dist", None, None))
    monkeypatch.setattr(updates, "read_manifest", lambda: {"format": 1, "modules": {}})
    rows = updates.check_updates({"sample": object()}, Catalog({"sample": module()}, None))
    assert rows[0].status == "unknown"
    assert rows[0].installed is None


def test_removed_catalog_entry_is_not_uninstalled(monkeypatch):
    monkeypatch.setattr(updates, "read_manifest", lambda: {"format": 1, "modules": {}})
    rows = updates.check_updates({"sample": object()}, Catalog({}, None))
    assert rows[0].status == "not-in-catalog"


def test_rollback_swaps_current_and_previous_wheels(tmp_path, monkeypatch):
    current = tmp_path / (("a" * 40) + ".whl")
    previous = tmp_path / (("b" * 40) + ".whl")
    monkeypatch.setattr(updates, "wheel_dir", lambda key: tmp_path)
    current.write_bytes(b"current")
    previous.write_bytes(b"previous")
    manifest = {"format": 1, "modules": {"sample": {
        "current": {"revision": "a" * 40, "wheel": str(current)},
        "previous": {"revision": "b" * 40, "wheel": str(previous)},
    }}}
    monkeypatch.setattr(updates, "read_manifest", lambda: manifest)
    monkeypatch.setattr(updates, "write_manifest", lambda value: None)
    installed = []
    monkeypatch.setattr(updates, "_install", lambda python, wheel, runner: installed.append(wheel))
    assert updates.rollback_one("sample", python="python") == "b" * 40
    assert installed == [str(previous)]
    assert manifest["modules"]["sample"]["current"]["revision"] == "b" * 40
    assert manifest["modules"]["sample"]["previous"]["revision"] == "a" * 40


def test_rollback_refuses_missing_wheel(tmp_path, monkeypatch):
    manifest = {"format": 1, "modules": {"sample": {
        "current": {"revision": "a" * 40, "wheel": str(tmp_path / (("a" * 40) + ".whl"))},
        "previous": {"revision": "b" * 40, "wheel": str(tmp_path / (("b" * 40) + ".whl"))},
    }}}
    monkeypatch.setattr(updates, "wheel_dir", lambda key: tmp_path)
    monkeypatch.setattr(updates, "read_manifest", lambda: manifest)
    monkeypatch.setattr(updates, "_install", lambda *args: (_ for _ in ()).throw(AssertionError()))
    try:
        updates.rollback_one("sample", python="python")
    except ValueError as exc:
        assert "eksik" in str(exc)
    else:
        raise AssertionError("rollback should fail when a wheel is missing")



def test_managed_update_status_uses_installed_checksum(tmp_path, monkeypatch):
    from command_center.catalog import Module

    monkeypatch.setattr(updates, "config_dir", lambda: tmp_path)
    directory = tmp_path / "modules.d"
    directory.mkdir()
    source = "https://github.com/example/todo/releases/download/v1/todo.tgz"
    (directory / "todo.toml").write_text(
        'source = "' + source + '"\nsha256 = "' + "b" * 64 + '"\n', encoding="utf-8")
    item = Module("todo", "Todo", "Tasks", "command", source, installer="npm-tarball",
                  sha256="a" * 64, executable="todo")
    rows = updates.check_updates({"todo": object()}, Catalog({"todo": item}, None))
    assert rows[0].status == "available"
    assert rows[0].installed == "b" * 64



def test_update_all_cli_accepts_explicit_confirmation(monkeypatch):
    from command_center import cli

    monkeypatch.setattr(cli, "discover", lambda: {})
    monkeypatch.setattr(cli.catalog_store, "refresh_result", lambda: None)
    monkeypatch.setattr(updates, "check_updates", lambda entries, catalog: [])
    assert cli.main(["update", "--all", "--yes"]) == 0
