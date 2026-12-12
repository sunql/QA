"""**统一数据权限契约**（P0-01 · T03 冻结契约）。

本模块是 P0-01 交给后续批次（含 P0-07）的**唯一接口面**：定义「一次数据访问
请求的上下文」与「一次权限判定的结果」的**形状**，并给出判定入口所需的
纯函数。

## 为什么要有契约

改造前，表级权限散落在多处、各自判定（执行层守卫判表名、召回层判裸名、
Agent 工具层判裸名、确定性功能判裸名）⇒ 口径漂移是常态（见
``Harness/changes/2026-12-09-data-table-permission/summary.md`` §七挂账 3：
「表名归一抹掉 schema/owner ⇒ 多 schema 同名表无法区分」。

本包把它收敛成**一次判定 ⇒ 一份结果**：

- 输入：``AccessRequest``（服务端填充的上下文 + 目标资产）；
- 输出：``PermissionDecision``（允许与否 + 行谓词 + 允许列 + 脱敏 + 原因 + 版本）。

## 三条硬约束（契约的语义边界）

1. **fail-closed**：判定所需的权威元数据不可用 ⇒ 受控错误（503），**不是**放行，
   也**不是**静默拒绝（静默拒绝会被当成「没权限」而不是「系统故障」）。
2. **不回落管理员主体**：普通请求的身份解析不出主体 ⇒ 按「无授权」处理；
   admin 旁路只在**身份确实是 admin** 时生效（与菜单权限同口径）。
3. **计划源 = 执行源**：请求计划的数据源与实际执行的数据源必须一致；缺失或
   不同 ⇒ 受控拒绝（见 ``AccessRequest.plannedDatasourceId``）。

## 与 P0-07 的交接（版本传播）

``PermissionDecision.policyVersion`` 是**判定输入的指纹**。P0-07 负责把它
跨进程传播（缓存失效 / PG 通知），本包只负责**算出来**并在契约里留位置：

- 本包当前只保证「同一进程内、同一批数据 ⇒ 同一版本」；
- 跨进程传播、撤销广播、版本比对 ⇒ **P0-07**（见归档 ``design.md`` 交接节）。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

from app.domain.enums import GrantSubjectType
from app.models.rbac import ADMIN_ROLE_CODE

#: 契约版本号。**形状**变更时升版（P0-07 的缓存键须含此值）。
CONTRACT_VERSION: str = "p0-01/v1"

#: 判定结果的原因码（机器可读；UI 依此分流）。
ReasonCode = Literal[
    "ALLOWED",
    "DENIED_TABLE",
    "DENIED_COLUMN",
    "DENIED_ROW_POLICY",
    "DENIED_DATASOURCE",
    "DENIED_SUBJECT",
    "DENIED_PLAN_SOURCE_MISMATCH",
    "ERROR_METADATA_UNAVAILABLE",
    "ERROR_INVALID_REQUEST",
]


@dataclass(frozen=True)
class SubjectRef:
    """判定主体（服务端从 DB 解析，**不**信任客户端头）。

    Attributes:
        userId: ``users.id``（元数据库 PK）。None ⇒ 身份不可解析 ⇒ 无授权。
        roleCodes: 角色 code 集合（admin 旁路判定用）。
        roleIds: 角色 **主键** 集合（``roles.id``）—— 授权行的 ``subject_id``
            是主体表 PK，用 code 会命中别人的授权（越权）。
        organizationIds: 组织 **主键** 集合（``organizations.id``）。
        isAdmin: 是否 admin（由服务端按角色 code 判定）。
    """

    userId: int | None = None
    roleCodes: frozenset[str] = frozenset()
    roleIds: frozenset[int] = frozenset()
    organizationIds: frozenset[int] = frozenset()
    isAdmin: bool = False

    @property
    def isResolvable(self) -> bool:
        """主体是否可解析（userId 存在）。不可解析 ⇒ 按「无授权」处理。"""
        return self.userId is not None

    def subjectIdsByType(self) -> dict[str, tuple[int, ...]]:
        """三主体并集所需的 ``subject_type → subject_id 列表``。

        与 ``data_permission_service`` 的解析口径**逐字一致**（用户直授 ∪ 角色
        授权 ∪ 组织授权）—— 契约不重新发明主体合并规则，只声明它需要什么。
        """
        return {
            GrantSubjectType.USER.value: (
                (self.userId,) if self.userId is not None else ()
            ),
            GrantSubjectType.ROLE.value: tuple(sorted(self.roleIds)),
            GrantSubjectType.ORGANIZATION.value: tuple(sorted(self.organizationIds)),
        }


@dataclass(frozen=True)
class AccessRequest:
    """一次数据访问请求的**服务端填充**上下文（T03 契约的输入面）。

    Attributes:
        subject: 判定主体。
        application: 入口面标识（``chat`` / ``agent`` / ``export`` / ``mcp`` /
            ``scheduler`` / ``research`` / …）。用于审计与「应用范围」交集判定。
        plannedDatasourceId: **计划源**（请求/会话/编排选定的数据源）。
            None ⇒ 计划源缺失（受控请求 ⇒ 拒绝，见契约约束 3）。
        executionDatasourceId: **执行源**（实际发起查询的数据源）。
        traceId: 链路追踪 id（审计用；不含业务数据）。
        expectedPolicyVersion: 调用方**认为**当前的策略版本（跨进程传播由
            P0-07 负责）。None ⇒ 不做版本比对。
    """

    subject: SubjectRef
    application: str
    plannedDatasourceId: int | None = None
    executionDatasourceId: int | None = None
    traceId: str = ""
    expectedPolicyVersion: str | None = None

    def __post_init__(self) -> None:
        if not self.application.strip():
            raise ValueError("application 不得为空（入口面标识是契约的一部分）")


@dataclass(frozen=True)
class RowPredicate:
    """行级限制（对某资产生效的 WHERE 片段）。

    ⚠️ **只允许列名 + 绑定值**，不允许自由 SQL 片段 —— 自由片段会被拼进
    用户可控的查询里，等于开一个 SQL 注入面。列名走标识符白名单校验，
    值一律绑定/字面量转义。

    Attributes:
        column: 受限列名（物理列）。
        operator: ``EQ`` / ``IN`` / ``NE``。
        values: 绑定值元组。
    """

    column: str
    operator: Literal["EQ", "IN", "NE"]
    values: tuple[str, ...]


@dataclass(frozen=True)
class ColumnMask:
    """列级脱敏规则。

    Attributes:
        column: 被脱敏的物理列。
        kind: ``FULL``（整值替换）/ ``PARTIAL``（保留尾部若干位）/ ``HASH``。
        keepTail: ``PARTIAL`` 时保留的尾部位数。
    """

    column: str
    kind: Literal["FULL", "PARTIAL", "HASH"] = "FULL"
    keepTail: int = 0


@dataclass(frozen=True)
class PermissionDecision:
    """一次权限判定的结果（T03 契约的输出面）。

    Attributes:
        allowed: 是否允许该次访问。
        reasonCode: 原因码（见 ``ReasonCode``）。
        reasonDetail: 人读细节（**不含**业务数据；表名/列名属结构信息，可出现）。
        policyVersion: 判定输入的指纹（见模块 docstring 的 P0-07 交接节）。
        allowedAssets: 允许访问的资产键集合（``data_asset_key.canonicalAssetKey``
            的形态）。
        allowedColumns: 资产 → 允许输出的列名集合。缺该资产 ⇒ 不限制。
        maskedColumns: 资产 → 脱敏规则。
        rowPredicates: 资产 → 行谓词列表。
        contractVersion: 契约版本。
    """

    allowed: bool
    reasonCode: ReasonCode
    reasonDetail: str = ""
    policyVersion: str = ""
    allowedAssets: frozenset[str] = frozenset()
    allowedColumns: Mapping[str, frozenset[str]] = field(default_factory=dict)
    maskedColumns: Mapping[str, frozenset[str]] = field(default_factory=dict)
    rowPredicates: Mapping[str, tuple[RowPredicate, ...]] = field(default_factory=dict)
    contractVersion: str = CONTRACT_VERSION


def computePolicyVersion(
    *,
    datasourceId: int | None,
    assets: frozenset[str],
    policies: frozenset[str],
) -> str:
    """判定输入的指纹（策略版本）。

    口径：``datasourceId`` + 授权资产集合 + 策略（行/列/脱敏）集合 ⇒ SHA-256
    前 16 hex。**只**覆盖「判定结果依赖什么」，不含时间戳 ⇒ 同一批数据在
    同一进程内算出同一个值。

    跨进程传播与失效广播 ⇒ **P0-07**（本包只算，不传）。
    """
    payload = json.dumps(
        {
            "contract": CONTRACT_VERSION,
            "datasourceId": datasourceId,
            "assets": sorted(assets),
            "policies": sorted(policies),
        },
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def isAdminSubject(subject: SubjectRef) -> bool:
    """admin 旁路判定（与菜单权限同口径：admin 角色 code ⇒ 全表）。

    ⚠️ **不回落**：主体身份不可解析（``userId is None``）时**不**按 admin 处理
    —— 那会把「身份解析失败」变成「全表放行」。
    """
    return subject.isResolvable and (
        subject.isAdmin or ADMIN_ROLE_CODE in subject.roleCodes
    )


def deny(
    reasonCode: ReasonCode,
    reasonDetail: str = "",
    *,
    policyVersion: str = "",
) -> PermissionDecision:
    """构造一个拒绝结果（deny 的**唯一**入口，保证口径一致）。"""
    return PermissionDecision(
        allowed=False,
        reasonCode=reasonCode,
        reasonDetail=reasonDetail,
        policyVersion=policyVersion,
    )
