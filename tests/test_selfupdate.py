import asyncio
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest
from textual.widgets import OptionList, RichLog

from command_center import catalog_store, selfupdate
from command_center.catalog import AppRelease, Module, app_release
from command_center.catalog_screen import APP, Confirmation
from command_center.installer import Environment
from command_center.shell import Dashboard
from tests.test_shell import panel, setup, until

REF = "a" * 40
NEW = AppRelease("0.10.0", REF, 210_000)


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    monkeypatch.setattr(selfupdate, "version", lambda: "0.9.1")
    monkeypatch.setattr(selfupdate, "source_folder", lambda: None)


def environment(*, venv=True, pipx=False, managed=False):
    prefix = Path("/h/pipx/venvs/command-center" if pipx else "/h/venv") if venv else Path("/usr")
    return Environment(prefix, Path("/usr"), "/x/python", pipx, managed)


def go(release=NEW, *, env=None, agree=True, code=0, reported="0.10.0"):
    calls, output = [], []

    async def runner(argv, **kwargs):
        calls.append(argv)
        return CompletedProcess(argv, code, f"command-center {reported}\n")

    async def confirm():
        return agree

    done = asyncio.run(selfupdate.update(release, runner, output.append, confirm, env=env or environment()))
    return done, calls, "\n".join(output)


@pytest.mark.parametrize("release, badge, detail", [
    (NEW, "güncelleme var", "0.9.1 → 0.10.0 | 210.0 KB"),
    (AppRelease("0.9.1", REF, 210_000), "güncel", "Kurulu sürüm: 0.9.1 | 210.0 KB"),
    (AppRelease("0.9", REF), "güncel", "Kurulu sürüm: 0.9.1"),
    (None, "", "Kurulu sürüm: 0.9.1 · güncelleme bilgisi yok")])
def test_row_text(release, badge, detail):
    assert selfupdate.describe(release) == (badge, detail)


@pytest.mark.parametrize("table, valid", [
    (f'version = "0.4.2"\nref = "{REF}"\nsize = 5', True),
    (f'version = "0.4.2"\nref = "{REF}"\nsize = "big"', True),
    ('version = "0.4.2"\nref = "main"', False),
    (f'version = "0.4.2; rm"\nref = "{REF}"', False),
    (f'version = 4\nref = "{REF}"', False)])
def test_app_table(table, valid):
    assert (app_release(f"format = 1\n[app]\n{table}\n".encode()) is not None) is valid
    assert app_release(b"format = 1\napp = 3\n") is None


def test_a_local_catalog_cannot_offer_an_app_update():
    from command_center.paths import config_dir
    config_dir().mkdir(parents=True)
    (config_dir() / "catalog.local.toml").write_text(f'format = 1\n[app]\nversion = "99.0"\nref = "{REF}"\n')
    assert catalog_store.load_catalog().app is None


def test_updates_to_the_pinned_commit_and_checks_the_result():
    done, calls, output = go()
    assert done and "yeniden aç" in output
    assert calls == [["/x/python", "-m", "pip", "install", "--upgrade", f"{selfupdate.SOURCE}@{REF}"],
                     ["/x/python", "-m", "command_center", "--version"]]


def test_pipx_installation_is_updated_through_pipx():
    assert go(env=environment(pipx=True))[1][0][:5] == ["pipx", "runpip", "command-center", "install", "--upgrade"]


@pytest.mark.parametrize("options, text", [
    (dict(agree=False), "iptal"), (dict(release=None), "bilgisi yok"),
    (dict(release=AppRelease("0.9.1", REF)), "güncel: 0.9.1"),
    (dict(env=environment(venv=False, managed=True)), "--break-system-packages")])
def test_nothing_runs_without_a_reason_and_consent(options, text):
    done, calls, output = go(**options)
    assert not done and calls == [] and text in output


def test_failed_or_unverified_update_is_reported():
    assert "başarısız" in go(code=1)[2]
    done, _, output = go(reported="0.9.1")
    assert not done and "doğrulanamadı" in output


def test_editable_installation_is_left_alone(monkeypatch):
    monkeypatch.setattr(selfupdate, "source_folder", lambda: "/home/me/my code")
    done, calls, output = go()
    assert not done and calls == [] and "git -C '/home/me/my code' pull" in output


def test_windows_leaves_the_command_to_the_user():
    assert selfupdate.command(environment(pipx=True), NEW, windows=True)[1]


def test_first_row_of_the_module_list_updates_the_app(monkeypatch):
    setup(monkeypatch, [panel("a")])
    item = Module("demo", "Demo", "Tanım", "panel", "demo-pkg")
    monkeypatch.setattr(catalog_store, "load_catalog", lambda: catalog_store.Catalog({"demo": item}, None, app=NEW))
    monkeypatch.setattr(selfupdate.Environment, "current", classmethod(lambda cls: environment()))
    calls = []

    async def run(argv, emit, **kwargs):
        calls.append(argv)
        return SimpleNamespace(returncode=0, stdout="command-center 0.10.0")

    async def exercise():
        app = Dashboard(runner=run)
        async with app.run_test() as p:
            await p.press("m")
            await p.pause()
            modal = app.screen
            options = modal.query_one(OptionList)
            row = options.get_option_at_index(0)
            assert row.id == APP and "0.9.1 → 0.10.0 | 210.0 KB" in row.prompt.plain
            assert options.highlighted == 1  # Enter does not start an app update by accident.
            await p.press("up", "x", "b")
            assert not modal.busy and app.screen is modal
            for key in ("enter", "u"):
                calls.clear()
                await p.press(key)
                await until(lambda: isinstance(app.screen, Confirmation))
                await p.press("y")
                await until(lambda: not modal.busy)
                assert len(calls) == 2
                assert any("yeniden aç" in strip.text for strip in modal.query_one(RichLog).lines)
                assert modal.selection() == APP
    asyncio.run(exercise())
