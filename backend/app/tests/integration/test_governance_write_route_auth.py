"""治理写入口（词条字典 / 本体指标）的**生产装配**门禁守卫。

背景：本仓的 API 集成测试走 `tests/_testapp.py` 手工装配的测试 app，而线上跑的是
`app.main.createApp()`。若生产装配漏挂 `requireAdmin`（例如有人为了「修 403」把
依赖换回 `getCurrentUser`），测试 app 上的行为用例**未必**同步变红 —— 两处装配的
漂移在集成套件里是结构性不可见的。

本文件直接构建生产 app，按路由钉住写/读两面的鉴权契约：

- 写路由必须声明 `requireAdmin`：`POST/DELETE /term-dictionary`、
  `POST/PUT/DELETE /ontology/metrics`；
- 读路由必须**不**声明 `requireAdmin`：`GET /term-dictionary`、
  `GET /ontology/metrics`、`GET /ontology/metrics/{id}`。

路由树展开与依赖探测复用 `tests/_route_auth_support.py`（FastAPI ≥0.141 的
include 上下文敏感逻辑，见该模块 docstring）。
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi import APIRouter, Depends, FastAPI
from fastapi.routing import APIRoute

from app.dependencies import getCurrentUser, requireAdmin
from app.tests._route_auth_support import (
    declaresDependency,
    iterRoutesWithDeps,
)

# (method, 完整路径)：写入口必须带 admin 门禁。
_WRITE_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", "/api/v1/term-dictionary"),
        ("DELETE", "/api/v1/term-dictionary/{id}"),
        # 术语候选 / 待审（V1.4 缺口修复线 2 · ONT-06 缺口 C11）：候选提交与
        # 授权确认 / 拒绝 / 回滚都是治理写动作 ⇒ admin。
        ("POST", "/api/v1/term-dictionary/candidates"),
        ("POST", "/api/v1/term-dictionary/{id}/confirm"),
        ("POST", "/api/v1/term-dictionary/{id}/reject"),
        ("POST", "/api/v1/term-dictionary/rollback"),
        ("POST", "/api/v1/ontology/metrics"),
        ("PUT", "/api/v1/ontology/metrics/{id}"),
        ("DELETE", "/api/v1/ontology/metrics/{id}"),
        # 本体发现（WP-ONT-AI A1-4）：登记授权目录 / 采集快照 / 停用发现源是治理写动作。
        ("POST", "/api/v1/ontology-discovery/sources"),
        ("PATCH", "/api/v1/ontology-discovery/sources/{sourceId}"),
        ("POST", "/api/v1/ontology-discovery/snapshots"),
        # WP-ONT-AI A2（G3-4）：剖析 + 候选是成本动作；提案/审核是治理在途件。
        ("POST", "/api/v1/ontology-discovery/runs"),
        ("POST", "/api/v1/ontology-discovery/proposals"),
        ("POST", "/api/v1/ontology-discovery/proposals/{proposalId}/submit"),
        ("POST", "/api/v1/ontology-discovery/proposals/{proposalId}/review"),
        # G4：发布走既有 activate 写口 —— 更要 admin。
        ("POST", "/api/v1/ontology-discovery/proposals/{proposalId}/publish"),
        # G4-1：增量监测要连业务库采集快照（高成本运维动作）。
        ("POST", "/api/v1/ontology-discovery/sources/{sourceId}/monitor"),
        # G4-2：评测结论是治理证据。
        ("POST", "/api/v1/ontology-discovery/runs/{runId}/evaluate"),
        # G5：候选择/问题处置是治理写动作。
        ("PATCH", "/api/v1/ontology-discovery/candidates/{candidateId}/decision"),
        ("PATCH", "/api/v1/ontology-discovery/findings/{findingId}/status"),
        # 采购源绑定（M1-1.1）：绑定是治理事实，确认权必须收口。
        ("POST", "/api/v1/procurement-bindings"),
        ("POST", "/api/v1/procurement-bindings/{id}/properties"),
        ("POST", "/api/v1/procurement-bindings/{id}/confirm"),
        ("POST", "/api/v1/procurement-bindings/{id}/expire"),
        ("POST", "/api/v1/procurement-bindings/{id}/properties/{propertyBindingId}/confirm"),
        ("POST", "/api/v1/procurement-bindings/{id}/properties/{propertyBindingId}/expire"),
        # 催货单（feat/delivery-chase-closed-loop）：对外动作（把欠交事实告知供应商）
        # ⇒ 创建/推进/发送全部 admin。
        ("POST", "/api/v1/procurement/chase/from-pending"),
        ("POST", "/api/v1/procurement/chase/drafts/{chaseDraftId}/validate"),
        ("POST", "/api/v1/procurement/chase/drafts/{chaseDraftId}/approve"),
        ("POST", "/api/v1/procurement/chase/drafts/{chaseDraftId}/reject"),
        ("POST", "/api/v1/procurement/chase/drafts/{chaseDraftId}/cancel"),
        ("POST", "/api/v1/procurement/chase/drafts/{chaseDraftId}/send"),
        # ONT-02 对象工作台：字段写入直接改线上生效版 ⇒ 治理写动作 ⇒ admin。
        ("PUT", "/api/v1/object-workbench/{code}/fields/{propertyId}"),
        # 本体 joins / relations 写面（2026-12-22 收口）：与同文件 classes /
        # properties / metrics CRUD 一致 —— 写共享本体结构（影响全系统 SQL JOIN
        # 推断）必须 admin。此前只挂 getCurrentUser，任何登录用户可改。
        ("POST", "/api/v1/ontology/joins"),
        ("PUT", "/api/v1/ontology/joins/{id}"),
        ("DELETE", "/api/v1/ontology/joins/{id}"),
        ("POST", "/api/v1/ontology/relations"),
        ("DELETE", "/api/v1/ontology/relations/{id}"),
        ("POST", "/api/v1/ontology/relations/backfill"),
        ("POST", "/api/v1/ontology/classes/{id}/restore"),
        ("POST", "/api/v1/ontology/batch"),
        # ONT-07 画布编辑提交：落 INT-02 草稿（不写生效版）⇒ 仍是治理写动作
        # ⇒ 与本体其它写面同一档 admin。
        ("POST", "/api/v1/ontology/canvas/drafts"),
        # ONT-08 建模候选处置（V1.5.1 · C 线）：发起提取 / 接受 / 修改 / 合并 /
        # 驳回 —— 候选落库 + 草稿生成 ⇒ 治理写动作 ⇒ admin。
        ("POST", "/api/v1/ontology-modeling/runs"),
        ("POST", "/api/v1/ontology-modeling/candidates/{candidateId}/accept"),
        ("POST", "/api/v1/ontology-modeling/candidates/{candidateId}/modify"),
        ("POST", "/api/v1/ontology-modeling/candidates/{candidateId}/merge"),
        ("POST", "/api/v1/ontology-modeling/candidates/{candidateId}/reject"),
        # ONT-08 · V1.5.2 C4：按批作废未发布候选（保留人工决定与审计）。
        ("POST", "/api/v1/ontology-modeling/candidates/void"),
        # GOV-01 · V1.5.1 B 线：质量联查台账的治理写动作（扫描 / 认领 / 整改 /
        # 复检）⇒ 全部 admin（扫描会跑遍三域；认领与复检会改台账状态与流水）。
        ("POST", "/api/v1/governance/quality/scan"),
        ("POST", "/api/v1/governance/quality/issues/{issueId}/acknowledge"),
        ("POST", "/api/v1/governance/quality/issues/{issueId}/resolve"),
        ("POST", "/api/v1/governance/quality/issues/{issueId}/recheck"),
        # V1.5.2 · R14.T02：人工确认整改关联 = 治理写动作（改问题证据 + 审计流水）
        ("POST", "/api/v1/governance/quality/issues/{issueId}/confirm-link"),
        # OPS-01 · V1.5.1 D 线：反馈闭环的治理写动作（导入 / 归因 / 裁定 /
        # 审批 / 重放登记 / 关闭）⇒ 跨组织治理 ⇒ admin。
        ("POST", "/api/v1/ops-feedback/ingest"),
        ("POST", "/api/v1/ops-feedback/cases/{caseId}/attribution"),
        ("POST", "/api/v1/ops-feedback/cases/{caseId}/arbitration"),
        ("POST", "/api/v1/ops-feedback/cases/{caseId}/approval"),
        ("POST", "/api/v1/ops-feedback/cases/{caseId}/replay"),
        ("POST", "/api/v1/ops-feedback/cases/{caseId}/close"),
        # RULE-01 · V1.5.2 B 线：AI 规则候选转人工审阅（生成 DRAFT 规则版本）
        # ⇒ 治理写动作 ⇒ admin。
        ("POST", "/api/v1/business-rules/from-candidate/{candidateId}"),
        # R15 · V1.5.2 C 线：草稿管理写面（建草稿 / 批准 / 驳回 / 撤销 / 发布 /
        # 投影重放）—— 写共享本体治理在途件与正式发布 ⇒ 全部 admin。
        # ⚠️ `POST /preflight` 是**零写入**预检 ⇒ 按既有契约（INT-02 / ONT-10：
        # 「读/预检登录即可；写/批准/驳回/撤销/发布/重放 admin」）登记在
        # `_READ_ROUTES`，不在此表（与 `POST /ontology/batch/preview` 同口径）。
        ("POST", "/api/v1/knowledge-drafts"),
        ("POST", "/api/v1/knowledge-drafts/{draftKey}/approve"),
        ("POST", "/api/v1/knowledge-drafts/{draftKey}/reject"),
        ("POST", "/api/v1/knowledge-drafts/{draftKey}/revoke"),
        ("POST", "/api/v1/knowledge-drafts/{draftKey}/publish"),
        (
            "POST",
            "/api/v1/knowledge-drafts/releases/{releaseId}/projections/replay",
        ),
    }
)

# (method, 完整路径)：读入口保持所有登录用户可用，不得带 admin 门禁。
_READ_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/api/v1/term-dictionary"),
        ("GET", "/api/v1/ontology/metrics"),
        ("GET", "/api/v1/ontology/metrics/{id}"),
        # 本体发现（WP-ONT-AI A1-4）：快照 / 差异是只读元数据，普通登录用户可看。
        ("GET", "/api/v1/ontology-discovery/sources"),
        ("GET", "/api/v1/ontology-discovery/snapshots"),
        ("GET", "/api/v1/ontology-discovery/snapshots/{snapshotId}"),
        ("GET", "/api/v1/ontology-discovery/diff"),
        # 采购源绑定（M1-1.1）：**生效视图**对所有登录用户开放。
        ("GET", "/api/v1/procurement-bindings/effective"),
        ("GET", "/api/v1/procurement-bindings/effective/properties"),
        # ONT-02 对象工作台：读面（对象上下文 / 建模查重）对所有登录用户开放。
        ("GET", "/api/v1/object-workbench/{code}"),
        ("GET", "/api/v1/object-workbench/modeling-check"),
        # 本体批量关系的**只读预览 / CSV 解析**：不写库（只推断候选 + 校验），
        # 保持登录即可用；只有真正写库的 POST /ontology/batch 收 admin。
        ("POST", "/api/v1/ontology/batch/preview"),
        ("POST", "/api/v1/ontology/batch/parse-csv"),
        # ONT-07 画布只读面：本体类是**读开放**的共享知识资产 ⇒ 画布 / 列表 /
        # 卡片 / 层级树 / 节点详情对所有登录用户开放；「写前校验 + 影响预览」
        # **零写入**⇒ 同样登录即可用。
        ("GET", "/api/v1/ontology/canvas"),
        ("GET", "/api/v1/ontology/canvas/list"),
        ("GET", "/api/v1/ontology/canvas/cards"),
        ("GET", "/api/v1/ontology/canvas/tree"),
        ("GET", "/api/v1/ontology/canvas/classes/{code}"),
        ("POST", "/api/v1/ontology/canvas/validate"),
        # GOV-01 · V1.5.1 B 线：质量联查**读面**（规则清单 / 问题台账 / 单条问题 /
        # 状态流水 / 汇总 / 趋势）⇒ 登录即可（后端按**可见范围**裁剪，
        # 计数与明细同尺 ⇒ 不会泄露隐藏对象）。
        ("GET", "/api/v1/governance/quality/rules"),
        ("GET", "/api/v1/governance/quality/issues"),
        ("GET", "/api/v1/governance/quality/issues/{issueId}"),
        ("GET", "/api/v1/governance/quality/issues/{issueId}/events"),
        ("GET", "/api/v1/governance/quality/summary"),
        ("GET", "/api/v1/governance/quality/trend"),
        # OPS-01 · V1.5.1 D 线：AI 运营指标读面**对所有登录用户开放**，
        # 但非 admin 只能看到自己名下的执行（服务层收敛范围，不扩权）。
        ("GET", "/api/v1/ops-metrics/summary"),
        ("GET", "/api/v1/ops-metrics/executions"),
        ("GET", "/api/v1/ops-metrics/export"),
        ("GET", "/api/v1/ops-metrics/dictionary"),
        # R15 · V1.5.2 C 线：草稿统一预检是**零写入** POST（与画布 validate /
        # 批量 preview 同口径）⇒ 登录即可用，不得带 admin 门禁。
        ("POST", "/api/v1/knowledge-drafts/preflight"),
    }
)

# (method, 完整路径)：读入口但**限 admin**（内容含未确认候选，不得让普通用户当结论）。
_ADMIN_ONLY_READ_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        # 术语候选队列（V1.4 缺口修复线 2）：未确认候选 ⇒ 普通用户不得当结论。
        ("GET", "/api/v1/term-dictionary/candidates"),
        ("GET", "/api/v1/procurement-bindings"),
        ("GET", "/api/v1/procurement-bindings/{id}"),
        # WP-ONT-AI A2（G3-4）：AI 未确认结论 / 未发布治理在途件 ⇒ 普通用户不得当事实。
        ("GET", "/api/v1/ontology-discovery/runs/{runId}"),
        ("GET", "/api/v1/ontology-discovery/candidates"),
        ("GET", "/api/v1/ontology-discovery/findings"),
        ("GET", "/api/v1/ontology-discovery/proposals"),
        ("GET", "/api/v1/ontology-discovery/proposals/{proposalId}"),
        ("GET", "/api/v1/ontology-discovery/evaluations"),
        ("GET", "/api/v1/ontology-discovery/runs"),
        # 催货单（feat/delivery-chase-closed-loop）：在途/已发催货是采购对外事实。
        ("GET", "/api/v1/procurement/chase/drafts"),
        ("GET", "/api/v1/procurement/chase/drafts/{chaseDraftId}"),
        # 催货单导出（催货单导出批次）：下载内容与详情同源（供应商 / 订单号 /
        # 欠交量 / 逾期天数）⇒ 同样限 admin，不做第二套权限体系。
        ("GET", "/api/v1/procurement/chase/drafts/{chaseDraftId}/export"),
        # ONT-08 建模候选**读**面同样限 admin（未确认候选 ⇒ 普通用户不得当结论，
        # 与「发现候选」同档）。
        ("GET", "/api/v1/ontology-modeling/candidates"),
        ("GET", "/api/v1/ontology-modeling/candidates/{candidateId}"),
        # GOV-01 · V1.5.1 B 线：扫描**批次**列表含「谁在什么时候跑了哪一轮检查」
        # ⇒ 属于审计级视图 ⇒ 限 admin（普通用户看自己的台账即可）。
        ("GET", "/api/v1/governance/quality/batches"),
        # OPS-01 · V1.5.1 D 线：反馈闭环读面（跨组织归因与题目审批）⇒ 限 admin。
        ("GET", "/api/v1/ops-feedback/cases"),
        ("GET", "/api/v1/ops-feedback/cases/{caseId}"),
        ("GET", "/api/v1/ops-feedback/cases/{caseId}/comparison"),
        ("GET", "/api/v1/ops-feedback/cases/{caseId}/trace"),
        ("GET", "/api/v1/ops-feedback/official-samples"),
        # RULE-01 · V1.5.2 B 线：审阅追踪含候选溯源（未确认候选不得当结论）⇒ admin。
        ("GET", "/api/v1/business-rules/approved"),
        ("GET", "/api/v1/business-rules/{code}/review"),
        ("GET", "/api/v1/ontology-modeling/candidates/{candidateId}/events"),
    }
)

_TERM_PREFIX = "/api/v1/term-dictionary"
_METRIC_PREFIX = "/api/v1/ontology/metrics"
_DISCOVERY_PREFIX = "/api/v1/ontology-discovery"
_BINDING_PREFIX = "/api/v1/procurement-bindings"
_CHASE_PREFIX = "/api/v1/procurement/chase"
_WORKBENCH_PREFIX = "/api/v1/object-workbench"
_MODELING_PREFIX = "/api/v1/ontology-modeling"
_ONTOLOGY_PREFIX = "/api/v1/ontology"
_GOV_QUALITY_PREFIX = "/api/v1/governance/quality"
_OPS_FEEDBACK_PREFIX = "/api/v1/ops-feedback"
_OPS_METRICS_PREFIX = "/api/v1/ops-metrics"
_RULE_PREFIX = "/api/v1/business-rules"
_DRAFT_PREFIX = "/api/v1/knowledge-drafts"


def _productionRoutes() -> list[tuple[str, APIRoute, tuple[Any, ...]]]:
    from app.main import createApp

    return list(iterRoutesWithDeps(list(createApp().routes)))


def _routeIndex() -> dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]]:
    """(method, path) → (route, include 依赖)。只保留本守卫关心的前缀。"""
    index: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]] = {}
    for path, route, inherited in _productionRoutes():
        if not path.startswith(
            (
                _TERM_PREFIX,
                _METRIC_PREFIX,
                _DISCOVERY_PREFIX,
                _BINDING_PREFIX,
                _CHASE_PREFIX,
                _WORKBENCH_PREFIX,
                _MODELING_PREFIX,
                _ONTOLOGY_PREFIX,
                _GOV_QUALITY_PREFIX,
                _OPS_FEEDBACK_PREFIX,
                _OPS_METRICS_PREFIX,
                _RULE_PREFIX,
                _DRAFT_PREFIX,
            )
        ):
            continue
        for method in route.methods:
            index[(method, path)] = (route, inherited)
    return index


@pytest.fixture(scope="module", autouse=True)
def _enableOntologyModeling() -> Iterator[None]:
    """打开 ONT-08 建模面与草稿面（默认关 ⇒ 生产 app 里整组不注册 ⇒ 守卫看不见）。

    ⚠️ **只影响本守卫文件**（进程内 env + Settings 缓存清理 ⇒ 退出即复原）。
    """
    from app.config import getSettings

    flags = ("ENABLE_ONTOLOGY_MODELING", "ENABLE_KNOWLEDGE_DRAFT")
    previous = {flag: os.environ.get(flag) for flag in flags}
    for flag in flags:
        os.environ[flag] = "true"
    getSettings.cache_clear()
    try:
        yield
    finally:
        for flag, value in previous.items():
            if value is None:
                os.environ.pop(flag, None)
            else:
                os.environ[flag] = value
        getSettings.cache_clear()


@pytest.fixture(scope="module")
def routeIndex() -> dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]]:
    """生产 app 只构建一次（createApp 不触库，但装配有成本）。"""
    return _routeIndex()


def test_governance_routes_are_registered(
    routeIndex: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]],
) -> None:
    """枚举非空 + 写/读路由一条不少（空集 ⇒ 后续断言全部空转）。"""
    index = routeIndex
    missing = sorted(
        (_WRITE_ROUTES | _READ_ROUTES | _ADMIN_ONLY_READ_ROUTES) - set(index)
    )

    assert index, "治理路由枚举为空——路由树结构变化会让本守卫空集通过"
    assert missing == [], f"生产 app 缺少以下治理路由：{missing}"


@pytest.mark.parametrize(("method", "path"), sorted(_WRITE_ROUTES))
def test_write_route_declares_admin_guard(
    routeIndex: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]],
    method: str,
    path: str,
) -> None:
    """写路由必须同时声明 requireAdmin（admin 门禁）与 getCurrentUser（身份）。"""
    route, inherited = routeIndex[(method, path)]

    assert declaresDependency(route, requireAdmin, inherited), (
        f"{method} {path} 缺少 requireAdmin（写入口对非管理员开放）"
    )
    assert declaresDependency(route, getCurrentUser, inherited), (
        f"{method} {path} 缺少 getCurrentUser（无法解析身份）"
    )


@pytest.mark.parametrize(("method", "path"), sorted(_READ_ROUTES))
def test_read_route_does_not_require_admin(
    routeIndex: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]],
    method: str,
    path: str,
) -> None:
    """读路由不得带 admin 门禁，但仍须要求登录：普通用户必须能查看词条与指标。"""
    route, inherited = routeIndex[(method, path)]

    assert not declaresDependency(route, requireAdmin, inherited), (
        f"{method} {path} 意外要求 admin（普通用户读请求会 403）"
    )
    assert declaresDependency(route, getCurrentUser, inherited), (
        f"{method} {path} 缺少 getCurrentUser（读入口对匿名开放）"
    )


@pytest.mark.parametrize(("method", "path"), sorted(_ADMIN_ONLY_READ_ROUTES))
def test_admin_only_read_route_declares_admin_guard(
    routeIndex: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]],
    method: str,
    path: str,
) -> None:
    """含候选的读视图必须限 admin —— 普通用户看到候选会当成结论。"""
    route, inherited = routeIndex[(method, path)]

    assert declaresDependency(route, requireAdmin, inherited), (
        f"{method} {path} 未限 admin（普通用户可读到未确认候选）"
    )
    assert declaresDependency(route, getCurrentUser, inherited), (
        f"{method} {path} 缺少 getCurrentUser（读入口对匿名开放）"
    )


def test_guard_detector_is_not_vacuous() -> None:
    """反向断言 + 正向前置：探测器对公开路由判「无门禁」，对门禁探针判「有」。"""
    routes = _productionRoutes()
    public = [item for item in routes if item[0] == "/api/v1/health"]
    assert public, "未枚举到 /api/v1/health——路由树展开失效"
    _, healthRoute, healthInherited = public[0]
    assert not declaresDependency(healthRoute, requireAdmin, healthInherited)

    def guardProbe() -> None: ...

    guarded = APIRouter(prefix="/guarded")

    @guarded.get("/probe")
    async def probeRoute() -> None: ...

    app = FastAPI()
    app.include_router(
        guarded,
        prefix="/api",
        dependencies=[Depends(guardProbe)],  # noqa: B008 - 探针需真实依赖声明
    )
    probe = [
        (route, inherited)
        for path, route, inherited in iterRoutesWithDeps(list(app.routes))
        if path == "/api/guarded/probe"
    ]

    assert len(probe) == 1, "探针路由未枚举到——展开逻辑失效"
    probeRoute_, probeInherited = probe[0]
    assert declaresDependency(probeRoute_, guardProbe, probeInherited), (
        "探测器看不到 include_router 声明的依赖——门禁守卫会假绿"
    )


# ---------------------------------------------------------------------------
# APP-01 · V1.5.1 A 线：低代码应用设计器（八步向导）路由门禁
# ---------------------------------------------------------------------------
#
# 设计器路由挂在 ``/api/v1/ai-applications/designer/*`` 下，随
# ``ENABLE_AI_APPLICATIONS`` 整组注册 ⇒ 本守卫必须**显式打开该开关**再枚举
# （默认关 ⇒ 枚举为空 ⇒ 空集假绿）。
#
# 断言口径与上面一致：
# - 写路由（保存草稿）必须声明 ``requireAdmin`` + ``getCurrentUser``；
# - 设计器读路由（获准资源目录 / 选择键反解 / 清单预览）**限 admin** ——
#   目录会暴露「本系统有哪些可用对象/指标/模型/工具」，属未确认的可选面，
#   普通用户看到会当成结论 ⇒ 与 ``_ADMIN_ONLY_READ_ROUTES`` 同档；
# - **集合相等**：生产 app 里设计器路由集合必须与期望集合**逐条相等**
#   （多一条 / 少一条都红）⇒ 新增或漏挂路由不会静默。

_AI_APP_DESIGNER_PREFIX = "/api/v1/ai-applications/designer"

#: 期望的生产路由集合（(方法, 完整路径)）。
_DESIGNER_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", f"{_AI_APP_DESIGNER_PREFIX}/catalog"),
        ("GET", f"{_AI_APP_DESIGNER_PREFIX}/selections"),
        ("POST", f"{_AI_APP_DESIGNER_PREFIX}/preview"),
        ("POST", f"{_AI_APP_DESIGNER_PREFIX}/drafts"),
    }
)

#: 写路由（落库）⇒ 必须 admin。
_DESIGNER_WRITE_ROUTES: frozenset[tuple[str, str]] = frozenset(
    {
        ("POST", f"{_AI_APP_DESIGNER_PREFIX}/drafts"),
    }
)


@pytest.fixture(scope="module")
def designerRouteIndex() -> dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]]:
    """打开 ``ENABLE_AI_APPLICATIONS`` 后枚举生产 app 的设计器路由。"""
    import os

    from app.config import getSettings

    previous = os.environ.get("ENABLE_AI_APPLICATIONS")
    os.environ["ENABLE_AI_APPLICATIONS"] = "true"
    getSettings.cache_clear()
    try:
        index: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]] = {}
        for path, route, inherited in _productionRoutes():
            if not path.startswith(_AI_APP_DESIGNER_PREFIX):
                continue
            for method in route.methods:
                index[(method, path)] = (route, inherited)
        return index
    finally:
        if previous is None:
            os.environ.pop("ENABLE_AI_APPLICATIONS", None)
        else:
            os.environ["ENABLE_AI_APPLICATIONS"] = previous
        getSettings.cache_clear()


def test_designer_route_set_equals_expected(
    designerRouteIndex: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]],
) -> None:
    """**集合相等**：设计器路由不多不少（多一条 / 少一条都红）。"""
    assert designerRouteIndex, "设计器路由枚举为空——生产装配漏挂或开关未打开"
    assert set(designerRouteIndex) == set(_DESIGNER_ROUTES), (
        f"设计器路由集合与期望不一致：多出 {sorted(set(designerRouteIndex) - set(_DESIGNER_ROUTES))}；"
        f"缺少 {sorted(set(_DESIGNER_ROUTES) - set(designerRouteIndex))}"
    )


@pytest.mark.parametrize(("method", "path"), sorted(_DESIGNER_WRITE_ROUTES))
def test_designer_write_route_declares_admin_guard(
    designerRouteIndex: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]],
    method: str,
    path: str,
) -> None:
    """写路由必须同时声明 requireAdmin 与 getCurrentUser。"""
    route, inherited = designerRouteIndex[(method, path)]
    assert declaresDependency(route, requireAdmin, inherited), (
        f"{method} {path} 缺少 requireAdmin（设计器写入口对非管理员开放）"
    )
    assert declaresDependency(route, getCurrentUser, inherited), (
        f"{method} {path} 缺少 getCurrentUser（无法解析身份）"
    )


@pytest.mark.parametrize(
    ("method", "path"), sorted(_DESIGNER_ROUTES - _DESIGNER_WRITE_ROUTES)
)
def test_designer_admin_only_read_route_declares_admin_guard(
    designerRouteIndex: dict[tuple[str, str], tuple[APIRoute, tuple[Any, ...]]],
    method: str,
    path: str,
) -> None:
    """设计器读面限 admin（获准资源目录属未确认可选面）。"""
    route, inherited = designerRouteIndex[(method, path)]
    assert declaresDependency(route, requireAdmin, inherited), (
        f"{method} {path} 未限 admin（普通用户可读到获准资源目录）"
    )
    assert declaresDependency(route, getCurrentUser, inherited), (
        f"{method} {path} 缺少 getCurrentUser（读入口对匿名开放）"
    )
