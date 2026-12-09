import json
import sys
from types import SimpleNamespace

import pytest

from command_center.command_panels import CommandPanel, Processes, configured
from command_center.contract import refresh_interval, validate, validate_list
from command_center.managed import entry_from
from command_center.paths import config_dir
from command_center import plugins


def test_valid_and_empty_lists():
    assert validate_list({"rows": [{"text": "Görev", "value": "2", "done": False}]}) == {
        "rows": [{"text": "Görev", "value": "2", "done": False}]
    }
    assert validate_list({"rows": []}) == {"rows": []}


@pytest.mark.parametrize("value", [
    None, [], {"rows": None}, {"rows": "not-a-list"},
    {"rows": [None]}, {"rows": ["text"]}, {"rows": [{}]},
    {"rows": [{"text": ""}]}, {"rows": [{"text": "  "}]},
    {"rows": [{"text": 1}]}, {"rows": [{"text": "ok", "value": 1}]},
    {"rows": [{"text": "ok", "done": 1}]},
])
def test_invalid_list_shapes_are_rejected(value):
    with pytest.raises(ValueError):
        validate_list(value)


def test_list_value_and_row_limits():
    data = validate_list({"rows": [{"text": "first", "value": "v" * 41}, {"text": "second"}]})
    assert len(data["rows"][0]["value"]) == 40
    assert data["rows"][-1] == {"text": "… (kısaltıldı)"}
    data = validate_list({"rows": [{"text": "x" * 301}]})
    assert len(data["rows"][0]["text"]) == 300
    assert data["rows"][-1] == {"text": "… (kısaltıldı)"}
    data = validate_list({"rows": [{"text": str(i)} for i in range(501)]})
    assert len(data["rows"]) == 500
    assert data["rows"][-1] == {"text": "… (kısaltıldı)"}
    with pytest.raises(ValueError):
        validate_list({"rows": [{"text": "ok"} for _ in range(500)] + [{"text": ""}]})


def test_list_control_characters_are_cleaned():
    data = validate_list({"rows": [{"text": "Görev\x00"}]})
    assert data["rows"] == [{"text": "Görev"}]


@pytest.mark.parametrize(("value", "expected"), [
    (5, 5), (3600, 3600), (1, 5), (4000, 3600), (0, 5),
    ("30", None), (True, None), (None, None), (1.5, None),
])
def test_refresh_hint(value, expected):
    assert refresh_interval(value) == expected


def test_refresh_hint_is_preserved_or_ignored_on_blocks_and_lists():
    assert validate({"title": "x", "lines": [], "refresh_seconds": 2})["refresh_seconds"] == 5
    assert "refresh_seconds" not in validate({"title": "x", "lines": [], "refresh_seconds": "10"})
    assert validate_list({"rows": [], "refresh_seconds": 4000})["refresh_seconds"] == 3600
    assert "refresh_seconds" not in validate_list({"rows": [], "refresh_seconds": False})


def test_python_list_entry_point_discovery(monkeypatch):
    entry = SimpleNamespace(name="sample", dist=SimpleNamespace(name="sample-package"),
                             load=lambda: lambda: {"rows": [{"text": "ok"}]})
    monkeypatch.setattr(plugins, "configured", lambda processes=None: ({}, []))
    monkeypatch.setattr("importlib.metadata.entry_points",
                        lambda *, group: [entry] if group in ("command_center.panels", "command_center.lists") else [])
    assert plugins.list_providers() == ["sample"]
    result = plugins.inspect_list(entry)
    assert result.data == {"rows": [{"text": "ok"}]}
    assert result.error is None


def test_python_list_reader_captures_output_and_errors(monkeypatch):
    entry = SimpleNamespace(load=lambda: lambda: print("noise") or {"rows": []})
    result = plugins.inspect_list(entry)
    assert result.data == {"rows": []}
    assert result.stdout == "noise\n"
    broken = SimpleNamespace(load=lambda: lambda: {"rows": [{"text": ""}]})
    assert "ValueError" in plugins.inspect_list(broken).error


def _command(code, *, list_code=None, timeout=1):
    argv = [sys.executable, "-c", code]
    listing = [sys.executable, "-c", list_code] if list_code is not None else argv
    return CommandPanel("sample", argv, "Başlık", None, timeout, Processes(), list_argv=listing)


def test_command_read_list():
    entry = _command("pass", list_code="import json;print(json.dumps({'rows':[{'text':'todo'}]}))")
    assert entry.read_list() == {"rows": [{"text": "todo"}]}


@pytest.mark.parametrize(("code", "message"), [
    ("import time;time.sleep(5)", "zaman aşımına uğradı"),
    ("print('x' * 70000)", "64 KiB sınırını aştı"),
])
def test_command_read_list_limits(code, message):
    entry = _command("pass", list_code=code)
    with pytest.raises((TimeoutError, ValueError), match=message):
        entry.read_list()


def test_manual_command_list_config_and_legacy_config(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    root = config_dir()
    root.mkdir(parents=True)
    (root / "config.toml").write_text(
        '[[command_panel]]\nid="with-list"\npanel=["echo","panel"]\nlist=["echo","list"]\n'
        '[[command_panel]]\nid="legacy"\npanel=["echo","panel"]\n'
    )
    entries, errors = configured()
    assert not errors
    assert entries["with-list"].list_argv == ["echo", "list"]
    assert entries["legacy"].list_argv is None
    monkeypatch.setattr("importlib.metadata.entry_points", lambda *, group: [])
    assert plugins.list_providers() == ["with-list"]


def test_invalid_manual_list_argv_is_rejected(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    root = config_dir()
    root.mkdir(parents=True)
    (root / "config.toml").write_text(
        '[[command_panel]]\nid="bad"\npanel=["echo"]\nlist=["-bad"]\n'
    )
    entries, errors = configured()
    assert "bad" not in entries
    assert any("command_panel[1]" in error for error in errors)


def test_managed_entry_list_and_legacy_record(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    base = {
        "installation": "a" * 32, "panel": ["probe", "panel"], "open": ["probe"],
        "title": "Probe",
    }
    old = entry_from(base, "sample", Processes())
    assert old.list_argv is None
    current = entry_from({**base, "list": ["probe", "list"]}, "sample", Processes())
    assert current.list_argv[-1:] == ["list"]


def test_list_read_does_not_create_core_data_or_config(monkeypatch, tmp_path):
    config = tmp_path / "config"
    data = tmp_path / "data"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("XDG_DATA_HOME", str(data))
    entry = _command("pass", list_code="import json;print(json.dumps({'rows':[]}))")
    assert entry.read_list() == {"rows": []}
    assert not config.exists()
    assert not data.exists()


def test_modules_d_list_and_legacy_records_load(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    records = config_dir() / "modules.d"
    records.mkdir(parents=True)
    common = 'installation = "' + "a" * 32 + '"\ntitle = "Probe"\npanel = ["probe", "panel"]\nopen = ["probe"]\n'
    (records / "listed.toml").write_text(common + 'list = ["probe", "list"]\n')
    (records / "legacy.toml").write_text(common)
    entries, errors = configured()
    assert not errors
    assert entries["listed"].list_argv[-1:] == ["list"]
    assert entries["legacy"].list_argv is None
