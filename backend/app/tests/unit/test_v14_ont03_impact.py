"""ONT-03 · V1.4 T04 影响面评估的**纯逻辑**单测（零 IO、零 DB）。

被测对象：`app.services.ontology_impact_service` 的纯函数部分：

- ``redactForActor``：**服务端裁剪**（不删除条目语义，只换可见集合）；
- ``impactCheck``：结论落成校验项（阻断只在服务端）；
- ``_changedClassNames``：按**稳定字段键**取变更涉及的类（属性变更也算）。

⚠️ 覆写 ``unit/conftest.py`` 的 autouse DB 夹具：本文件**不碰数据库**。
"""

from __future__ import annotations

from typing import Any

import pytest
import pytest_asyncio

from app.services.ontology_impact_service import (
    CHECK_IMPACT_ASSESSMENT,
    DIMENSION_LISTS,
    STATE_IMPACTED,
    STATE_INCOMPLETE,
    STATE_TRUNCATED,
    STATE_UNKNOWN,
    STATE_VERIFIED_NO_IMPACT,
    ImpactAssessment,
    ImpactItem,
    _changedClassNames,
    impactCheck,
    redactForActor,
)
from app.services.semantic_release_check_types import RESULT_FAIL, RESULT_PASS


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


def _assessment(**overrides: Any) -> ImpactAssessment:
    base: dict[str, Any] = {
        "state": STATE_IMPACTED,
        "coveredDimensions": ("OBJECTS", "METRICS", "RELATIONS"),
        "pendingDimensions": (DIMENSION_LISTS,),
        "items": (
            ImpactItem(
                kind="OBJECT",
                key="PUR_ORDER",
                label="采购订单明细",
                path="/business-objects/PUR_ORDER",
                classNames=("PurOrder",),
                ownerObjectCodes=("PUR_ORDER",),
            ),
            ImpactItem(
                kind="METRIC",
                key="9",
                label="逾期行数",
                path="/kpi-catalog?kpiCode=OVD",
                classNames=("PurOrder",),
                ownerObjectCodes=("PUR_ORDER",),
            ),
        ),
    }
    base.update(overrides)
    return ImpactAssessment(**base)


class TestImpactCheck:
    """影响面结论 ⇒ 校验项（服务端阻断判据）。"""

    @pytest.mark.parametrize(
        "state",
        [STATE_UNKNOWN, STATE_INCOMPLETE, STATE_TRUNCATED],
    )
    def test_未知不完整截断一律落成_FAIL(self, state: str) -> None:
        check = impactCheck(_assessment(state=state))

        assert check.code == CHECK_IMPACT_ASSESSMENT
        assert check.result == RESULT_FAIL
        assert check.severity == "ERROR"

    @pytest.mark.parametrize("state", [STATE_IMPACTED, STATE_VERIFIED_NO_IMPACT])
    def test_已核验落成_PASS(self, state: str) -> None:
        check = impactCheck(_assessment(state=state))

        assert check.code == CHECK_IMPACT_ASSESSMENT
        assert check.result == RESULT_PASS

    def test_阻断判据在服务端(self) -> None:
        """「影响未知 ⇒ 不得激活」是**服务端**判据，不是前端按钮。"""
        assert _assessment(state=STATE_UNKNOWN).blocksActivation is True
        assert _assessment(state=STATE_INCOMPLETE).blocksActivation is True
        assert _assessment(state=STATE_TRUNCATED).blocksActivation is True
        assert _assessment(state=STATE_IMPACTED).blocksActivation is False


class TestRedactForActor:
    """服务端裁剪：不可见条目被**替换成计数**，不静默消失。"""

    def test_管理员不裁剪(self) -> None:
        assessment = _assessment()
        redacted, count = redactForActor(assessment, visibleObjectCodes=None)

        assert count == 0
        assert len(redacted.items) == len(assessment.items)

    def test_非管理员裁掉不可见对象(self) -> None:
        assessment = _assessment()
        redacted, count = redactForActor(assessment, visibleObjectCodes=frozenset())

        assert count == 2
        assert redacted.items == ()
        # ⚠️ **状态不变** ⇒ 调用方能区分「无影响」与「有但不可见」。
        assert redacted.state == assessment.state

    def test_可见对象保留且附裁剪计数(self) -> None:
        assessment = _assessment()
        redacted, count = redactForActor(
            assessment, visibleObjectCodes=frozenset({"PUR_ORDER"})
        )

        assert count == 0
        assert len(redacted.items) == 2

    def test_依附对象未知的条目被保守裁剪(self) -> None:
        """依附对象未知（空集）⇒ 裁剪（宁可少给，不可越权）。"""
        assessment = _assessment(
            items=(
                ImpactItem(
                    kind="RELATION",
                    key="3",
                    label="关系",
                    path="/ontology?relationId=3",
                    classNames=("PurOrder",),
                    ownerObjectCodes=(),
                ),
            )
        )
        redacted, count = redactForActor(
            assessment, visibleObjectCodes=frozenset({"PUR_ORDER"})
        )

        assert count == 1
        assert redacted.items == ()


class TestChangedClassNames:
    """按**稳定字段键**取变更涉及的类（属性变更也算命中该类）。"""

    def test_属性变更算命中该类(self) -> None:
        """改「承诺交期」字段 ⇒ 该类的下游（逾期行数 / 催交清单）都要报出来。"""
        base = {
            "schemaVersion": "2.0",
            "classes": [
                {
                    "className": "PurOrder",
                    "properties": [
                        {"propertyName": "promisedDate", "dataType": "DATE"},
                    ],
                }
            ],
        }
        candidate = {
            "schemaVersion": "2.0",
            "classes": [
                {
                    "className": "PurOrder",
                    "properties": [
                        {"propertyName": "promisedDate", "dataType": "TIMESTAMP"},
                    ],
                }
            ],
        }

        assert _changedClassNames(base, candidate) == ("PurOrder",)

    def test_字段换序不产生差异(self) -> None:
        """属性**换序**不是变更 ⇒ 不产生任何类命中（字段换序不产生假差异）。"""
        base = {
            "schemaVersion": "2.0",
            "classes": [
                {
                    "className": "PurOrder",
                    "properties": [
                        {"propertyName": "a", "dataType": "TEXT"},
                        {"propertyName": "b", "dataType": "TEXT"},
                    ],
                }
            ],
        }
        candidate = {
            "schemaVersion": "2.0",
            "classes": [
                {
                    "className": "PurOrder",
                    "properties": [
                        {"propertyName": "b", "dataType": "TEXT"},
                        {"propertyName": "a", "dataType": "TEXT"},
                    ],
                }
            ],
        }

        assert _changedClassNames(base, candidate) == ()

    def test_类新增算命中(self) -> None:
        base = {"schemaVersion": "2.0", "classes": []}
        candidate = {
            "schemaVersion": "2.0",
            "classes": [{"className": "PurOrder"}],
        }

        assert _changedClassNames(base, candidate) == ("PurOrder",)
