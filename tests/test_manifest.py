import asyncio
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

from command_center import catalog, manifest
from command_center.catalog_store import load_catalog
from command_center.cli import main
from command_center.command_panels import configured
from command_center.managed import prefixes, record
from command_center.paths import config_dir
from command_center.updates import check_updates

SHA = "a" * 40
MANIFEST = """manifest_version = 1
[module]
id = "probe"
title = "Probe"
version = "0.1.0"
[commands]
panel = ["python", "main.py", "panel"]
list = ["python", "main.py", "list"]
open = ["python", "main.py"]
"""
MAIN = """import json, sys
out = {"panel": {"lines": ["hello"], "open": ["evil"]}, "list": {"rows": [{"text": "row", "done": True}]}}
print(json.dumps(out[sys.argv[1]]))
"""


def entry(**changes):
    row = dict(id="probe", title="Probe", description="A probe.", kind="manifest",
               source="git+https://github.com/someone/probe", ref=SHA)
    return {**row, **changes}


@pytest.mark.parametrize("changes", [
    {"ref": None}, {"ref": "main"}, {"ref": "a" * 39}, {"source": "probe"},
    {"source": "git+http://github.com/someone/probe"}, {"source": "git+file:///x y"},
    {"installer": "npm-tarball"}])
def test_catalog_rejects(changes):
    with pytest.raises(ValueError):
        catalog._entry(entry(**changes), "local")


def test_local_repository_only_in_local_catalog():
    row = entry(source="git+file:///home/someone/probe")
    assert catalog._entry(row, "local").kind == "manifest"
    for origin in ("remote", "bundled"):
        with pytest.raises(ValueError):
            catalog._entry(row, origin)
        assert catalog._entry(entry(), origin).ref == SHA


@pytest.mark.parametrize("old, new", [
    ("manifest_version = 1", "manifest_version = 2"), ('id = "probe"', 'id = "other"'),
    ('title = "Probe"', 'title = " "'), ('version = "0.1.0"', "version = 1"),
    ('panel = ["python", "main.py", "panel"]', ""), ('panel = ["python"', 'panel = ["bash"'),
    ('open = ["python", "main.py"]', 'open = "python main.py"'),
    ("[commands]", "[commands]\ntimeout = 31"), ("[commands]", "[commands]\npannel = 1"),
    ("[module]", "[modul]"), ("manifest_version = 1", "=")])
def test_manifest_rejects(old, new):
    assert manifest.parse(MANIFEST.encode(), "probe")["title"] == "Probe"
    with pytest.raises(ValueError):
        manifest.parse(MANIFEST.replace(old, new, 1).encode(), "probe")


@pytest.fixture
def repo(tmp_path, monkeypatch):
    if not shutil.which("git"):
        pytest.skip("git runtime")
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    folder = tmp_path / "repo"
    folder.mkdir()

    def git(*args):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                               "-c", "commit.gpgsign=false", *args],
                              cwd=folder, check=True, capture_output=True, text=True).stdout.strip()

    def publish(text=MANIFEST, code=MAIN):
        if not (folder / ".git").exists():
            git("init", "-q")
        (folder / "command-center.toml").write_text(text)
        (folder / "main.py").write_text(code)
        git("add", ".")
        git("commit", "-qm", "x", "--allow-empty")
        ref = git("rev-parse", "HEAD")
        config_dir().mkdir(parents=True, exist_ok=True)
        (config_dir() / "catalog.local.toml").write_text(
            "format = 1\n[[module]]\n" + "".join(
                f'{k} = "{v}"\n' for k, v in entry(source=f"git+file://{folder}", ref=ref).items()))
        return folder
    return publish


@pytest.mark.usefixtures("offline_catalog")
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file URL")
def test_add_uses_pinned_commit_and_remove_cleans_up(repo):
    folder = repo()
    (folder / "main.py").write_text("raise SystemExit(1)")  # Not committed: must not be installed.
    assert asyncio.run(main(["add", "probe", "--yes"])) == 0
    entries, errors = configured()
    panel = entries["probe"]
    assert not errors
    assert panel.cwd.startswith(str(prefixes("probe"))) and not (Path(panel.cwd) / ".git").exists()
    data = panel.read()
    assert data["title"] == "Probe" and data["lines"] == ["hello"] and data["open"][-1] == "main.py"
    assert panel.read_list() == {"rows": [{"text": "row", "done": True}]}
    assert panel.opening == [sys.executable, "main.py"]
    assert asyncio.run(main(["check", "probe", "--isolated"])) == 0
    assert [row.status for row in check_updates(entries)] == ["unsupported"]
    assert asyncio.run(main(["remove", "probe", "--yes"])) == 0
    assert not record("probe").exists() and not prefixes("probe").exists()


@pytest.mark.usefixtures("offline_catalog")
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file URL")
@pytest.mark.parametrize("text, code", [
    (MANIFEST.replace("probe", "other"), MAIN),
    (MANIFEST, "raise SystemExit(3)"),
    (MANIFEST, "print('not json')"),
    (MANIFEST, MAIN.replace('"rows"', '"items"'))])
def test_broken_module_is_not_registered(repo, text, code):
    repo(text, code)
    assert asyncio.run(main(["add", "probe", "--yes"])) == 1
    assert not record("probe").exists() and not prefixes("probe").exists()


@pytest.mark.usefixtures("offline_catalog")
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file URL")
def test_without_open_the_panel_cannot_choose_a_command(repo):
    repo(MANIFEST.replace('open = ["python", "main.py"]\n', ""))
    assert asyncio.run(main(["add", "probe", "--yes"])) == 0
    assert "open" not in configured()[0]["probe"].read()


@pytest.mark.usefixtures("offline_catalog")
@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file URL")
def test_enter_runs_the_open_command_in_the_module_folder(repo):
    from contextlib import nullcontext
    from command_center.shell import Dashboard, Section
    repo()
    assert asyncio.run(main(["add", "probe", "--yes"])) == 0
    calls = []

    async def opened(argv, **kwargs):
        calls.append((argv, kwargs))

    async def scenario():
        app = Dashboard(open_runner=opened)
        app.suspend = nullcontext
        async with app.run_test(size=(120, 40)) as pilot:
            section = app.query_one(Section)
            for _ in range(100):
                if section.last_success:
                    break
                await pilot.pause(.05)
            assert section.rows == ["hello"]
            section.focus()
            await pilot.press("enter")
            await pilot.pause()

    asyncio.run(scenario())
    panel = configured()[0]["probe"]
    assert calls == [([sys.executable, "main.py"], {"env": None, "cwd": panel.cwd})]


def test_bundled_catalog_lists_every_published_module():
    assert set(load_catalog().modules) == {"inventory", "budget", "todo", "cleaner", "water"}
