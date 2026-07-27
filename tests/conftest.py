from __future__ import annotations

import pytest

from reel_pipeline.models import reset_engine_for_tests


@pytest.fixture(autouse=True)
def isolated_runtime(tmp_path, monkeypatch):
    monkeypatch.setenv("REELMD_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("REELMD_OUTPUT_DIR", str(tmp_path / "output"))
    monkeypatch.delenv("PUBLIC_BASE_URL", raising=False)
    reset_engine_for_tests()
    yield tmp_path
    reset_engine_for_tests()
