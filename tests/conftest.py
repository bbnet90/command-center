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


@pytest.fixture
def offline_catalog(monkeypatch):
    """For tests that run `command-center add`: the catalog download fails as without internet."""
    from command_center import catalog_store
    monkeypatch.setattr(catalog_store, "refresh_result",
                        lambda *a, **kw: catalog_store.RefreshResult(catalog_store.Status.OFFLINE))


@pytest.fixture(autouse=True)
def mock_mpris(monkeypatch):
    """Mock MPRIS so tests never talk to the real session bus."""
    import command_center.now_playing as now_playing_module

    async def mock_get_mpris_info():
        return None

    monkeypatch.setattr(now_playing_module, "_get_mpris_info", mock_get_mpris_info)
