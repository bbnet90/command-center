import asyncio
from pathlib import Path
from subprocess import CompletedProcess
from types import SimpleNamespace

import pytest

from command_center import uninstall as module
from command_center.command_panels import CommandPanel, Processes
from command_center.installer import Environment
from command_center.paths import cache_dir, config_dir, data_dir, state_dir


@pytest.fixture
def files(tmp_path, monkeypatch):
    """A used installation, plus module data that must survive."""
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "DATA"))
    for path in (config_dir() / "config.toml", config_dir() / "modules.d/todo.toml", cache_dir() / "catalog.toml",
                 cache_dir() / "module-versions/budget/a", state_dir() / "state.json",
                 data_dir() / "packages/todo/x/bin/todo", tmp_path / "DATA/todo-cli/tasks.json"):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    return tmp_path


def environment(tmp_path, *, venv=True, pipx=False, managed=False):
    prefix = tmp_path / ("pipx/venvs/command-center" if pipx else "venv") if venv else Path("/usr")
    return Environment(prefix, Path("/usr"), "/x/python", pipx, managed)


def go(env, *, yes=True, code=0, entries=None):
    calls, output = [], []

    async def runner(argv, **kwargs):
        calls.append(argv)
        return CompletedProcess(argv, code, "pip said no", None)

    result = asyncio.run(module.uninstall(yes, entries or {}, env=env, runner=runner,
                                          emit=lambda text, **_: output.append(text)))
    return result, calls, "\n".join(output)


BUDGET = {"budget": SimpleNamespace(name="budget", dist=SimpleNamespace(name="wallet"))}


def test_removes_program_and_own_files_but_keeps_module_data(files):
    code, calls, output = go(environment(files), entries=BUDGET)
    assert code == 0
    assert calls == [["/x/python", "-m", "pip", "uninstall", "-y", "command-center", "wallet"]]
    assert not any(folder.exists() for folder in (config_dir(), cache_dir(), state_dir(), data_dir()))
    assert (files / "DATA/todo-cli/tasks.json").read_text() == "x"
    assert str(files / "venv") in output


def test_pipx_removes_its_whole_environment(files):
    code, calls, _ = go(environment(files, pipx=True), entries=BUDGET)
    assert code == 0 and calls == [["pipx", "uninstall", "command-center"]]


def test_failed_program_removal_deletes_nothing(files):
    code, _, output = go(environment(files), code=1)
    assert code == 1 and "pip said no" in output
    assert (config_dir() / "config.toml").exists() and (data_dir() / "packages/todo/x/bin/todo").exists()


def test_managed_system_python_leaves_the_last_command_to_the_user(files):
    code, calls, output = go(environment(files, venv=False, managed=True))
    assert code == 0 and calls == []
    assert "--break-system-packages command-center" in output.splitlines()[-1]
    assert not config_dir().exists()


def test_windows_cannot_remove_the_running_program(tmp_path):
    assert module.program(environment(tmp_path, pipx=True), [], windows=True).manual


def test_unknown_files_and_module_data_in_own_folders_are_kept(files):
    kept = [data_dir() / "module-data/todo/tasks.json", config_dir() / "notes.txt"]
    for path in kept:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("mine")
    code, _, output = go(environment(files))
    assert code == 0 and all(path.read_text() == "mine" for path in kept)
    assert f"Korundu: {data_dir()}" in output and f"Korundu: {config_dir()}" in output
    assert not (data_dir() / "packages").exists()


def test_symlinked_content_is_unlinked_not_followed(files):
    outside = files / "outside"
    outside.mkdir()
    (outside / "keep").write_text("x")
    (config_dir() / "catalog.local.toml").symlink_to(outside / "keep")
    (cache_dir() / "module-versions/budget/a").unlink()
    (cache_dir() / "module-versions/budget").rmdir()
    (cache_dir() / "module-versions").rmdir()
    (cache_dir() / "module-versions").symlink_to(outside)
    assert go(environment(files))[0] == 0
    assert (outside / "keep").exists()


@pytest.mark.parametrize("answer, removed", [("h", False), ("", False), ("e", True)])
def test_asks_before_removing(files, monkeypatch, answer, removed):
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: True))
    monkeypatch.setattr("builtins.input", lambda _: answer)
    code, calls, _ = go(environment(files), yes=False)
    assert code == 0 and bool(calls) is removed and config_dir().exists() is not removed


def test_needs_yes_without_a_terminal(files, monkeypatch):
    monkeypatch.setattr("sys.stdin", SimpleNamespace(isatty=lambda: False))
    code, calls, _ = go(environment(files), yes=False)
    assert code == 1 and calls == [] and config_dir().exists()


def test_hand_configured_panels_are_not_listed_for_removal(files):
    panel = CommandPanel("mine", ["x"], "Mine", None, 1, Processes())
    _, calls, output = go(environment(files), entries={"mine": panel})
    assert "mine" not in output and calls[0][-1] == "command-center"


def test_command_line_passes_yes(monkeypatch):
    from command_center import cli
    seen = []

    async def fake(yes, entries):
        seen.append(yes)
        return 0

    monkeypatch.setattr(module, "uninstall", fake)
    monkeypatch.setattr(cli, "discover", dict)
    assert asyncio.run(cli.main(["uninstall", "--yes"])) == 0
    assert seen == [True]
