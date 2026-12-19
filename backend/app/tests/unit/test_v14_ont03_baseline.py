"""ONT-03 · V1.4 T05 基线绑定的**纯逻辑**单测（零 IO、零 DB）。

被测对象：`app.services.semantic_release_baseline`。

⚠️ 为什么单独一个文件：基线判定是「旧批准能不能覆盖新基线」的**唯一**判据，
必须能被逐条钉住（不依赖数据库 ⇒ 快、可复算）。
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio

from app.services.semantic_release_baseline import (
    BASELINE_DRIFTED,
    BASELINE_MATCHED,
    BASELINE_UNBOUND,
    CHECK_BASELINE_MATCH,
    baselineCheck,
    decideBaseline,
)
from app.services.semantic_release_check_types import RESULT_FAIL, RESULT_PASS


# ---------------------------------------------------------------------------
# 覆写 unit/conftest.py 的 autouse DB 夹具：本文件不碰数据库。
# ---------------------------------------------------------------------------


@pytest.fixture()
def dbSession() -> Any:
    """覆写 conftest autouse dbSession —— 本文件不用 DB。"""
    return None


@pytest_asyncio.fixture()
async def seedEngine() -> Any:
    """覆写 conftest autouse seedEngine —— 本文件不用 DB。"""
    return None


@pytest_asyncio.fixture()
async def warmBusinessObjectRegistry() -> Any:
    """覆写 conftest autouse warmBusinessObjectRegistry —— 无需 DB 的 no-op。"""
    yield


@pytest_asyncio.fixture()
async def warmFeatureRuleRegistry() -> Any:
    """覆写 conftest autouse warmFeatureRuleRegistry —— 无需 DB 的 no-op。"""
    yield


class TestDecideBaseline:
    """基线判定的三条口径。"""

    def test_未绑定基线不阻断(self) -> None:
        """手工草稿路径：没有审批基线 ⇒ 不阻断（但**如实标注**未绑定）。"""
        decision = decideBaseline(boundBaseReleaseId=None, currentActiveReleaseId=7)

        assert decision.state == BASELINE_UNBOUND
        assert decision.ok is True
        assert decision.blocksActivation is False
        assert "未绑定" in decision.detail()

    def test_基线与当前生效一致放行(self) -> None:
        decision = decideBaseline(boundBaseReleaseId=7, currentActiveReleaseId=7)

        assert decision.state == BASELINE_MATCHED
        assert decision.ok is True
        assert decision.blocksActivation is False
        assert "#7" in decision.detail()

    def test_基线漂移阻断(self) -> None:
        """**核心回归**：旧批准（基于 V1）不得覆盖新基线（当前生效 V2）。"""
        decision = decideBaseline(boundBaseReleaseId=1, currentActiveReleaseId=2)

        assert decision.state == BASELINE_DRIFTED
        assert decision.ok is False
        assert decision.blocksActivation is True
        assert "基线已漂移" in decision.detail()

    def test_基线存在但当前无生效发布也阻断(self) -> None:
        """候选声称基于某一版，而那一版已不是当前生效版本 ⇒ 基线漂移。"""
        decision = decideBaseline(boundBaseReleaseId=1, currentActiveReleaseId=None)

        assert decision.state == BASELINE_DRIFTED
        assert decision.blocksActivation is True
        assert "（无）" in decision.detail()


class TestBaselineCheck:
    """基线判定落成校验项（证据先行 ⇒ 可查）。"""

    def test_漂移落成_FAIL行(self) -> None:
        decision = decideBaseline(boundBaseReleaseId=1, currentActiveReleaseId=2)
        check = baselineCheck(decision)

        assert check.code == CHECK_BASELINE_MATCH
        assert check.result == RESULT_FAIL
        assert check.severity == "ERROR"

    def test_一致落成_PASS行(self) -> None:
        decision = decideBaseline(boundBaseReleaseId=1, currentActiveReleaseId=1)
        check = baselineCheck(decision)

        assert check.code == CHECK_BASELINE_MATCH
        assert check.result == RESULT_PASS
