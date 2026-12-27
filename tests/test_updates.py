from command_center import updates
from command_center.catalog import Module
from command_center.catalog_store import Catalog
import base64
import csv
import hashlib
import io
import os
from pathlib import Path
import re
import subprocess
import sys
import zipfile
import asyncio
from types import SimpleNamespace

import pytest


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


@pytest.mark.parametrize("installed_source, status", [
    ("https://github.com/example/todo/releases/download/v1.0.0/todo-1.0.0.tgz", "available"),
    ("https://github.com/other/todo/releases/download/v1.0.0/todo-1.0.0.tgz", "source-changed"),
    ("https://github.com/example/todo-x/releases/download/v1.0.0/todo-1.0.0.tgz", "source-changed"),
    ("https://example.com/example/todo/releases/download/v1.0.0/todo-1.0.0.tgz", "source-changed"),
    (None, "source-changed"),
])
def test_check_updates_accepts_new_release_of_the_same_repository(
        tmp_path, monkeypatch, installed_source, status):
    (tmp_path / "modules.d").mkdir()
    row = 'sha256 = "' + "b" * 64 + '"\n'
    if installed_source:
        row += f'source = "{installed_source}"\n'
    (tmp_path / "modules.d" / "todo.toml").write_text(row)
    monkeypatch.setattr(updates, "config_dir", lambda: tmp_path)
    monkeypatch.setattr(updates, "read_manifest", lambda: {"format": 1, "modules": {}})
    target = Module("todo", "Todo", "Tasks", "command",
                    "https://github.com/example/todo/releases/download/v1.1.0/todo-1.1.0.tgz",
                    installer="npm-tarball", sha256="a" * 64, executable="todo")
    rows = updates.check_updates({"todo": object()}, Catalog({"todo": target}, None))
    assert [row.status for row in rows] == [status]


def test_managed_update_runs_a_real_process_by_default(tmp_path, monkeypatch):
    from command_center import managed
    results = []

    async def update(item, program, runner, emit=None):
        results.append(await runner([sys.executable, "-c", "print('ok')"], cwd=tmp_path,
                                    capture_output=True, text=True))
        row = {"sha256": "a" * 64, "source": item.source, "installation": "c" * 32}
        return row, row
    monkeypatch.setattr(managed, "update", update)
    monkeypatch.setattr(updates, "read_manifest", lambda: {"format": 1, "modules": {}})
    monkeypatch.setattr(updates, "write_manifest", lambda value: None)
    item = Module("todo", "Todo", "Tasks", "command", "https://github.com/example/todo",
                  installer="npm-tarball", sha256="a" * 64, executable="todo")
    asyncio.run(updates.update_one("todo", SimpleNamespace(argv=["todo"]), item, python="python"))
    assert results[0].returncode == 0


def test_removed_catalog_entry_is_not_uninstalled(monkeypatch):
    monkeypatch.setattr(updates, "read_manifest", lambda: {"format": 1, "modules": {}})
    rows = updates.check_updates({"sample": object()}, Catalog({}, None))
    assert rows[0].status == "not-in-catalog"


def test_rollback_swaps_current_and_previous_wheels(tmp_path, monkeypatch):
    current = tmp_path / ("a" * 40) / "sample_dist-1.0-py3-none-any.whl"
    previous = tmp_path / ("b" * 40) / "sample_dist-2.0-py3-none-any.whl"
    monkeypatch.setattr(updates, "wheel_dir", lambda key: tmp_path)
    current.parent.mkdir()
    previous.parent.mkdir()
    current.write_bytes(b"current")
    previous.write_bytes(b"previous")
    manifest = {"format": 1, "modules": {"sample": {
        "current": {"revision": "a" * 40, "wheel": str(current)},
        "previous": {"revision": "b" * 40, "wheel": str(previous)},
    }}}
    monkeypatch.setattr(updates, "read_manifest", lambda: manifest)
    monkeypatch.setattr(updates, "write_manifest", lambda value: None)
    installed = []
    async def install(python, wheel, runner):
        installed.append(wheel)
    monkeypatch.setattr(updates, "_install", install)
    assert asyncio.run(updates.rollback_one("sample", python="python")) == "b" * 40
    assert installed == [previous]
    assert manifest["modules"]["sample"]["current"]["revision"] == "b" * 40
    assert manifest["modules"]["sample"]["previous"]["revision"] == "a" * 40


def test_rollback_refuses_missing_wheel(tmp_path, monkeypatch):
    manifest = {"format": 1, "modules": {"sample": {
        "current": {"revision": "a" * 40, "wheel": str(tmp_path / ("a" * 40) / "sample_dist-1.0-py3-none-any.whl")},
        "previous": {"revision": "b" * 40, "wheel": str(tmp_path / ("b" * 40) / "sample_dist-2.0-py3-none-any.whl")},
    }}}
    monkeypatch.setattr(updates, "wheel_dir", lambda key: tmp_path)
    monkeypatch.setattr(updates, "read_manifest", lambda: manifest)
    monkeypatch.setattr(updates, "_install", lambda *args: (_ for _ in ()).throw(AssertionError()))
    try:
        asyncio.run(updates.rollback_one("sample", python="python"))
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
    assert asyncio.run(cli.main(["update", "--all", "--yes"])) == 0


def _write_wheel(path, version="1.0"):
    """Create a minimal PEP 427 wheel for the real-pip smoke test."""
    dist_info = f"tiny_pkg-{version}.dist-info"
    files = {
        "tiny_pkg/__init__.py": b"VALUE = 'installed from wheel'\n",
        f"{dist_info}/METADATA": (
            f"Metadata-Version: 2.1\nName: tiny-pkg\nVersion: {version}\n\n"
        ).encode(),
        f"{dist_info}/WHEEL": (
            "Wheel-Version: 1.0\nGenerator: command-center-tests\n"
            "Root-Is-Purelib: true\nTag: py3-none-any\n"
        ).encode(),
    }
    rows = []
    for name, data in files.items():
        digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
        rows.append((name, f"sha256={digest}", str(len(data))))
    rows.append((f"{dist_info}/RECORD", "", ""))
    record = io.StringIO()
    csv.writer(record, lineterminator="\n").writerows(rows)
    files[f"{dist_info}/RECORD"] = record.getvalue().encode()
    path.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
    return path


def _fake_environment(monkeypatch, tmp_path):
    from command_center.installer import Environment
    env = SimpleNamespace(managed=False, prefix=tmp_path, base_prefix=tmp_path, uses_pipx=False)
    monkeypatch.setattr(Environment, "current", classmethod(lambda cls: env))


def _revision_module(revision):
    return module(ref=revision)


def _assert_pep427_path(path):
    assert re.fullmatch(
        r"[A-Za-z0-9_.]+-[A-Za-z0-9_.+!]+(?:-[0-9][A-Za-z0-9_]*)?-"
        r"[A-Za-z0-9_.]+-[A-Za-z0-9_.]+-[A-Za-z0-9_.]+\.whl",
        Path(path).name,
    )
    assert Path(path).parent.name in ("a" * 40, "b" * 40, "c" * 40)


def test_consecutive_updates_keep_real_wheel_names_and_rollback(tmp_path, monkeypatch):
    source = "https://github.com/example/project"
    revisions = {"a" * 40: "1", "b" * 40: "2", "c" * 40: "3"}
    manifest = {"format": 1, "modules": {"sample": {
        "current": {"revision": "a" * 40, "source": source}
    }}}
    monkeypatch.setattr(updates, "wheel_dir", lambda key: tmp_path / "wheels" / key)
    monkeypatch.setattr(updates, "_dist_info", lambda entry: ("sample-dist", source, None))
    monkeypatch.setattr(updates, "_wheel_metadata", lambda path: ("sample-dist", "1.0", ()))
    monkeypatch.setattr(updates, "read_manifest", lambda: __import__("copy").deepcopy(manifest))
    monkeypatch.setattr(updates, "write_manifest",
                        lambda value: (manifest.clear(), manifest.update(__import__("copy").deepcopy(value))))
    _fake_environment(monkeypatch, tmp_path)

    async def build(python, wheel_source, commit, destination, runner):
        path = destination / f"sample_dist-{revisions[commit]}.0-py3-none-any.whl"
        return _write_wheel(path, revisions[commit] + ".0")

    monkeypatch.setattr(updates, "_build_wheel", build)
    installed = []

    async def install(python, wheel, runner):
        _assert_pep427_path(wheel)
        installed.append(Path(wheel))

    monkeypatch.setattr(updates, "_install", install)
    assert asyncio.run(updates.update_one("sample", object(), _revision_module("b" * 40), python=sys.executable)) == "b" * 40
    first_current = Path(manifest["modules"]["sample"]["current"]["wheel"])
    assert first_current.name == "sample_dist-2.0-py3-none-any.whl"
    assert asyncio.run(updates.update_one("sample", object(), _revision_module("c" * 40), python=sys.executable)) == "c" * 40
    second_current = Path(manifest["modules"]["sample"]["current"]["wheel"])
    assert second_current.name == "sample_dist-3.0-py3-none-any.whl"
    assert second_current.parent.name == "c" * 40
    assert asyncio.run(updates.rollback_one("sample", python=sys.executable)) == "b" * 40
    assert Path(manifest["modules"]["sample"]["current"]["wheel"]).parent.name == "b" * 40
    assert len(installed) == 3
    assert all(path.is_file() for path in installed)


def test_failed_install_restores_previous_valid_wheel(tmp_path, monkeypatch):
    source = "https://github.com/example/project"
    manifest = {"format": 1, "modules": {"sample": {
        "current": {"revision": "a" * 40, "source": source}
    }}}
    monkeypatch.setattr(updates, "wheel_dir", lambda key: tmp_path / "wheels" / key)
    monkeypatch.setattr(updates, "_dist_info", lambda entry: ("sample-dist", source, None))
    monkeypatch.setattr(updates, "_wheel_metadata", lambda path: ("sample-dist", "1.0", ()))
    monkeypatch.setattr(updates, "read_manifest", lambda: __import__("copy").deepcopy(manifest))
    monkeypatch.setattr(updates, "write_manifest",
                        lambda value: (manifest.clear(), manifest.update(__import__("copy").deepcopy(value))))
    _fake_environment(monkeypatch, tmp_path)

    async def build(python, wheel_source, commit, destination, runner):
        version = "1" if commit == "a" * 40 else "2"
        return _write_wheel(destination / f"sample_dist-{version}.0-py3-none-any.whl", version + ".0")

    monkeypatch.setattr(updates, "_build_wheel", build)
    attempts = []

    async def install(python, wheel, runner):
        _assert_pep427_path(wheel)
        attempts.append(Path(wheel))
        if len(attempts) == 1:
            raise subprocess.CalledProcessError(1, [python, "-m", "pip", "install", str(wheel)])

    monkeypatch.setattr(updates, "_install", install)
    with pytest.raises(subprocess.CalledProcessError):
        asyncio.run(updates.update_one("sample", object(), _revision_module("b" * 40), python=sys.executable))
    assert len(attempts) == 2
    assert attempts[0].parent.name == "b" * 40
    assert attempts[1].parent.name == "a" * 40
    assert attempts[1].is_file()
    assert manifest["modules"]["sample"]["current"]["revision"] == "a" * 40


def test_pip_installs_wheel_with_pep427_filename(tmp_path):
    wheel = _write_wheel(tmp_path / "tiny_pkg-1.0-py3-none-any.whl")
    target = tmp_path / "installed"
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "--no-deps", "--no-index",
         "--target", str(target), str(wheel)],
        check=True, capture_output=True, text=True,
    )
    result = subprocess.run(
        [sys.executable, "-c", "import tiny_pkg; print(tiny_pkg.VALUE)"],
        check=True, capture_output=True, text=True,
        env={**os.environ, "PYTHONPATH": str(target)},
    )
    assert result.stdout.strip() == "installed from wheel"