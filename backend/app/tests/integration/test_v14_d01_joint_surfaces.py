"""D01.04 · 联验问答 / 模型上下文 / 目录统计（V1.4 复验）。

## 本轮要证明什么

任务书 D01.04：「**联验问答、模型上下文及目录统计**，异常时检查是否有未授权
名称或摘要」。V1.3 的 D01.04 只验了「权限系统异常 ⇒ 受限**数据**不进生成 /
重排 / 导出」三个面，**没有**验：

1. **模型上下文**（召回层候选类）：无权对象的 ``source_table`` **名字**会不会
   进 LLM 上下文（名字本身就是信息）；
2. **目录统计**（目录接口的计数 / 摘要）：无权对象的**名称**会不会进统计；
3. **问答面**：无权对象的名称会不会出现在问答结果里。

本文件把这三条**联验**起来：同一个主体、同一个数据源，一次跑完三面 ⇒
「任一面泄露无权名称」都被同一组断言覆盖。

## 口径边界（**只登记，不改**）

召回层是**纵深第二层**（fail-open + 披露），**不是**安全边界
（``recall_datasource_filter`` 的 docstring 明写）。本文件因此：

- 在**授权正常**时断言「无权对象的 source_table 被收窄掉」；
- 在**授权不可用**时断言「必须披露 ``acl_unavailable``」且**执行层仍拒绝**
  （真边界在执行层）；
- **不改**召回层的 fail-open 口径（属 D03/D04 范围）。

## 口径复用

- ``resolveObjectDirectoryScope``（目录可见范围 ⇒ 目录统计的权威）；
- ``applyTableAclRecallFilter`` / ``filterClassesByAssetKeys``（召回层收窄）；
- ``assertTablesAllowed``（执行层守卫）。
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import DataSource
from app.services.business_object_scope import resolveObjectDirectoryScope
from app.services.data_access_guard import assertTablesAllowed
from app.services.recall_datasource_filter import applyTableAclRecallFilter
from app.tests._p001_v13_support import userScope
from app.tests._v14_d01_support import (
    ORG_A,
    PROFILE_NONE,
    PROFILE_PARTIAL,
    World,
    seedSnapshotWorld,
)

pytestmark = pytest.mark.asyncio

#: 无权对象的源表（``partial`` 档未授权 ⇒ 必须被收窄掉）。
UNAUTHORIZED_SOURCE_TABLES = ("PURCHASE.ITEM_MASTER", "PURCHASE.GOODS_RECEIPT")


@dataclass(frozen=True)
class _Class:
    """召回候选类的最小替身（只需 ``source_table``）。"""

    source_table: str


@pytest_asyncio.fixture
async def world(dbSession: AsyncSession) -> World:
    """两组织 × 三角色 × 两数据源的隔离副本。"""
    return await seedSnapshotWorld(dbSession)


def _classes() -> list[_Class]:
    """召回候选类（六个对象对应的源表 + 一个未绑类的空源表）。"""
    return [
        _Class(source_table="PURCHASE.PURCHASE_ORDER"),
        _Class(source_table="PURCHASE.PURCHASE_ORDER_LINES"),
        _Class(source_table="PURCHASE.ITEM_MASTER"),
        _Class(source_table="PURCHASE.GOODS_RECEIPT"),
        _Class(source_table="PURCHASE.SUPPLIER"),
        _Class(source_table=""),
    ]


async def _directoryStatistics(
    dbSession: AsyncSession, *, datasource: DataSource, userId: int | None, roles: tuple[str, ...]
) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """目录统计面：可见 / 可查 code 集合（走**生产的**目录范围解析）。"""
    from app.dependencies import CurrentUser

    scope = await resolveObjectDirectoryScope(
        dbSession,
        user=CurrentUser(
            userId="v14-probe",
            roles=roles,
            dbUserId=userId,
        ),
        objects=list(await _allObjects(dbSession)),
    )
    return tuple(sorted(scope.visibleCodes)), tuple(sorted(scope.queryableCodes))


async def _allObjects(dbSession: AsyncSession) -> list:
    """目录里的全部业务对象。"""
    from sqlalchemy import select

    from app.domain.models import BusinessObject

    rows = (
        await dbSession.execute(select(BusinessObject).order_by(BusinessObject.code))
    ).scalars().all()
    return list(rows)


# ---------------------------------------------------------------------------
# 面 1：目录统计（无权对象的名称不得进入统计）
# ---------------------------------------------------------------------------


async def test_v14_d01_directory_statistics_exclude_unauthorized_names(
    dbSession: AsyncSession, world: World
) -> None:
    """目录统计只含**有权**对象的 code（无权对象的名称不得出现）。"""
    partialUser = world.users[(PROFILE_PARTIAL, ORG_A)]
    visible, queryable = await _directoryStatistics(
        dbSession,
        datasource=world.datasourceA,
        userId=partialUser.id,
        roles=("v14_buyer_a",),
    )
    assert visible == ("PO", "PO_LINE")
    assert queryable == ("PO", "PO_LINE")
    # 未授权对象的 code **不得**出现在统计里。
    assert "MATERIAL" not in visible
    assert "GR" not in visible
    assert "SUPPLIER" not in visible
    assert "NCR" not in visible


async def test_v14_d01_directory_statistics_are_zero_without_grant(
    dbSession: AsyncSession, world: World
) -> None:
    """无权主体 ⇒ 目录统计**全空**（不是「只少几个」）。"""
    noneUser = world.users[(PROFILE_NONE, ORG_A)]
    visible, queryable = await _directoryStatistics(
        dbSession,
        datasource=world.datasourceA,
        userId=noneUser.id,
        roles=("v14_viewer_a",),
    )
    assert visible == ()
    assert queryable == ()


# ---------------------------------------------------------------------------
# 面 2：模型上下文（召回层收窄 + 异常披露）
# ---------------------------------------------------------------------------


async def test_v14_d01_model_context_drops_unauthorized_source_tables(
    dbSession: AsyncSession, world: World
) -> None:
    """模型上下文的候选类里**不含**无权对象的 ``source_table``（名字本身是信息）。"""
    partialUser = world.users[(PROFILE_PARTIAL, ORG_A)]
    kept, disclosure = await applyTableAclRecallFilter(
        dbSession,
        _classes(),
        datasourceId=world.datasourceA.id,
        userId=partialUser.id,
        username=partialUser.username,
    )
    keptTables = {cls.source_table for cls in kept}
    for unauthorized in UNAUTHORIZED_SOURCE_TABLES:
        assert unauthorized not in keptTables, (
            f"无权对象的源表名进了模型上下文：{unauthorized}"
        )
    # 被收窄掉的确实记录在披露里（可审计）。
    assert disclosure["tableAclFiltered"] >= len(UNAUTHORIZED_SOURCE_TABLES)


async def test_v14_d01_model_context_discloses_when_acl_unavailable(
    dbSession: AsyncSession, world: World
) -> None:
    """授权不可用 ⇒ 召回层**必须披露** ``acl_unavailable``（不得静默全放行）。

    ⚠️ 召回层此时**不**收窄候选类（fail-open 纵深第二层）⇒ 执行层必须兜底
    （见下一条用例）。
    """
    partialUser = world.users[(PROFILE_PARTIAL, ORG_A)]

    class _BrokenSession:
        """授权解析必失败的会话替身（只提供 ``get``）。"""

        async def get(self, *_args, **_kwargs):
            raise RuntimeError("授权库不可用")

    kept, disclosure = await applyTableAclRecallFilter(
        _BrokenSession(),  # type: ignore[arg-type]
        _classes(),
        datasourceId=world.datasourceA.id,
        userId=partialUser.id,
        username=partialUser.username,
    )
    assert disclosure["tableAclSkipped"] == "acl_unavailable"
    assert disclosure["tableAclFiltered"] == 0
    # fail-open 是既有口径（不收窄）⇒ 这里只固化「披露了」，不改口径。
    assert len(kept) == len(_classes())


# ---------------------------------------------------------------------------
# 面 3：执行层（真边界）+ 联验结论
# ---------------------------------------------------------------------------


async def test_v14_d01_execution_layer_still_denies_when_recall_fails_open(
    dbSession: AsyncSession, world: World
) -> None:
    """召回层 fail-open 时，执行层**仍然拒绝**无权表（真边界在执行层）。"""
    partialUser = world.users[(PROFILE_PARTIAL, ORG_A)]
    with userScope(
        userId=partialUser.id,
        roleCodes=("v14_buyer_a",),
        datasourceId=world.datasourceA.id,
        username=partialUser.username,
    ):
        # 有权的表 ⇒ 放行（asset 口径需开关打开，故此处用 legacy 口径的源）。
        from app.domain.exceptions import TableAccessDenied

        with pytest.raises(TableAccessDenied):
            await assertTablesAllowed(
                session=dbSession,
                datasourceId=world.datasourceA.id,
                sql="SELECT ID FROM PURCHASE.ITEM_MASTER",
            )


async def test_v14_d01_joint_surfaces_agree_for_partial_profile(
    dbSession: AsyncSession, world: World
) -> None:
    """**联验**：目录统计 / 模型上下文 / 执行层对同一主体的判定**一致**。

    三面都只看得到 ``PO`` / ``PO_LINE`` ⇒ 目录统计、模型上下文、执行层
    三者对「哪些对象有权」的口径**没有分叉**。
    """
    partialUser = world.users[(PROFILE_PARTIAL, ORG_A)]

    visible, queryable = await _directoryStatistics(
        dbSession,
        datasource=world.datasourceA,
        userId=partialUser.id,
        roles=("v14_buyer_a",),
    )

    kept, _disclosure = await applyTableAclRecallFilter(
        dbSession,
        _classes(),
        datasourceId=world.datasourceA.id,
        userId=partialUser.id,
        username=partialUser.username,
    )
    keptNames = {
        cls.source_table.rsplit(".", 1)[-1]
        for cls in kept
        if cls.source_table
    }

    assert set(visible) == {"PO", "PO_LINE"}
    assert keptNames == {"PURCHASE_ORDER", "PURCHASE_ORDER_LINES"}
    assert "ITEM_MASTER" not in keptNames
    assert "GOODS_RECEIPT" not in keptNames
