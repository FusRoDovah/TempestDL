import pytest


@pytest.fixture(autouse=True)
def shared_themes(tmp_path_factory, monkeypatch):
    """Tests never touch the real shared Tempest theme folder (%APPDATA%\\Tempest)."""
    folder = tmp_path_factory.mktemp("tempest")
    monkeypatch.setenv("TEMPEST_DIR", str(folder))
    return folder
