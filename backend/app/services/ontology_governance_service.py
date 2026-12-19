"""本体治理面板服务（ONT-03 · V1.4 T02 待办聚合 / T03 版本差异 / T04 影响展示）。

一句话：**在对象工作台里回答三个问题** ——

1. **T02 待办**：这个对象身上有哪些「待审 / 待校验 / 待决定」的在途件？
   ⇒ 按来源 + 稳定键去重，每条给出**跳回原审批页**的路径。
2. **T03 差异**：当前生效快照（V1）与待审候选（V2）差在哪？
   ⇒ 基于稳定字段键；**按对象作用域收窄**。
3. **T04 影响**：这次切换会碰到哪些下游？
   ⇒ 服务端计算 + 服务端裁剪；「影响未知」时如实说未知。

## 三条不可让步的口径

1. **不复制审批表**：待办是**引用**（kind + id + 稳定键 + 跳转路径），
   审批细节仍在原表里；本服务**不落表、不缓存、不搬运**备注 / 提交人 /
   内部检查结论。
2. **非管理员不获取治理细节**：责任人身份只对管理员下发；备注 / 提交人 /
   内部检查结论**任何角色都拿不到**（DTO 里根本没有这些字段）。
3. **影响按权威事实算**：影响面在服务端按治理元数据算，不按调用方权限算
   ⇒ 「权限不可解析」不可能被当成「无依赖」；裁剪只发生在展示层，且**如实
   报告裁剪条数**（区分「无影响」与「有但不可见」）。

## 直写污染的边界（任务书 T01）

治理表（``ontology_class`` / ``ontology_property`` …）**没有草稿 / 生效版分离**
⇒ 工作台的字段写入是**直写**（本体治理写面惯例），它改的是**治理表**，
**不是**已发布的快照。

⇒ 因此「待审 V2 不改变 V1 的正式查询」这条保证**由发布快照的不可变性承担**，
不是由治理表的写入承担：正式查询读的是 ``semantic_release`` 的 ACTIVE 快照
（``semantic_registry_service``），治理表被改不会改快照。
⇒ 本面板**只读**，不提供任何写入口 ⇒ 不引入新的直写面。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.discovery_pipeline_models import DiscoveryCandidate, DiscoveryProposal
from app.domain.document_pipeline_models import DocumentEntityRelationCandidate
from app.domain.semantic_release_models import SemanticRelease
from app.schemas.ontology_governance import (
    OWNER_ASSIGNED,
    OWNER_PENDING_MAINTAINANCE,
    TODO_DISCOVERY_CANDIDATE,
    TODO_PROPOSAL_REVIEW,
    TODO_RELATION_REVIEW,
    TODO_RELEASE_VALIDATION,
    GovernanceChangeRead,
    GovernanceDiffRead,
    GovernanceImpactItemRead,
    GovernanceImpactRead,
    GovernancePanelRead,
    GovernanceTodoRead,
)
from app.services.object_workbench_service import ObjectWorkbenchService
from app.services.ontology_impact_service import assessReleaseImpact, redactForActor
from app.services.semantic_diff_service import SemanticChange, diffManifests
from app.services.semantic_registry_service import semanticRegistry

logger = logging.getLogger(__name__)

#: 一次面板装配最多扫描多少条在途记录（防 N+1 与响应体失控）。
MAX_TODO_SCAN = 200
#: 一次面板最多返回多少条待办。
MAX_TODOS = 50
#: 一次面板最多返回多少条差异。
MAX_CHANGES = 100

#: 待审候选的状态集合（``semantic_release``）：DRAFT 待校验 / VALIDATED 待激活。
_CANDIDATE_RELEASE_STATUSES = ("DRAFT", "VALIDATED")
#: 在途提案的状态集合：DRAFT（含「退回修改」）/ IN_REVIEW 待审 / REJECTED 已驳回。
#:
#: ⚠️ **含 REJECTED**：任务书 T03「撤回或驳回后仍可核查原变更」⇒ 驳回件
#: 仍然出现在面板里（可点回原审批页查看原变更），而不是「消失」。
_INFLIGHT_PROPOSAL_STATUSES = ("DRAFT", "IN_REVIEW", "REJECTED")

#: 跳转路径（前端真实路由，见 ``frontend/src/App.tsx``）。
_HREF_PROPOSAL = "/discovery-review?proposalId={id}"
_HREF_RELEASE = "/semantic-release?releaseId={id}"
_HREF_CANDIDATE = "/discovery-review?candidateId={id}"
_HREF_RELATION = "/discovery-review?relationCandidateId={id}"


@dataclass(frozen=True, slots=True)
class _Todo:
    """面板内部的一条待办（不可变）。"""

    kind: str
    recordId: int
    title: str
    status: str
    source: str
    href: str
    owner: str | None
    updatedTime: Any = None

    @property
    def stableKey(self) -> str:
        return f"{self.kind}:{self.recordId}"


class OntologyGovernanceService:
    """治理面板装配（只读）。"""

    async def buildPanel(
        self,
        session: AsyncSession,
        code: str,
        *,
        userId: int | None,
        canMaintain: bool,
    ) -> GovernancePanelRead:
        """装配一个对象的治理面板。"""
        workbench = await ObjectWorkbenchService().buildWorkbench(
            session, code, userId=userId, canMaintain=canMaintain
        )
        scopeClassNames = frozenset(item.class_name for item in workbench.classes)
        todos = await self._collectTodos(
            session, code, scopeClassNames, canMaintain=canMaintain
        )
        baseline = await semanticRegistry.getActive(session, domainCode=None)
        candidate = await self._latestCandidate(session, scopeClassNames)
        diff = self._buildDiff(baseline, candidate, scopeClassNames)
        impact = await self._buildImpact(session, baseline, candidate, code, canMaintain)
        return GovernancePanelRead(
            code=code,
            can_maintain=canMaintain,
            enabled=True,
            todos=todos,
            diff=diff,
            impact=impact,
            coverage_note=(
                "影响面已核验维度：对象 / 指标 / 语义关系；"
                "尚未核验维度：清单 / 应用 / 文档（第五批 P1-05「C3 影响数据」交付面）。"
            ),
        )

    # ------------------------------------------------------------------
    # T02 待办聚合
    # ------------------------------------------------------------------

    async def _collectTodos(
        self,
        session: AsyncSession,
        code: str,
        scopeClassNames: frozenset[str],
        *,
        canMaintain: bool,
    ) -> list[GovernanceTodoRead]:
        """按对象聚合在途件（按来源 + 稳定键去重）。"""
        raw: list[_Todo] = []
        raw.extend(await self._proposalTodos(session, scopeClassNames))
        raw.extend(await self._releaseTodos(session, scopeClassNames))
        raw.extend(await self._candidateTodos(session, code))
        raw.extend(await self._relationTodos(session, scopeClassNames))

        # 去重：同来源同稳定键只留一条（按稳定键排序 ⇒ 结果稳定）。
        unique: dict[str, _Todo] = {}
        for todo in sorted(raw, key=lambda item: (item.kind, item.recordId)):
            unique.setdefault(todo.stableKey, todo)
        ordered = sorted(unique.values(), key=lambda item: (item.kind, item.recordId))
        return [
            GovernanceTodoRead(
                kind=todo.kind,
                stable_key=todo.stableKey,
                record_id=todo.recordId,
                title=todo.title,
                status=todo.status,
                source=todo.source,
                href=todo.href,
                owner_state=(
                    OWNER_ASSIGNED if (todo.owner or "").strip() else OWNER_PENDING_MAINTAINANCE
                ),
                # ⚠️ 责任人身份**只对管理员**下发（见模块文档串第 2 条）。
                owner=todo.owner if canMaintain else None,
                updated_time=todo.updatedTime,
            )
            for todo in ordered[:MAX_TODOS]
        ]

    async def _proposalTodos(
        self, session: AsyncSession, scopeClassNames: frozenset[str]
    ) -> list[_Todo]:
        """在途发现提案（待提交 / 待审 / 已驳回可回查）。"""
        rows = (
            await session.execute(
                select(DiscoveryProposal)
                .where(DiscoveryProposal.status.in_(_INFLIGHT_PROPOSAL_STATUSES))
                .order_by(DiscoveryProposal.id.desc())
                .limit(MAX_TODO_SCAN)
            )
        ).scalars().all()
        todos: list[_Todo] = []
        for row in rows:
            if not _manifestTouchesScope(_proposalManifest(row), scopeClassNames):
                continue
            todos.append(
                _Todo(
                    kind=TODO_PROPOSAL_REVIEW,
                    recordId=row.id,
                    title=row.title,
                    status=row.status,
                    source="discovery",
                    href=_HREF_PROPOSAL.format(id=row.id),
                    owner=row.proposer,
                    updatedTime=row.updated_time,
                )
            )
        return todos

    async def _releaseTodos(
        self, session: AsyncSession, scopeClassNames: frozenset[str]
    ) -> list[_Todo]:
        """待校验 / 待激活的语义发布。"""
        rows = (
            await session.execute(
                select(SemanticRelease)
                .where(SemanticRelease.status.in_(_CANDIDATE_RELEASE_STATUSES))
                .order_by(SemanticRelease.id.desc())
                .limit(MAX_TODO_SCAN)
            )
        ).scalars().all()
        todos: list[_Todo] = []
        for row in rows:
            if not _manifestTouchesScope(row.manifest_json, scopeClassNames):
                continue
            todos.append(
                _Todo(
                    kind=TODO_RELEASE_VALIDATION,
                    recordId=row.id,
                    title=f"语义发布 {row.version}",
                    status=row.status,
                    source="release",
                    href=_HREF_RELEASE.format(id=row.id),
                    owner=row.created_by,
                    updatedTime=row.updated_time,
                )
            )
        return todos

    async def _candidateTodos(
        self, session: AsyncSession, code: str
    ) -> list[_Todo]:
        """待决定的发现候选（挂到本对象上的）。"""
        rows = (
            await session.execute(
                select(DiscoveryCandidate)
                .where(
                    DiscoveryCandidate.status == "CANDIDATE",
                    (DiscoveryCandidate.linked_entity_code == code)
                    | (DiscoveryCandidate.target_code == code),
                )
                .order_by(DiscoveryCandidate.id.desc())
                .limit(MAX_TODO_SCAN)
            )
        ).scalars().all()
        return [
            _Todo(
                kind=TODO_DISCOVERY_CANDIDATE,
                recordId=row.id,
                title=row.target_code or row.table_name or f"发现候选 {row.id}",
                status=row.status,
                source="discovery",
                href=_HREF_CANDIDATE.format(id=row.id),
                owner=row.decided_by,
                updatedTime=row.updated_time,
            )
            for row in rows
        ]

    async def _relationTodos(
        self, session: AsyncSession, scopeClassNames: frozenset[str]
    ) -> list[_Todo]:
        """待复审的文档关联候选（路径 A：按本体类名挂到本对象作用域）。"""
        if not scopeClassNames:
            return []
        rows = (
            await session.execute(
                select(DocumentEntityRelationCandidate)
                .where(
                    DocumentEntityRelationCandidate.status == "PENDING",
                    DocumentEntityRelationCandidate.entity_type == "ONTOLOGY_CLASS",
                    DocumentEntityRelationCandidate.entity_key.in_(sorted(scopeClassNames)),
                )
                .order_by(DocumentEntityRelationCandidate.id.desc())
                .limit(MAX_TODO_SCAN)
            )
        ).scalars().all()
        return [
            _Todo(
                kind=TODO_RELATION_REVIEW,
                recordId=row.id,
                title=f"{row.entity_key} -[{row.relation_type}]-> 文档关联候选",
                status=row.status,
                source="document",
                href=_HREF_RELATION.format(id=row.id),
                owner=row.reviewed_by,
                updatedTime=row.updated_time,
            )
            for row in rows
        ]

    # ------------------------------------------------------------------
    # T03 版本差异
    # ------------------------------------------------------------------

    async def _latestCandidate(
        self, session: AsyncSession, scopeClassNames: frozenset[str]
    ) -> SemanticRelease | None:
        """最新的待审候选发布（按 id 倒序取第一个命中作用域的）。"""
        if not scopeClassNames:
            return None
        rows = (
            await session.execute(
                select(SemanticRelease)
                .where(SemanticRelease.status.in_(_CANDIDATE_RELEASE_STATUSES))
                .order_by(SemanticRelease.id.desc())
                .limit(MAX_TODO_SCAN)
            )
        ).scalars().all()
        for row in rows:
            if _manifestTouchesScope(row.manifest_json, scopeClassNames):
                return row
        return None

    def _buildDiff(
        self,
        baseline: Any,
        candidate: SemanticRelease | None,
        scopeClassNames: frozenset[str],
    ) -> GovernanceDiffRead:
        """生效快照 vs 候选的差异（按对象作用域收窄）。"""
        baseManifest = baseline.manifest if baseline is not None else {}
        if candidate is None:
            return GovernanceDiffRead(
                baseline_release_id=baseline.id if baseline is not None else None,
                baseline_version=baseline.version if baseline is not None else None,
                change_count=0,
                note="当前没有待审候选（无 DRAFT / VALIDATED 发布命中本对象作用域）。",
            )
        diff = diffManifests(baseManifest, candidate.manifest_json)
        changes = tuple(
            change for change in diff.changes if _changeTouchesScope(change, scopeClassNames)
        )
        shown = changes[:MAX_CHANGES]
        return GovernanceDiffRead(
            baseline_release_id=baseline.id if baseline is not None else None,
            baseline_version=baseline.version if baseline is not None else None,
            candidate_release_id=candidate.id,
            candidate_version=candidate.version,
            candidate_status=candidate.status,
            change_count=len(shown),
            breaking_count=sum(1 for change in shown if change.severity == "BREAKING"),
            additive_count=sum(1 for change in shown if change.severity == "ADDITIVE"),
            cosmetic_count=sum(1 for change in shown if change.severity == "COSMETIC"),
            has_breaking_changes=any(change.severity == "BREAKING" for change in shown),
            overall_risk_level=diff.overallRiskLevel,
            covered_sections=list(diff.coveredSections),
            uncovered_sections=list(diff.uncoveredSections),
            partial=diff.isPartial,
            changes=[
                GovernanceChangeRead(
                    kind=change.kind,
                    severity=change.severity,
                    risk_level=change.riskLevel,
                    section=change.section,
                    target=change.target,
                    field=change.field,
                    before=change.before,
                    after=change.after,
                )
                for change in shown
            ],
            note=(
                "差异按稳定字段键比较（字段换序不产生假差异）；"
                "「未覆盖分区」= 该分区不在本次比较范围（指标 / KPI 口径等）⇒ "
                "「无破坏性变更」只在本面板披露的覆盖范围内成立。"
            ),
        )

    # ------------------------------------------------------------------
    # T04 影响展示
    # ------------------------------------------------------------------

    async def _buildImpact(
        self,
        session: AsyncSession,
        baseline: Any,
        candidate: SemanticRelease | None,
        code: str,
        canMaintain: bool,
    ) -> GovernanceImpactRead | None:
        """影响面核验结果（服务端裁剪）。"""
        if candidate is None:
            return None
        assessment = await assessReleaseImpact(
            session,
            baselineManifest=baseline.manifest if baseline is not None else None,
            candidateManifest=candidate.manifest_json,
        )
        # 管理员不做裁剪；非管理员只看得到本对象（= 唯一已接线的一跳可见性口径）。
        visible = None if canMaintain else frozenset({code})
        redacted, redactedCount = redactForActor(
            assessment, visibleObjectCodes=visible
        )
        return GovernanceImpactRead(
            state=redacted.state,
            blocks_activation=redacted.blocksActivation,
            covered_dimensions=list(redacted.coveredDimensions),
            pending_dimensions=list(redacted.pendingDimensions),
            items=[
                _impactItemRead(item)
                for item in redacted.items
            ],
            redacted_count=redactedCount,
            detail=redacted.detail,
        )


def _impactItemRead(item: Any) -> GovernanceImpactItemRead:
    return GovernanceImpactItemRead(
        kind=item.kind,
        key=item.key,
        label=item.label,
        path=item.path,
        class_names=list(item.classNames),
    )


def _manifestTouchesScope(manifest: Any, scopeClassNames: frozenset[str]) -> bool:
    """一份 manifest 是否**命中**给定作用域（按类名，忽略顺序）。"""
    if not scopeClassNames or not isinstance(manifest, dict):
        return False
    classes = manifest.get("classes")
    if not isinstance(classes, list):
        return False
    for item in classes:
        if not isinstance(item, dict):
            continue
        name = item.get("className")
        if isinstance(name, str) and name in scopeClassNames:
            return True
    return False


def _proposalManifest(proposal: DiscoveryProposal) -> Any:
    """提案载荷里的候选 manifest（``diff_json.manifest``）。"""
    diffJson = proposal.diff_json or {}
    return diffJson.get("manifest")


def _changeTouchesScope(change: SemanticChange, scopeClassNames: frozenset[str]) -> bool:
    """一条差异是否命中作用域（类级 / 属性级按类名；JOIN / 绑定按目标串前缀）。"""
    if not scopeClassNames:
        return False
    target = change.target
    if target in scopeClassNames:
        return True
    for separator in (".", "#"):
        if separator in target and target.split(separator, 1)[0] in scopeClassNames:
            return True
    return False
