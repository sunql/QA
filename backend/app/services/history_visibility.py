"""P0-09 T02：**当前可见消息集合**的统一生成器。

## 为什么需要单独一层

P0-08 C05 把「撤权后不得靠会话所有权继续查看失权内容」落成了一条逐条隔离规则
（``session_access_revalidation.isolateUnverifiableHistory``）。但那条规则原先只
接在 ``GET /sessions/{id}/messages`` 上：

| 入口 | 撤权前状态 |
|---|---|
| 历史回放（``/messages``） | 已隔离 |
| PDF 导出（``buildExportPayload``） | **直出** ``sql_generated`` / 图表 / 多步快照 |
| 续问上下文（``chat_context._loadRecentRounds``） | **直出**正文 + SQL 进模型 |
| 证据列表（``/evidences``） | 仅会话级复核（部分撤权时照出 SQL） |

⇒ 同一会话「页面看不到、导出/续问/证据却看得到」。本模块把判定抽成
**一个可复用的求值器**，四个入口各自调用同一份逻辑（数据集 / 权限来源 /
阈值都不再复制）。

## 语义（与 P0-08 C05 逐字一致）

- 只在能复核的身份上生效：``dbUserId`` 为空（stub / anonymous）或 admin ⇒
  **不做**逐条过滤（与 P0-07 入口同口径，admin 保持跨用户视角）；
- assistant 行才可能被隔离（user 行是本人提问，隔离会破坏对话结构）；
- 文档引用按**当前**文档状态复核（归档 / 密级 / AI 上下文开关）；
- SQL 按**完整资产键**复核（asset 模式，P0-09 T01）或裸名（legacy）；
- 图表 / 明细 / 多步快照：多步逐步复核 SQL；单步无 SQL 无法归因时按会话级
  数据源绑定判断；
- **幂等**：只生成新的消息对象 / 布尔判定，不改 ``session_message`` 原行；
  恢复授权后同一请求又能看到原内容。
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.domain.exceptions import TableAclUnavailable
from app.domain.models import DataSource, DocumentCatalog, SessionMessage, SessionQueryState
from app.domain.schemas import ChatMessageRead, SessionMessagesResponse
from app.services.data_asset_catalog import AssetCatalog
from app.services.data_permission_asset_service import (
    EffectiveAssetAccess,
    resolveEffectiveAssets,
)
from app.services.data_permission_resolver import (
    AssetReferenceUnresolved,
    computeCurrentFingerprint,
    resolveReferencedAssets,
)
from app.services.data_permission_service import (
    EffectiveTableAccess,
    getDataPermissionService,
)
from app.services.data_table_keys import extractReferencedTables
from app.services.dependency_status import (
    DEPENDENCY_STATUS_COMPLETE,
    DEPENDENCY_STATUS_NARROWED,
    DEPENDENCY_STATUS_UNKNOWN,
    deriveDependencyStatus,
)
from app.services.document_clearance import buildClearanceFilter
from app.services.sensitive_access_gate import assetModeOf

logger = logging.getLogger(__name__)

__all__ = [
    "HistoryVisibility",
    "ISOLATED_HISTORY_CONTENT",
    "MessageVisibilityInput",
    "MessageVisibilityVerdict",
    "PromptStateView",
    "VisibilityCaches",
    "filterVisibleEvidences",
    "isolateUnverifiableHistory",
    "sqlStillAllowed",
    "stateForPrompt",
]

#: 被隔离回答的占位正文（中性，不含原正文 / 引用 / 附件地址 / 费用）。
ISOLATED_HISTORY_CONTENT = "该回答依赖的数据权限已变更，内容已隔离；如需继续，请重新发起查询。"

_ACTIVE_DOCUMENT_STATUS = "ACTIVE"


@dataclass(frozen=True)
class MessageVisibilityInput:
    """判定所需的**最小**消息投影（从 ``ChatMessageRead`` / ORM 行构造）。

    只放「可能泄漏数据」的字段：正文本身不参与判定（隔离时整条替换），
    但调用方需要保留原对象用于生成结果。
    """

    role: str
    sql: str | None = None
    citations: list[dict] | None = None
    chart_option: dict | None = None
    table_option: dict | None = None
    steps_snapshot: list[dict] | None = None
    #: 执行时权限判定指纹（P1-03.T01 / 0209）。NULL = 未知 ⇒ J03 无法判定，
    #: 维持既有资产级核对语义（决策项，见 dependency-contract summary「未做」）。
    policy_fingerprint: str | None = None

    @classmethod
    def fromChatMessage(cls, message: ChatMessageRead) -> MessageVisibilityInput:
        return cls(
            role=message.role,
            sql=message.sql,
            citations=message.citations,
            chart_option=message.chart_option,
            table_option=message.table_option,
            steps_snapshot=message.steps_snapshot,
            policy_fingerprint=message.policy_fingerprint,
        )

    @classmethod
    def fromSessionMessage(cls, row: SessionMessage) -> MessageVisibilityInput:
        return cls(
            role=row.role,
            sql=row.sql_generated,
            policy_fingerprint=row.policy_fingerprint,
            citations=row.citations,
            chart_option=row.chart_option,
            table_option=row.table_option,
            steps_snapshot=row.steps_snapshot,
        )


@dataclass(frozen=True)
class MessageVisibilityVerdict:
    """一条消息的求值结果 + 数据依赖范围状态（P1-03.T02）。

    ``visible`` 与既有 ``isVisible`` 语义**逐字相同**（隔离判定）。
    ``policyStatus`` 是**新增的标记**（complete / narrowed / unknown），
    用于把「范围不可知」显式标出来（``unknown`` ⇒ 不可证），
    不改变任何放行行为。
    """

    visible: bool
    #: complete / narrowed / unknown；``None`` = 该消息无可核对的数据依赖。
    #: 字段名与兄弟投影 ``MessageVisibilityInput`` 及 DTO 一律 snake_case。
    policy_status: str | None = None


async def sqlStillAllowed(
    *,
    session: AsyncSession,
    datasource: DataSource,
    userId: int,
    username: str,
    sql: str,
    catalogCache: dict[int, AssetCatalog] | None = None,
    assetAccessCache: dict[int, EffectiveAssetAccess] | None = None,
    legacyAccessCache: dict[int, EffectiveTableAccess] | None = None,
) -> bool:
    """该 SQL 当前是否仍被允许（True=允许；无法解析 / 失权 ⇒ False）。

    **口径按数据源模式分流**（与执行层 `data_access_guard` 同源）：

    - asset：SQL → 完整资产键（``resolveReferencedAssets``）⇒ 与有效授权集
      逐字段比对；引用无法解析 ⇒ 不允许（隔离 / 隐藏）。
    - legacy：裸表名抽取 ⇒ 与有效表集比对；解析失败 ⇒ 不允许。
    - 表级 ACL 总开关关闭 ⇒ 允许（与执行层同序）。

    授权集按数据源缓存在调用方传入的 dict 里（一次请求一份权威快照）。
    读授权失败（``TableAclUnavailable``）向上传播 —— 系统故障不得伪装成
    「无权限」或「已隔离」。
    """
    if not datasource.table_acl_enabled:
        return True

    if assetModeOf(datasource) == "asset":
        try:
            assets = await resolveReferencedAssets(
                session,
                datasource=datasource,
                sql=sql,
                catalogCache=catalogCache,
            )
        except AssetReferenceUnresolved:
            return False
        if not assets:
            return True
        access = (
            None
            if assetAccessCache is None
            else assetAccessCache.get(datasource.id)
        )
        if access is None:
            access = await resolveEffectiveAssets(
                session,
                user_id=userId,
                datasource_id=datasource.id,
                username=username,
            )
            if assetAccessCache is not None:
                assetAccessCache[datasource.id] = access
        return bool(access.fullAccess or set(assets) <= set(access.assets))

    dialect = str(getattr(datasource.type, "value", datasource.type))
    try:
        tables = extractReferencedTables(sql, dialect)
    except TableAclUnavailable:
        return False
    if not tables:
        return True
    access = (
        None
        if legacyAccessCache is None
        else legacyAccessCache.get(datasource.id)
    )
    if access is None:
        access = await getDataPermissionService().resolveEffective(
            session,
            user_id=userId,
            datasource_id=datasource.id,
            authoritative=True,
        )
        if legacyAccessCache is not None:
            legacyAccessCache[datasource.id] = access
    if access.fullAccess:
        return True
    return set(tables) <= set(access.tables)


@dataclass
class VisibilityCaches:
    """请求内可**跨会话共享**的快照（P1-03.T02）。

    会话列表路径一次要复核几十个会话，而每个会话的目录 / 授权读取按
    数据源归键 ⇒ 同一请求内（同一用户）跨会话共享是安全的，也避免
    「每会话一份缓存」把权威读放大成 N 次（安全审查 M-3）。

    - 目录 / 授权快照：按**数据源 id** 归键；
    - 当前指纹：按 **(数据源 id, SQL)** 归键 —— 指纹随（用户, 数据源, SQL）
      而定；用户在同一请求内固定 ⇒ 键里不必带用户，但**必须**带数据源
      （不同会话可能绑不同数据源）。
    """

    catalogCache: dict[int, AssetCatalog] = field(default_factory=dict)
    assetAccessCache: dict[int, EffectiveAssetAccess] = field(default_factory=dict)
    legacyAccessCache: dict[int, EffectiveTableAccess] = field(default_factory=dict)
    fingerprintCache: dict[tuple[int, str], str | None] = field(default_factory=dict)


@dataclass
class HistoryVisibility:
    """一次请求内的可见性求值器（数据源 / 目录缓存 / 密级只取一次）。

    用 ``HistoryVisibility.build`` 构造；``build`` 返回 ``None`` 表示
    「本请求不做逐条过滤」（未校验身份 / admin），调用方按原样放行。
    """

    session: AsyncSession
    userId: int
    username: str
    user: CurrentUser
    datasource: DataSource | None
    datasourceCount: int
    #: 文档密级清单（惰性：只有引用型消息才需要查 l3_acl/users）。
    clearance: list[str] | None = None
    catalogCache: dict[int, AssetCatalog] = field(default_factory=dict)
    # 请求级授权快照：每个数据源只从权威源读一次（READ COMMITTED 下与逐条
    # 复核等价），避免每条消息都新开两个会话（安全审查 M-3 资源放大）。
    assetAccessCache: dict[int, EffectiveAssetAccess] = field(default_factory=dict)
    legacyAccessCache: dict[int, EffectiveTableAccess] = field(default_factory=dict)
    #: 请求内「当前指纹」缓存（按 (数据源 id, SQL)，P1-03.T02）：收窄判定与
    #: 状态标记共用同一份重算结果，避免同一条 SQL 重算两次。
    fingerprintCache: dict[tuple[int, str], str | None] = field(default_factory=dict)

    @classmethod
    async def build(
        cls,
        session: AsyncSession,
        *,
        sessionId: str,
        user: CurrentUser,
        sharedCaches: VisibilityCaches | None = None,
    ) -> HistoryVisibility | None:
        """构造求值器；不可/不必逐条复核时返回 ``None``。

        ``sharedCaches``：同一请求内复核**多个会话**时传入同一份缓存，
        让按数据源归键的目录 / 授权 / 指纹快照只读一次（M-3 资源放大）。
        """
        if user.dbUserId is None or "admin" in (user.roles or []):
            return None
        datasourceIds = await _distinctDatasourceIds(session, sessionId)
        datasource = (
            await session.get(DataSource, datasourceIds[0])
            if len(datasourceIds) == 1
            else None
        )
        caches = sharedCaches or VisibilityCaches()
        return cls(
            session=session,
            userId=user.dbUserId,
            username=user.userId,
            user=user,
            datasource=datasource,
            datasourceCount=len(datasourceIds),
            catalogCache=caches.catalogCache,
            assetAccessCache=caches.assetAccessCache,
            legacyAccessCache=caches.legacyAccessCache,
            fingerprintCache=caches.fingerprintCache,
        )

    async def isVisible(self, message: MessageVisibilityInput) -> bool:
        """该条消息当前是否可原样展示（True）/ 必须隔离（False）。

        只判可见性（不产出范围状态）——只关心布尔结果的调用方
        （续问上下文 / 证据过滤）不必付状态标记的代价；两者共用同一份
        指纹缓存，结果与 ``evaluate(...).visible`` 逐字相同。
        """
        return await self._evaluateVisible(message)

    async def evaluate(self, message: MessageVisibilityInput) -> MessageVisibilityVerdict:
        """求值 + 依赖范围状态（一次指纹重算，两处共用）。

        ``visible`` 与 ``isVisible`` 逐字相同；``policyStatus`` 是**新增标记**：
        ``complete``（范围可证且规则未变）/ ``narrowed``（范围已收窄）/
        ``unknown``（**不可证**）/ ``None``（无可核对的数据依赖）。
        """
        visible = await self._evaluateVisible(message)
        return MessageVisibilityVerdict(
            visible=visible,
            policy_status=await self._dependencyStatus(message),
        )

    async def _evaluateVisible(self, message: MessageVisibilityInput) -> bool:
        """可见性判定本体（不产出范围状态）。"""
        if message.role != "assistant":
            # user 行只是本人的提问，不是「旧结果」；隔离它会破坏对话结构。
            return True

        # 文档问答引用：按**当前**文档状态复核（归档 / 密级 / AI 上下文开关）。
        # 与 SQL 同时存在时**两者都要过**（任一无据 ⇒ 隔离）。
        if message.citations:
            clearance = self.clearance
            if clearance is None:
                clearance = await buildClearanceFilter(self.session, self.user)
                self.clearance = clearance
            if await _citationsUnverifiable(
                self.session, message.citations, clearance
            ):
                return False

        # SQL 结果：必须能归因到唯一数据源，且所需表仍在授权范围内。
        if message.sql:
            if self.datasource is None or self.datasourceCount != 1:
                return False
            if not await self._sqlStillAllowed(message.sql):
                return False
            # J03 消费半边（P1-03.T01 契约）：资产仍被授权 ⇒ 再比对**执行时**
            # 指纹与当前指纹。不一致 ⇒ 行/列/脱敏范围已收窄 ⇒ 旧聚合值
            # （在更宽策略下算出的）不得继续展示。无法重算（引用解析不出）
            # ⇒ 维持资产级判定结果（本批不改 unknown/narrowed 之外的语义）。
            if message.policy_fingerprint:
                current = await self._currentFingerprintCached(message.sql)
                if current is not None and current != message.policy_fingerprint:
                    logger.warning(
                        "event=HISTORY_POLICY_NARROWED user=%s ds=%s "
                        "recorded=%s current=%s",
                        self.userId,
                        self.datasource.id,
                        message.policy_fingerprint,
                        current,
                    )
                    return False
            return True

        # 多步快照（asset / legacy 两种口径都逐步复核）：顶层 sql=NULL，
        # 每步 SQL 与结果行（chartOption/tableOption）在快照里。
        if message.steps_snapshot is not None:
            if self.datasource is None or self.datasourceCount != 1:
                return False
            return not await self._stepsSnapshotNoLongerAllowed(
                message.steps_snapshot
            )

        # 图表 / 明细表，但没有 SQL / 快照可核对来源 ⇒ 只能按会话级绑定判断。
        if message.chart_option is not None or message.table_option is not None:
            # 唯一数据源 ⇒ 会话级复核（revalidateSessionReadAccess）已覆盖；
            # 无绑定 / 多源无法归因 ⇒ 隔离，避免放行无法核验的旧结果。
            return not (self.datasource is None or self.datasourceCount != 1)

        return True

    async def _sqlStillAllowed(self, sql: str) -> bool:
        datasource = self.datasource
        assert datasource is not None  # 调用方已判
        return await sqlStillAllowed(
            session=self.session,
            datasource=datasource,
            userId=self.userId,
            username=self.username,
            sql=sql,
            catalogCache=self.catalogCache,
            assetAccessCache=self.assetAccessCache,
            legacyAccessCache=self.legacyAccessCache,
        )

    async def _currentFingerprint(self, sql: str) -> str | None:
        """当前授权下这条 SQL 的判定指纹（与执行守卫同一套输入）。"""
        datasource = self.datasource
        assert datasource is not None
        return await computeCurrentFingerprint(
            self.session,
            datasource=datasource,
            sql=sql,
            user_id=self.userId,
            username=self.username,
            catalogCache=self.catalogCache,
            assetAccessCache=self.assetAccessCache,
        )

    async def _currentFingerprintCached(self, sql: str) -> str | None:
        """请求内按 (数据源 id, SQL) 缓存的当前指纹（收窄判定与状态标记共用）。

        键**必须**带数据源 id：同一请求里不同会话可能绑不同数据源，
        同一段 SQL 在不同数据源下的判定指纹不同。
        """
        datasource = self.datasource
        if datasource is None:
            return None
        key = (datasource.id, sql)
        if key not in self.fingerprintCache:
            self.fingerprintCache[key] = await self._currentFingerprint(sql)
        return self.fingerprintCache[key]

    async def _dependencyStatus(self, message: MessageVisibilityInput) -> str | None:
        """该消息的数据依赖范围状态（P1-03.T02/V1.2）；无可核对依赖时 ``None``。

        - 有 SQL 且记录了执行时指纹 ⇒ 与当前重算值比对 ⇒ complete / narrowed；
        - 有 SQL 但**未**记录指纹（存量行 / 无身份路径 / 无数据执行）
          ⇒ ``unknown``（**不可证**）；
        - 多步（顶层无单条 SQL）：逐步读取 ``steps_snapshot[].dependency`` 的
          指纹比对，全 complete ⇒ complete、任一 narrowed ⇒ narrowed、任一缺失/
          不可算 ⇒ unknown（旧版无 dependency 字段 = unknown，不默认有权）。
        """
        if message.role != "assistant":
            return None
        hasDependency = (
            bool(message.sql)
            or message.steps_snapshot is not None
            or message.chart_option is not None
            or message.table_option is not None
        )
        if not hasDependency:
            return None
        if not message.sql:
            if message.steps_snapshot is not None:
                return await self._stepsDependencyStatus(message.steps_snapshot)
            return DEPENDENCY_STATUS_UNKNOWN
        if not message.policy_fingerprint:
            return DEPENDENCY_STATUS_UNKNOWN
        if self.datasource is None or self.datasourceCount != 1:
            # 无法归因到唯一数据源（多源 / 无绑定）⇒ 当前范围算不出来
            # ⇒ **不可证**。注意不能在此之前调 `_currentFingerprint`
            #（它要求唯一数据源）。
            return DEPENDENCY_STATUS_UNKNOWN
        current = await self._currentFingerprintCached(message.sql)
        return deriveDependencyStatus(
            recorded=message.policy_fingerprint,
            current=current,
        )

    async def _stepsDependencyStatus(self, snapshot: list[dict]) -> str:
        """多步依赖范围状态：逐步比对 dependency 指纹并合取。"""
        if self.datasource is None or self.datasourceCount != 1:
            return DEPENDENCY_STATUS_UNKNOWN
        statuses: list[str] = []
        for entry in snapshot:
            if not isinstance(entry, dict):
                return DEPENDENCY_STATUS_UNKNOWN
            sql = entry.get("sql")
            if not isinstance(sql, str) or not sql.strip():
                continue
            dependency = entry.get("dependency")
            recorded = (
                dependency.get("fingerprint")
                if isinstance(dependency, dict)
                else None
            )
            if not isinstance(recorded, str) or not recorded:
                statuses.append(DEPENDENCY_STATUS_UNKNOWN)
                continue
            current = await self._currentFingerprintCached(sql)
            statuses.append(
                deriveDependencyStatus(recorded=recorded, current=current)
            )
        if not statuses:
            return DEPENDENCY_STATUS_UNKNOWN
        if DEPENDENCY_STATUS_NARROWED in statuses:
            return DEPENDENCY_STATUS_NARROWED
        if all(status == DEPENDENCY_STATUS_COMPLETE for status in statuses):
            return DEPENDENCY_STATUS_COMPLETE
        return DEPENDENCY_STATUS_UNKNOWN

    async def _stepsSnapshotNoLongerAllowed(self, snapshot: list[dict]) -> bool:
        """多步快照逐步复核（True ⇒ 隔离整条汇总回答）。

        每步两关：① SQL 引用资产仍被授权；② 若该步带 dependency 指纹且与当前
        重算指纹不等 ⇒ 该步范围已收窄（旧值不可展示；整条复合回答无法拆分 ⇒ 隔离）。
        缺失 dependency（旧记录）维持既有资产级语义（状态层标记 unknown）。
        """
        hasPayload = False
        sawSql = False
        for entry in snapshot:
            if not isinstance(entry, dict):
                return True
            sql = entry.get("sql")
            if not isinstance(sql, str) or not sql.strip():
                if (
                    entry.get("chartOption") is not None
                    or entry.get("tableOption") is not None
                ):
                    hasPayload = True
                continue
            sawSql = True
            if not await self._sqlStillAllowed(sql):
                return True
            dependency = entry.get("dependency")
            recorded = (
                dependency.get("fingerprint")
                if isinstance(dependency, dict)
                else None
            )
            if isinstance(recorded, str) and recorded:
                current = await self._currentFingerprintCached(sql)
                if current is not None and current != recorded:
                    logger.warning(
                        "event=HISTORY_POLICY_NARROWED step=multi user=%s ds=%s "
                        "recorded=%s current=%s",
                        self.userId,
                        self.datasource.id if self.datasource is not None else None,
                        recorded,
                        current,
                    )
                    return True
        if not sawSql:
            return hasPayload
        return False


async def isolateUnverifiableHistory(
    session: AsyncSession,
    *,
    sessionId: str,
    user: CurrentUser,
    response: SessionMessagesResponse,
) -> SessionMessagesResponse:
    """``GET /messages`` 的隔离薄封装（其它入口用 ``HistoryVisibility`` 自行求值）。"""
    if not response.messages:
        return response
    visibility = await HistoryVisibility.build(session, sessionId=sessionId, user=user)
    if visibility is None:
        return response

    isolatedMessages: list[ChatMessageRead] = []
    changed = False
    for message in response.messages:
        verdict = await visibility.evaluate(
            MessageVisibilityInput.fromChatMessage(message)
        )
        if verdict.visible:
            stamped = _withPolicyStatus(message, verdict.policy_status)
        else:
            stamped = _withPolicyStatus(
                _isolateMessage(message), verdict.policy_status
            )
            changed = True
        if stamped != message:
            changed = True
        isolatedMessages.append(stamped)

    if not changed:
        return response
    return response.model_copy(update={"messages": isolatedMessages})


def _withPolicyStatus(
    message: ChatMessageRead, status: str | None
) -> ChatMessageRead:
    """附加依赖范围状态（不可变约定：生成新对象，不改入参）。"""
    if status is None or message.policy_status == status:
        return message
    return message.model_copy(update={"policy_status": status})


def _isolateMessage(message: ChatMessageRead) -> ChatMessageRead:
    """生成隔离后的**新**消息对象（不修改入参，保持不可变约定）。"""
    return message.model_copy(
        update={
            "content": ISOLATED_HISTORY_CONTENT,
            "sql": None,
            "chart_type": None,
            "chart_option": None,
            "table_option": None,
            "visual_rationale": None,
            "query_plan": None,
            "steps_snapshot": None,
            "agent_trace": None,
            "report_sections": None,
            "citations": None,
            # CHAT-02 V1.5.2：隔离后的回答不得再携带可下钻目标（撤权后不复用
            # 失权快照；目标里的运行号 / 执行号 / 权限指纹一并清空）。
            "analysis_target": None,
        }
    )


async def _citationsUnverifiable(
    session: AsyncSession,
    citations: list[dict],
    clearance: list[str],
) -> bool:
    """引用里任一文档当前不可达 ⇒ 隔离（True）。

    A03.03：**版本这一维也要核**。带版本号的引用若其版本行已被清理
    （或不属于该文档）⇒ 回查已失效 ⇒ 该引用不可追溯 ⇒ 整条回答隔离。

    ⚠️ **没有版本号的引用（v1 检索态）不因此隔离**：它们本来就没有版本
    维度，隔离会把整段历史问答清空（过度处置）。它们的「版本未知」由
    :mod:`app.services.citation_target_service` 如实标注，**不得**在点开
    时被最新版顶替（前端按版本号回查）。
    """
    documentIds: set[str] = set()
    for citation in citations:
        if not isinstance(citation, dict):
            return True
        documentId = citation.get("document_id")
        if not documentId:
            # 没有文档标识 ⇒ 无法核对来源 ⇒ 隔离。
            return True
        documentIds.add(str(documentId))
    if not documentIds:
        return False

    rows = (
        await session.execute(
            select(
                DocumentCatalog.document_id,
                DocumentCatalog.status,
                DocumentCatalog.security_level,
                DocumentCatalog.ai_context_enabled,
            ).where(DocumentCatalog.document_id.in_(documentIds))
        )
    ).all()
    accessible = {
        row.document_id
        for row in rows
        if _statusOf(row.status) == _ACTIVE_DOCUMENT_STATUS
        and _levelOf(row.security_level) in clearance
        and bool(row.ai_context_enabled)
    }
    if not documentIds.issubset(accessible):
        return True

    return await _citationVersionsUnverifiable(session, citations)


async def _citationVersionsUnverifiable(
    session: AsyncSession,
    citations: list[dict],
) -> bool:
    """带版本号的引用：版本行查不到 / 不属于该文档 ⇒ 不可追溯 ⇒ 隔离。

    没有版本号的引用（v1 检索态）⇒ **跳过**（版本未知 ≠ 版本已失效）。
    """
    from app.services.citation_target_service import (
        CITATION_TARGET_UNKNOWN_VERSION,
        resolveCitationTargets,
    )

    targets = await resolveCitationTargets(session, citations)
    return any(
        target.status == CITATION_TARGET_UNKNOWN_VERSION for target in targets
    )


async def _distinctDatasourceIds(
    session: AsyncSession, sessionId: str
) -> list[int]:
    rows = (
        await session.execute(
            select(SessionQueryState.datasource_id)
            .where(
                SessionQueryState.session_id == sessionId,
                SessionQueryState.datasource_id.is_not(None),
            )
            .distinct()
        )
    ).scalars().all()
    return [int(value) for value in rows]


def _requiresAssetVerification(datasource: DataSource | None) -> bool:
    return (
        datasource is not None
        and datasource.table_acl_enabled
        and assetModeOf(datasource) == "asset"
    )


@dataclass(frozen=True)
class PromptStateView:
    """``_buildStatePrompt`` 所需字段的**只读快照**（不改 ORM 实例）。"""

    last_question: str | None
    last_plan: dict | None
    last_sql: str | None
    last_result_columns: list | None
    recent_rounds: list
    inheritance_snapshot: dict | None


async def stateForPrompt(session: AsyncSession, *, state, user: CurrentUser | None):
    """把``session_query_state``里**已失权**的上一轮查询从注入文本里摘掉。

    续问上下文有**两个**来源：``session_message``（已由求值器过滤）和
    ``session_query_state`` 的 ``last_sql`` / ``last_plan`` / ``last_result_columns``
    / ``recent_rounds``。只过滤前者等于「页面看不到，模型仍看得到上一轮 SQL」。

    规则（与消息隔离同口径）：

    - ``last_sql`` 当前不可见 ⇒ 上一轮问题 / 计划 / SQL / 结果列 / 继承快照
      **整块**不注入（它们描述同一轮查询）；
    - ``recent_rounds`` 逐条按 ``s``（该轮 SQL）复核，失权条目剔除；
    - 不可判定的身份（``dbUserId`` 为空 / admin）⇒ 原样返回（零行为变化）。
    """
    if user is None:
        return state
    visibility = await HistoryVisibility.build(
        session, sessionId=state.session_id, user=user
    )
    if visibility is None:
        return state

    # 以**最后一条 assistant 消息**为准（多步汇总的消息 sql 恒为 NULL，只看
    # last_sql 会让它的计划 / 继承字段漏过去）；没有消息时退回 last_sql。
    lastAssistantRows = (
        (
            await session.execute(
                select(SessionMessage)
                .where(
                    SessionMessage.session_id == state.session_id,
                    SessionMessage.role == "assistant",
                )
                .order_by(
                    SessionMessage.created_time.desc(),
                    SessionMessage.id.desc(),
                )
                .limit(1)
            )
        )
        .scalars()
        .all()
    )
    lastAssistant = lastAssistantRows[0] if lastAssistantRows else None
    if lastAssistant is not None:
        lastVisible = await visibility.isVisible(
            MessageVisibilityInput.fromSessionMessage(lastAssistant)
        )
    elif state.last_sql:
        lastVisible = await visibility.isVisible(
            MessageVisibilityInput(role="assistant", sql=state.last_sql)
        )
    else:
        lastVisible = True

    recent: list = []
    for round_ in state.recent_rounds or []:
        if isinstance(round_, dict):
            sql = round_.get("s")
            if sql and not await visibility.isVisible(
                MessageVisibilityInput(role="assistant", sql=str(sql))
            ):
                continue
        recent.append(round_)

    return PromptStateView(
        last_question=state.last_question if lastVisible else None,
        last_plan=state.last_plan if lastVisible else None,
        last_sql=state.last_sql if lastVisible else None,
        last_result_columns=state.last_result_columns if lastVisible else None,
        recent_rounds=recent,
        inheritance_snapshot=state.inheritance_snapshot if lastVisible else None,
    )


async def filterVisibleEvidences(
    session: AsyncSession,
    rows: list,
    *,
    user: CurrentUser,
) -> list:
    """证据行按**当前**数据权限过滤（P0-09 T02 的证据入口）。

    ``SQL_QUERY`` 型 evidence 的 ``payload`` 带 ``sql`` + ``datasource_id``：

    - 两种口径都逐行复核（asset 完整资产键 / legacy 裸名，见
      ``sqlStillAllowed``）—— 部分撤权时会话级复核会放行，必须逐行判；
    - 无法核对（payload 形状不对 / 缺 SQL / 数据源缺失或已删除 / 引用无法解析）
      ⇒ **隐藏**（fail-closed）；
    - 非 SQL_QUERY（文档 / 指标等）与无身份的请求 ⇒ 保持原样（文档侧由引用
      可见性在消息层处理）。

    返回**新列表**，不修改入参。
    """
    if user.dbUserId is None or "admin" in (user.roles or []):
        return list(rows)

    from app.domain.wiki_models import Evidence  # 局部导入：避免无关依赖进入导入期

    catalogCache: dict[int, AssetCatalog] = {}
    assetAccessCache: dict[int, EffectiveAssetAccess] = {}
    legacyAccessCache: dict[int, EffectiveTableAccess] = {}
    datasourceCache: dict[int, DataSource | None] = {}
    visible: list = []
    for row in rows:
        if not isinstance(row, Evidence) or row.source_type != "SQL_QUERY":
            visible.append(row)
            continue
        payload = row.payload if isinstance(row.payload, dict) else None
        if payload is None:
            continue  # 形状不对 ⇒ 无法核对 ⇒ 隐藏
        sql = payload.get("sql")
        datasourceId = payload.get("datasource_id")
        if not isinstance(sql, str) or not sql.strip() or datasourceId is None:
            continue  # 缺 SQL / 缺数据源 ⇒ 无法核对 ⇒ 隐藏
        try:
            datasourceIdInt = int(datasourceId)
        except (TypeError, ValueError):
            continue

        if datasourceIdInt not in datasourceCache:
            datasourceCache[datasourceIdInt] = await session.get(
                DataSource, datasourceIdInt
            )
        datasource = datasourceCache[datasourceIdInt]
        if datasource is None:
            continue  # 源已删除 ⇒ 无法复核 ⇒ 隐藏
        if await sqlStillAllowed(
            session=session,
            datasource=datasource,
            userId=user.dbUserId,
            username=user.userId,
            sql=sql,
            catalogCache=catalogCache,
            assetAccessCache=assetAccessCache,
            legacyAccessCache=legacyAccessCache,
        ):
            visible.append(row)
    return visible

def _statusOf(value: object) -> str:
    return str(getattr(value, "value", value)).upper()


def _levelOf(value: object) -> str:
    return str(getattr(value, "value", value))
