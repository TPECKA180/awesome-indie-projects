import pytest


@pytest.fixture(autouse=True)
def isolate_aip_runtime_data(tmp_path, monkeypatch):
    """Prevent tests from overwriting the author's live catalog and status files."""
    monkeypatch.setenv("AIP_DATA_DIRECTORY", str(tmp_path / "isolated-aip-runtime"))
