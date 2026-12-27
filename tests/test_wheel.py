import asyncio
from dataclasses import replace
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

import pytest

from command_center import managed, updates, wheel
from command_center.catalog_store import Catalog, load_catalog
from command_center.command_panels import configured
from command_center.installer import manage

pytestmark = pytest.mark.skipif(os.name == "nt", reason="pip-wheel is POSIX only")
SOURCE = "https://github.com/owner/repo/releases/download/1.2.0/probe-1.2.0-py3-none-any.whl"
DESCRIPTOR = dict(format=1, id="probe", version="1.2.0", kind="command", title="Probe",
                  panel=["probe", "panel"], open=["probe"], list=["probe", "items"])


def build(descriptor=DESCRIPTOR, requires="", script="probe"):
    """A real wheel, so pip and the console script are exercised without a network."""
    code = f"def main():\n    print({json.dumps(descriptor)!r})\n"
    files = {
        "probe.py": code,
        "probe-1.2.0.dist-info/METADATA":
            f"Metadata-Version: 2.1\nName: probe\nVersion: 1.2.0\n{requires}\n",
        "probe-1.2.0.dist-info/WHEEL":
            "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        "probe-1.2.0.dist-info/entry_points.txt": f"[console_scripts]\n{script} = probe:main\n",
    }
    files["probe-1.2.0.dist-info/RECORD"] = "".join(f"{name},,\n" for name in files)
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    return stream.getvalue()


def damaged(content, flip=False):
    """A zip whose METADATA is not text, or whose compressed bytes are corrupt."""
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("probe-1.2.0.dist-info/METADATA", content)
    data = bytearray(stream.getvalue())
    if flip:
        start = 30 + len("probe-1.2.0.dist-info/METADATA")
        data[start:start + 4] = b"\xff" * 4
    return bytes(data)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    template = load_catalog().modules["todo"]

    def prepare(data):
        async def download(source, emit=None):
            return data
        monkeypatch.setattr(managed, "download", download)
        return replace(template, id="probe", executable="probe", source=SOURCE, installer="pip-wheel",
                       sha256=hashlib.sha256(data).hexdigest())
    return prepare


async def run(argv, **kwargs):
    return subprocess.run(argv, **kwargs)


def assert_nothing_left():
    assert not managed.record("probe").exists()
    assert not managed.prefixes("probe").exists()


def test_add_and_remove(setup, tmp_path):
    item = setup(build())
    other = managed.prefixes("probe") / "other-installation"
    other.mkdir(parents=True)
    user_file = tmp_path / "home-config" / "probe.toml"
    user_file.parent.mkdir()
    user_file.write_text("keep")
    calls, said = [], []

    async def runner(argv, **kwargs):
        calls.append(argv)
        return subprocess.run(argv, **kwargs)

    catalog = Catalog({"probe": item}, None)
    assert asyncio.run(manage("add", "probe", True, {}, runner=runner, emit=lambda text, **_: said.append(text),
                              catalog=catalog)) == 0
    assert any("PyPI" in text for text in said)
    prefix = next(p for p in managed.prefixes("probe").iterdir() if p != other)
    assert calls[0] == [sys.executable, "-I", "-m", "venv", str(prefix)]
    assert calls[1][0] == str(prefix / "bin" / "python") and "--only-binary=:all:" in calls[1]

    entry = configured()[0]["probe"]
    assert entry.managed and entry.argv == [str(prefix / "bin" / "probe"), "panel"]
    assert entry.list_argv[-1] == "items"
    with pytest.raises(ValueError, match="zaten"):
        asyncio.run(wheel.install(item, run))
    assert updates.check_updates({"probe": entry}, catalog)[0].status == "unsupported"

    assert asyncio.run(manage("remove", "probe", True, {"probe": entry}, emit=lambda *a, **k: None)) == 0
    assert "probe" not in configured()[0]
    assert list(managed.prefixes("probe").iterdir()) == [other]
    assert user_file.read_text() == "keep"


@pytest.mark.parametrize(("data", "reason"), [
    (build(DESCRIPTOR | {"version": "9"}), "tarifi"),
    (build(DESCRIPTOR | {"open": ["other"]}), "komutu katalogla"),
    (build(DESCRIPTOR | {"list": ["other"]}), "liste"),
    (build(script="different"), "Pakette probe komutu yok"),
    (build(requires="Requires-Python: >=99\n"), "pip kurulumu başarısız.*Python"),
])
def test_rejected_package_leaves_nothing(setup, data, reason):
    item = setup(data)
    with pytest.raises(ValueError, match=f"(?s){reason}"):
        asyncio.run(wheel.install(item, run))
    assert_nothing_left()


@pytest.mark.parametrize("data", [b"not a zip", build()[:200], damaged(b"\xff\xfe"),
                                  damaged(b"Version: 1.2.0\n" * 50, flip=True)])
def test_broken_wheel_is_never_installed(setup, data):
    with pytest.raises(ValueError, match="Paket içeriği geçersiz"):
        asyncio.run(wheel.install(setup(data), lambda *a, **k: pytest.fail("unexpected process")))
    assert_nothing_left()


def test_wrong_digest_runs_nothing(setup):
    item = replace(setup(build()), sha256="0" * 64)
    with pytest.raises(ValueError, match="SHA-256"):
        asyncio.run(wheel.install(item, lambda *a, **k: pytest.fail("unexpected process")))
    assert_nothing_left()


@pytest.mark.parametrize("failing", ["venv", "pip"])
@pytest.mark.parametrize("interrupted", [False, True])
def test_failed_or_interrupted_step_leaves_nothing(setup, failing, interrupted):
    item = setup(build())

    async def runner(argv, **kwargs):
        if argv[3] != failing:
            return subprocess.CompletedProcess(argv, 0, "", "")
        if interrupted:
            raise KeyboardInterrupt
        return subprocess.CompletedProcess(argv, 1, "", "reason from the tool")

    with pytest.raises(KeyboardInterrupt if interrupted else ValueError,
                       match=None if interrupted else "reason from the tool"):
        asyncio.run(wheel.install(item, runner))
    assert_nothing_left()


def test_windows_is_refused_before_download(setup, monkeypatch):
    item = setup(build())
    monkeypatch.setattr(managed, "download", lambda *a: pytest.fail("unexpected download"))
    with monkeypatch.context() as patch:
        patch.setattr(wheel.os, "name", "nt")
        with pytest.raises(ValueError, match="Windows"):
            asyncio.run(wheel.install(item, run))
