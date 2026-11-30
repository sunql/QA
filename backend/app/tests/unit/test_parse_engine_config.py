"""Contract tests for the batch-2b-i ``PARSE_*`` config keys.

Only defaults + env override contract live here: no code reads these keys yet
(Task 3 wires the worker/client).  The sidecar reads the same env names for its
own budget layer, so the two layers must agree on names and defaults.

**终审 F4**：这几个键的**生效范围 = 异步 Worker 管线**
（``DOCUMENT_ASYNC_ENABLED=true``）。默认上传路径
（``POST /upload`` → ``RagService.ingestDocument`` → 同步 ``parse_document``）
**不读**它们 ⇒ 只设 ``PARSE_ENGINE_URL`` 而不开异步开关 = 开关空转。
下面用一条断言把这个前提钉住。
"""

from app.config import Settings


def test_parse_engine_defaults_match_design():
    settings = Settings(_env_file=None)

    # Empty URL = current behavior, deployed as a gray-release switch.
    assert settings.parseEngineUrl == ""
    # 2026-11-30 对决胜者 = PaddleOCR（**待签核**）；URL 空仍为灰度开关，
    # 默认名不改变行为。
    assert settings.parseEngineName == "paddle"
    assert settings.parsePageTimeoutS == 20
    assert settings.parseDocTimeoutS == 600
    assert settings.parseMaxPages == 400
    assert settings.parseDpi == 150


def test_parse_engine_switch_is_a_no_op_without_async_worker():
    """默认（异步关）时即便设了 ``PARSE_ENGINE_URL``，默认上传路径也不走引擎。

    终审 F4：``PARSE_ENGINE_*`` 只被 ``document_worker`` 的逐页路由读取；
    ``POST /upload`` → ``RagService.ingestDocument`` → 同步 ``parse_document``
    完全不读这两个键 ⇒ **只设 URL 而不开 ``DOCUMENT_ASYNC_ENABLED`` 什么都不会变**。
    这条断言把这个前提钉在测试里（防止有人误以为 URL 一个键就够了）。
    """

    settings = Settings(_env_file=None)

    # 前提：异步管线默认**关** ⇒ 默认上传路径不经 worker ⇒ 不经 sidecar。
    assert settings.documentAsyncEnabled is False
    # URL 默认空 ⇒ 即便开了异步也走现状路径（双开关缺一不可）。
    assert settings.parseEngineUrl == ""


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
