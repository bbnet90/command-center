import pytest


@pytest.fixture(autouse=True)
def isolated_xdg(tmp_path, monkeypatch):
    for name in ("CONFIG", "CACHE", "STATE"):
        monkeypatch.setenv(f"XDG_{name}_HOME", str(tmp_path / name))


@pytest.fixture(autouse=True)
def block_network(monkeypatch):
    import socket

    def blocked(*args, **kwargs):
        pytest.fail("Unexpected network request")

    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(socket.socket, "connect", blocked)


@pytest.fixture(autouse=True)
def mock_mpris(monkeypatch):
    """Mock MPRIS and D-Bus calls to prevent network access in tests."""
    import command_center.now_playing as now_playing_module

    async def mock_get_mpris_info():
        return None

    def mock_dbus_session_available():
        return False

    monkeypatch.setattr(
        "command_center.now_playing._get_mpris_info",
        lambda: None
    )
    monkeypatch.setattr(
        "command_center.now_playing._dbus_session_available",
        lambda: False
    )
