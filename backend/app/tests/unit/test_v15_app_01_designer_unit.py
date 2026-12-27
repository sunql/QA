"""APP-01 · 设计器纯逻辑单测（凭据/SQL 识别、摘要分层、清单 ⇄ 选择互转）。

这些断言不触库，可在 unit 层快速回归。
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pytest
from pydantic import ValidationError as PydanticValidationError

from app.domain.ai_application_schemas import AiAppDesignerSelections
from app.services.ai_application_designer import (
    DESIGNER_STEPS,
    _incompleteProblem,
    _problem,
    _raiseProblems,
    containsCredentialLikeText,
    containsSqlLikeText,
    designerConfigDigest,
    incompleteProblems,
)
from app.services.ai_application_designer_build import selectionsFromManifest
from app.services.ai_application_manifest import (
    MANIFEST_SCHEMA_VERSION,
    candidateDigest,
    manifestDigest,
)
from app.services.ai_application_rule_guard import (
    ruleCatalogFlags,
    ruleReferenceProblem,
    today,
)


def _manifest(**overrides) -> dict:
    base = {
        "schemaVersion": MANIFEST_SCHEMA_VERSION,
        "appKey": "app01-demo",
        "organizationScope": None,
        "semanticRelease": {"items": [], "emptyReason": "不引用"},
        "objects": {"items": [{"objectCode": "PO", "version": 1}], "emptyReason": None},
        "metrics": {"items": [], "emptyReason": "不引用"},
        "knowledgeSnapshots": {"items": [], "emptyReason": "不引用"},
        "tools": {"items": [], "emptyReason": "不绑定", "blockedCategories": []},
        "modelConfigs": {"items": [], "emptyReason": "不绑定"},
        "promptTemplates": {"items": [], "emptyReason": "不绑定"},
        "rolePolicy": {"allowedRoles": ["R1"], "deniedRoles": []},
        "evaluationReports": {"items": [], "emptyReason": "未引用"},
        "actions": {"items": [], "emptyReason": "只读"},
        "query": {"kind": "OVERDUE_OPEN_LINES", "dataset": "ds"},
    }
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "text",
    [
        "请用 jdbc:postgresql://db:5432/prod 连接",
        "password=hunter2",
        "api_key: sk-abcdefghijklmnop",
        "postgresql://user:secret@localhost:5432/db",
        "-----BEGIN RSA PRIVATE KEY-----",
    ],
)
def test_凭据与连接串被识别(text: str) -> None:
    assert containsCredentialLikeText(text) is True


@pytest.mark.parametrize(
    "text",
    ["你是采购只读助手", "只输出逾期行与依据", "不要执行写动作"],
)
def test_普通提示词不被误判为凭据(text: str) -> None:
    assert containsCredentialLikeText(text) is False


@pytest.mark.parametrize(
    "text",
    [
        "SELECT * FROM dwd_purchase_order WHERE org = 'A'",
        "insert into t values (1)",
        "UPDATE t SET x = 1",
        "delete from t",
        "drop table t",
    ],
)
def test_任意SQL被识别(text: str) -> None:
    assert containsSqlLikeText(text) is True


@pytest.mark.parametrize("text", ["你是采购只读助手", "只输出逾期行与依据"])
def test_普通提示词不被误判为SQL(text: str) -> None:
    assert containsSqlLikeText(text) is False


def test_向导步骤不改变候选内容摘要() -> None:
    """步骤推进是**过程态** ⇒ 不得作废既有评测批准。"""
    before = _manifest(design={"step": "BASIC"})
    after = _manifest(design={"step": "TOOLS"})
    assert candidateDigest(before) == candidateDigest(after)
    # 但完整清单摘要仍会变（⇒ 需重新校验）
    assert manifestDigest(before) != manifestDigest(after)


def test_资源版本变更改变候选内容摘要() -> None:
    before = _manifest(
        tools={"items": [{"name": "t", "version": 1}], "emptyReason": None, "blockedCategories": []}
    )
    after = _manifest(
        tools={"items": [{"name": "t", "version": 2}], "emptyReason": None, "blockedCategories": []}
    )
    assert candidateDigest(before) != candidateDigest(after)


def test_设计器配置摘要忽略向导过程态() -> None:
    before = _manifest(design={"step": "BASIC"})
    after = _manifest(design={"step": "PUBLISH"})
    assert designerConfigDigest(before) == designerConfigDigest(after)


def test_清单反解选择键() -> None:
    manifest = _manifest(
        semanticRelease={
            "items": [{"releaseId": 7, "version": "2026.12.1", "manifestHash": "h"}],
            "emptyReason": None,
        },
        metrics={"items": [{"metricCode": "M1", "version": "v1.0"}], "emptyReason": None},
        knowledgeSnapshots={
            "items": [{"snapshotId": "s1", "snapshotDigest": "d"}],
            "emptyReason": None,
        },
        tools={"items": [{"name": "t1", "version": 3}], "emptyReason": None, "blockedCategories": []},
        modelConfigs={
            "items": [{"modelConfigId": 9, "modelName": "m"}],
            "emptyReason": None,
        },
        promptTemplates={
            "items": [{"templateId": "p1", "version": 2, "content": "hi"}],
            "emptyReason": None,
        },
        rules={"items": [{"code": "R1", "version": 4}], "emptyReason": None},
        evaluationReports={"items": [{"reportId": "E1"}], "emptyReason": None},
        query={
            "kind": "RATIO_AGGREGATE",
            "dataset": "ds2",
            "numeratorMetric": "a",
            "denominatorMetric": "b",
        },
        design={"step": "ROLES"},
    )
    selections = selectionsFromManifest(manifest)
    assert selections.release_id == 7
    assert selections.object_codes == ["PO"]
    assert [(item.metric_code, item.version) for item in selections.metrics] == [
        ("M1", "v1.0")
    ]
    assert selections.snapshot_ids == ["s1"]
    assert selections.model_config_id == 9
    assert selections.prompt_template_id == "p1"
    assert selections.prompt_version == 2
    assert selections.prompt_content == "hi"
    assert selections.tool_names == ["t1"]
    assert selections.allowed_roles == ["R1"]
    assert selections.rule_code == "R1"
    assert selections.rule_version == 4
    assert selections.evaluation_report_id == "E1"
    assert selections.query_kind == "RATIO_AGGREGATE"
    assert selections.dataset == "ds2"
    assert selections.numerator_metric == "a"
    assert selections.denominator_metric == "b"
    assert selections.step == "ROLES"


def test_选择键禁止越界字段() -> None:
    """连接串 / SQL / 未批准工具配置等字段直接被拒（extra=forbid）。"""
    with pytest.raises(PydanticValidationError):
        AiAppDesignerSelections.model_validate({"sql": "SELECT 1"})
    with pytest.raises(PydanticValidationError):
        AiAppDesignerSelections.model_validate({"connectionString": "jdbc:..."})


def test_向导步骤顺序固定() -> None:
    assert DESIGNER_STEPS == (
        "BASIC",
        "OBJECTS",
        "KNOWLEDGE_METRICS",
        "MODEL_PROMPT",
        "TOOLS",
        "ROLES",
        "TRIAL_EVAL",
        "PUBLISH",
    )


# ---------------------------------------------------------------------------
# 需求 2 · 严重度分级（INCOMPLETE 待维护 / INVALID 硬错误）
# ---------------------------------------------------------------------------


def test_待维护问题不抛异常() -> None:
    """「还没填」只列入清单，不阻断向导推进。"""
    problems = [
        _incompleteProblem(
            "query.kind", "QUERY_INVALID", "未选择查询口径", "在向导第 7 步选择查询类型"
        )
    ]
    _raiseProblems(problems)  # 不抛
    assert len(incompleteProblems(problems)) == 1


def test_硬错误仍然抛异常且带严重度() -> None:
    from app.domain.exceptions import ValidationError

    problems = [
        _incompleteProblem("query.kind", "QUERY_INVALID", "未选择查询口径", "在向导第 7 步选择查询类型"),
        _problem("tools.toolNames", "TOOL_DISABLED", "工具 x 已禁用", "启用该工具"),
    ]
    with pytest.raises(ValidationError) as excinfo:
        _raiseProblems(problems)
    errors = excinfo.value.details["errors"]
    assert {item["reason"] for item in errors} == {"QUERY_INVALID", "TOOL_DISABLED"}
    assert {item["severity"] for item in errors} == {"INCOMPLETE", "INVALID"}


def test_问题字典带严重度字段() -> None:
    problem = _incompleteProblem("query.dataset", "QUERY_INVALID", "未选择数据集", "选择数据集")
    assert problem.asDict()["severity"] == "INCOMPLETE"
    assert _problem("a", "B", "c", "d").asDict()["severity"] == "INVALID"


# ---------------------------------------------------------------------------
# Δ（V1.5.2 A4）· 决策表引用闸（纯函数）
# ---------------------------------------------------------------------------


def _ruleRow(**overrides):
    """规则集行的最小替身（只带判定所需字段）。"""
    base = {
        "code": "PROCUREMENT_LINE_JUDGEMENT",
        "version": 1,
        "status": "PUBLISHED",
        "effective_from": None,
        "effective_to": None,
    }
    base.update(overrides)
    return SimpleNamespace(**base)


def test_已发布且在有效期内可引用() -> None:
    assert ruleReferenceProblem(_ruleRow()) is None
    assert ruleReferenceProblem(_ruleRow(effective_from=date(2026, 1, 1))) is None


def test_退役与未发布都拦下且原因码可区分() -> None:
    retired = ruleReferenceProblem(_ruleRow(status="ARCHIVED"))
    assert retired is not None
    assert retired.reason == "RULE_RETIRED"
    assert "退役" in retired.message

    draft = ruleReferenceProblem(_ruleRow(status="DRAFT"))
    assert draft is not None
    assert draft.reason == "RULE_NOT_PUBLISHED"


def test_有效期左闭右开_过期与尚未生效分别拦下() -> None:
    today = date(2026, 12, 27)
    expired = ruleReferenceProblem(
        _ruleRow(effective_from=date(2026, 1, 1), effective_to=date(2026, 2, 1)), at=today
    )
    assert expired is not None
    assert expired.reason == "RULE_EXPIRED"

    # 左闭右开 ⇒ 终点当天**已过期**（at < effectiveTo 才有效），与 registry 同口径
    boundary = ruleReferenceProblem(
        _ruleRow(effective_from=date(2026, 1, 1), effective_to=today), at=today
    )
    assert boundary is not None
    assert boundary.reason == "RULE_EXPIRED"

    # 终点在今天之后 ⇒ 仍在有效期内
    stillValid = ruleReferenceProblem(
        _ruleRow(
            effective_from=date(2026, 1, 1),
            effective_to=today + timedelta(days=1),
        ),
        at=today,
    )
    assert stillValid is None

    future = ruleReferenceProblem(
        _ruleRow(effective_from=date(2027, 1, 1)), at=today
    )
    assert future is not None
    assert future.reason == "RULE_NOT_EFFECTIVE"


def test_目录标记给出有效期与可选性提示() -> None:
    today = date(2026, 12, 27)
    live = ruleCatalogFlags(_ruleRow(), at=today)
    assert live == {
        "effectiveFrom": None,
        "effectiveTo": None,
        "retired": False,
        "expired": False,
        "notYetEffective": False,
    }

    retired = ruleCatalogFlags(
        _ruleRow(status="ARCHIVED", effective_to=today), at=today
    )
    assert retired["retired"] is True
    assert retired["expired"] is False, "退役优先显示「已退役」，不再叠加有效期"

    expired = ruleCatalogFlags(
        _ruleRow(effective_from=date(2026, 1, 1), effective_to=date(2026, 2, 1)), at=today
    )
    assert expired["expired"] is True
    assert expired["effectiveTo"] == "2026-02-01"


def test_目录标记与发布判定永远一致() -> None:
    """界面禁用的每一种情形，服务端都必须拒（不许「界面允许选、发布却拦下」）。

    两条路径共用 ``ruleReferenceProblem`` / ``ruleCatalogFlags`` 与**同一把尺**
    （``today()`` = UTC 日期）⇒ 跨日窗口也不会各说各话。
    """
    cases = [
        _ruleRow(),
        _ruleRow(status="ARCHIVED", effective_to=date(2026, 12, 1)),
        _ruleRow(effective_from=date(2026, 1, 1), effective_to=date(2026, 2, 1)),
        _ruleRow(effective_from=date(2027, 1, 1)),
        _ruleRow(status="DRAFT"),
        _ruleRow(status="APPROVED"),
    ]
    for row in cases:
        flags = ruleCatalogFlags(row)
        problem = ruleReferenceProblem(row)
        selectable = (
            row.status == "PUBLISHED"
            and not flags["retired"]
            and not flags["expired"]
            and not flags["notYetEffective"]
        )
        assert (problem is None) == selectable, row.__dict__


def test_判定基准日取_UTC_而不是本地日期() -> None:
    """跨日窗口（本地时区 ≠ UTC）时，目录与发布必须同源 ⇒ 基准日取 UTC。"""
    assert today() == datetime.now(UTC).date()
