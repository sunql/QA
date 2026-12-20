"""Agent 编排运行历史回答的当前权限重验（C07）。

复用 D05/D06 的历史可见性口径（``history_visibility``）：

- **会话级**：存在数据依赖时先走 ``sensitive_access_gate.assertSensitiveAccessCurrent``
  （权威库重算；已失去该数据源全部授权 ⇒ 403 / 权威不可用 ⇒ 503）；
- **逐条依赖**：每个 TOOL 步骤在 execution-snapshot 记录的 SQL + 执行时策略
  指纹按**当前**权限重算（``HistoryVisibility.isVisible``：资产级 + 指纹比对，
  范围收窄 ⇒ 旧回答不可原样展示 ⇒ 隔离）。

没有记录依赖的运行/步骤（非数据工具 / 存量行）维持既有口径（不可证 ≠ 不展示），
不破坏既有 AI 会话与 Agent 运行的正常读取。
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.agent_orchestration_models import AgentOrchestrationStep
from app.domain.agent_orchestration_schemas import AgentRunRead, AgentRunStepRead
from app.domain.models import DataSource
from app.services.history_visibility import (
    ISOLATED_HISTORY_CONTENT,
    HistoryVisibility,
    MessageVisibilityInput,
    VisibilityCaches,
)
from app.services.sensitive_access_gate import assertSensitiveAccessCurrent

#: TOOL 步骤 observation 里的执行时策略依赖键（与 runner 写入端一致）。
POLICY_DEPENDENCY_KEY = "policyDependency"

#: 被隔离步骤的占位观测（不泄露原文本 / 数据行）。
_ISOLATED_STEP_OUTPUT = {
    "text": ISOLATED_HISTORY_CONTENT,
    "truncated": False,
    "original_chars": len(ISOLATED_HISTORY_CONTENT),
}


def _actorBypassesRevalidation(actor: CurrentUser) -> bool:
    """未校验身份 / admin ⇒ 不做逐条过滤（与 ``HistoryVisibility.build`` 同口径）。"""
    return actor.dbUserId is None or "admin" in (actor.roles or [])


def _dependencyOfStep(output: Any) -> tuple[bool, Any]:
    """返回 ``(hasDependency, dependency)``；无依赖键 ⇒ ``(False, None)``。"""
    if not isinstance(output, dict):
        return False, None
    if POLICY_DEPENDENCY_KEY not in output:
        return False, None
    return True, output.get(POLICY_DEPENDENCY_KEY)


def publicStepOutput(output: Any) -> Any:
    """对外步骤读模型去掉内部策略依赖快照（SQL/指纹不回显给 API 调用方）。"""
    if not isinstance(output, dict) or POLICY_DEPENDENCY_KEY not in output:
        return output
    return {
        key: value
        for key, value in output.items()
        if key != POLICY_DEPENDENCY_KEY
    }


def _validDependency(dep: Any) -> tuple[int, str, str] | None:
    """校验依赖形状；无法核验（缺 SQL / 指纹 / 数据源）⇒ None（fail-closed）。"""
    if not isinstance(dep, dict):
        return None
    rawDs = dep.get("datasourceId")
    sql = dep.get("sql")
    fingerprint = dep.get("fingerprint")
    if rawDs is None or not isinstance(sql, str) or not sql.strip():
        return None
    if not isinstance(fingerprint, str) or not fingerprint:
        return None
    try:
        datasourceId = int(rawDs)
    except (TypeError, ValueError):
        return None
    if datasourceId <= 0:
        return None
    return datasourceId, sql, fingerprint


async def _loadStepDependencies(
    session: AsyncSession, runIds: list[int]
) -> tuple[dict[int, list[tuple[int, str, str]]], set[int]]:
    """批量读取 TOOL 步骤依赖；返回 ``(依赖, 无法核验的运行集合)``。"""
    rows = (
        await session.execute(
            select(
                AgentOrchestrationStep.run_id,
                AgentOrchestrationStep.output_json,
            ).where(
                AgentOrchestrationStep.run_id.in_(runIds),
                AgentOrchestrationStep.kind == "TOOL",
            )
        )
    ).all()
    depsByRun: dict[int, list[tuple[int, str, str]]] = defaultdict(list)
    invalidRuns: set[int] = set()
    for runId, output in rows:
        hasDependency, dependency = _dependencyOfStep(output)
        if not hasDependency:
            continue
        parsed = _validDependency(dependency)
        if parsed is None:
            invalidRuns.add(int(runId))
            continue
        depsByRun[int(runId)].append(parsed)
    return depsByRun, invalidRuns


async def visibleRunIds(
    session: AsyncSession,
    *,
    runIds: list[int],
    actor: CurrentUser,
) -> set[int]:
    """按**当前**权限重验一批运行的历史回答是否可原样展示。

    Raises:
        TableAccessDenied: 某依赖数据源已失去全部授权（403，既有口径）。
        TableAclUnavailable: 权威库不可用（503，既有口径）。
    """
    uniqueIds = sorted({int(runId) for runId in runIds})
    if not uniqueIds:
        return set()
    if _actorBypassesRevalidation(actor):
        return set(uniqueIds)

    depsByRun, invalidRuns = await _loadStepDependencies(session, uniqueIds)
    if not depsByRun and not invalidRuns:
        return set(uniqueIds)

    caches = VisibilityCaches()
    datasourceById: dict[int, DataSource | None] = {}
    visibilityByDs: dict[int, HistoryVisibility | None] = {}
    checkedDatasources: set[int] = set()
    visible: set[int] = set()
    for runId in uniqueIds:
        if runId in invalidRuns:
            continue
        deps = depsByRun.get(runId, [])
        if not deps:
            visible.add(runId)
            continue
        runVisible = True
        for datasourceId, sql, fingerprint in deps:
            # 会话级权威复核：仍持有该数据源任一授权；完全失权 ⇒ 403/503 上抛。
            # 同一请求内按数据源去重，避免列表读取 N 次权威重算。
            if datasourceId not in checkedDatasources:
                await assertSensitiveAccessCurrent(
                    datasourceId=datasourceId,
                    userId=actor.dbUserId,
                )
                checkedDatasources.add(datasourceId)
            if datasourceId not in datasourceById:
                datasourceById[datasourceId] = await session.get(
                    DataSource, datasourceId
                )
            datasource = datasourceById[datasourceId]
            if datasource is None:
                runVisible = False
                break
            if datasourceId not in visibilityByDs:
                visibilityByDs[datasourceId] = HistoryVisibility(
                    session=session,
                    userId=actor.dbUserId,
                    username=actor.userId,
                    user=actor,
                    datasource=datasource,
                    datasourceCount=1,
                    catalogCache=caches.catalogCache,
                    assetAccessCache=caches.assetAccessCache,
                    legacyAccessCache=caches.legacyAccessCache,
                    fingerprintCache=caches.fingerprintCache,
                )
            visibility = visibilityByDs[datasourceId]
            if visibility is None:
                runVisible = False
                break
            allowed = await visibility.isVisible(
                MessageVisibilityInput(
                    role="assistant",
                    sql=sql,
                    policy_fingerprint=fingerprint,
                )
            )
            if not allowed:
                runVisible = False
                break
        if runVisible:
            visible.add(runId)
    return visible


async def isRunVisible(
    session: AsyncSession, *, runId: int, actor: CurrentUser
) -> bool:
    """单个运行的可见性重验（见 ``visibleRunIds``）。"""
    return bool(
        await visibleRunIds(session, runIds=[int(runId)], actor=actor)
    )


async def isolateRunReadForActor(
    session: AsyncSession,
    *,
    runId: int,
    read: AgentRunRead,
    actor: CurrentUser,
) -> AgentRunRead:
    """单运行读路径：重验 + 需要时隔离（生成新对象）。"""
    visible = await isRunVisible(session, runId=runId, actor=actor)
    return isolateRunRead(read, visible=visible)


async def isolateStepReadsForActor(
    session: AsyncSession,
    *,
    runId: int,
    steps: list[AgentRunStepRead],
    actor: CurrentUser,
) -> list[AgentRunStepRead]:
    """单运行步骤读路径：重验 + 需要时隔离（生成新对象）。"""
    visible = await isRunVisible(session, runId=runId, actor=actor)
    return isolateStepReads(steps, visible=visible)


def isolateRunRead(read: AgentRunRead, *, visible: bool) -> AgentRunRead:
    """不可见 ⇒ 生成隔离后的**新**读模型（不改入参、不动库）。"""
    if visible or read.final_answer is None:
        return read
    return read.model_copy(update={"final_answer": ISOLATED_HISTORY_CONTENT})


def isolateStepReads(
    steps: list[AgentRunStepRead], *, visible: bool
) -> list[AgentRunStepRead]:
    """不可见 ⇒ 步骤答案 / 观测输出隔离为中性占位（保留状态/计量字段）。"""
    if visible:
        return steps
    isolated: list[AgentRunStepRead] = []
    for step in steps:
        updates: dict[str, Any] = {}
        if step.answer is not None:
            updates["answer"] = ISOLATED_HISTORY_CONTENT
        if step.output_json is not None:
            updates["output_json"] = dict(_ISOLATED_STEP_OUTPUT)
        isolated.append(step.model_copy(update=updates) if updates else step)
    return isolated
