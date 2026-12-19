import json

import pytest

from command_center.catalog import parse, valid_source


SOURCE = "https://github.com/owner/repo/releases/download/v1.2.3/supurge-0.1.0-py3-none-any.whl"
BASE = {
    "id": "cleaner",
    "title": "Süpürge",
    "description": "Cleaner command",
    "kind": "command",
    "installer": "pip-wheel",
    "source": SOURCE,
    "sha256": "a" * 64,
    "executable": "supurge",
}


def parse_row(row):
    text = "format = 1\n[[module]]\n" + "".join(
        f"{key} = {json.dumps(value)}\n" for key, value in row.items()
    )
    invalid = {}
    modules, _ = parse(text.encode(), invalid=invalid)
    return modules, invalid


def test_accepts_valid_pip_wheel_entry():
    modules, invalid = parse_row(BASE)
    assert modules["cleaner"].installer == "pip-wheel"
    assert modules["cleaner"].source == SOURCE
    assert not invalid


def test_pip_wheel_source_bypasses_valid_source_check():
    assert not valid_source(SOURCE)
    modules, _ = parse_row(BASE)
    assert "cleaner" in modules


@pytest.mark.parametrize("change", [
    {"installer": "unknown"},
    {"kind": "panel"},
    {"ref": "v1.2.3"},
])
def test_rejects_invalid_installer_kind_or_ref(change):
    row = BASE | change
    _, invalid = parse_row(row)
    assert "cleaner" not in invalid or invalid["cleaner"] == "installer, kind veya ref geçersiz"
    if change.get("installer") == "unknown" or change.get("kind") == "panel" or "ref" in change:
        assert invalid["cleaner"] == "installer, kind veya ref geçersiz"


@pytest.mark.parametrize("source", [
    "http://github.com/owner/repo/releases/download/v1/file.whl",
    "https://example.test/owner/repo/releases/download/v1/file.whl",
    "https://github.com/owner/repo/releases/other/v1/file.whl",
    "https://github.com/owner/repo/releases/download/v1/file.tgz",
])
def test_rejects_invalid_pip_wheel_source(source):
    _, invalid = parse_row(BASE | {"source": source})
    assert invalid["cleaner"] == "kaynak HTTPS GitHub release adresi olmalı"


@pytest.mark.parametrize("sha256", [None, "A" * 64, "abc", "g" * 64])
def test_rejects_invalid_pip_wheel_sha256(sha256):
    row = BASE.copy()
    if sha256 is None:
        del row["sha256"]
    else:
        row["sha256"] = sha256
    _, invalid = parse_row(row)
    assert invalid["cleaner"] == "sha256 64 küçük onaltılık karakter olmalı"


@pytest.mark.parametrize("executable", [None, "../supurge", "HasSpace", ""])
def test_rejects_invalid_pip_wheel_executable(executable):
    row = BASE.copy()
    if executable is None:
        del row["executable"]
    else:
        row["executable"] = executable
    _, invalid = parse_row(row)
    assert invalid["cleaner"] == "executable geçerli komut adı olmalı"
