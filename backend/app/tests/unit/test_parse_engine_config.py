"""Contract tests for the batch-2b-i ``PARSE_*`` config keys.

Only defaults + env override contract live here: no code reads these keys yet
(Task 3 wires the worker/client).  The sidecar reads the same env names for its
own budget layer, so the two layers must agree on names and defaults.
"""

from app.config import Settings


def test_parse_engine_defaults_match_design():
    settings = Settings(_env_file=None)

    # Empty URL = current behavior, deployed as a gray-release switch.
    assert settings.parseEngineUrl == ""
    # 2026-11-30 对决胜者 = PaddleOCR；URL 空仍为灰度开关，默认名不改变行为。
    assert settings.parseEngineName == "paddle"
    assert settings.parsePageTimeoutS == 20
    assert settings.parseDocTimeoutS == 600
    assert settings.parseMaxPages == 400
    assert settings.parseDpi == 150


def test_parse_engine_env_overrides(monkeypatch):
    monkeypatch.setenv("PARSE_ENGINE_URL", "http://parse-engine:8100")
    monkeypatch.setenv("PARSE_ENGINE_NAME", "paddle")
    monkeypatch.setenv("PARSE_PAGE_TIMEOUT_S", "25")
    monkeypatch.setenv("PARSE_DOC_TIMEOUT_S", "900")
    monkeypatch.setenv("PARSE_MAX_PAGES", "500")
    monkeypatch.setenv("PARSE_DPI", "200")

    settings = Settings(_env_file=None)

    assert settings.parseEngineUrl == "http://parse-engine:8100"
    assert settings.parseEngineName == "paddle"
    assert settings.parsePageTimeoutS == 25
    assert settings.parseDocTimeoutS == 900
    assert settings.parseMaxPages == 500
    assert settings.parseDpi == 200
