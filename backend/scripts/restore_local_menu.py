"""恢复**本地开发库**被误删的自定义菜单行（2026-12-16）。

背景：排查菜单守卫红时误跑了一个「按当前种子清单清理不在清单里的行」的脚本 ——
而菜单遵循 **UI 优先策略**（用户在「菜单管理」里自定义的分区本就不在种子清单里），
且 ``menu_config.parent_id`` / ``permission_grant.menu_code`` 的外键都是
**ON DELETE CASCADE** ⇒ 删分区连同子项与授权一起消失。

本脚本按**已知信息**重建：
- 4 个自定义分区：本体治理 / 数据治理 / 流程管理 / Agent 管理（code 用被删时的 code）；
- 3 条前端有路由但菜单缺失的条目：/agent-orchestrations、/agent-tasks、/data-quality/generate；
- 分区下的条目归位（parent_id），并给分区补上与子项相同的**组织**授权。

⚠️ **只重建能确定的部分**：被 CASCADE 连带删掉的**角色级授权**无法还原
（原 subject_type/subject_id 已无痕迹）⇒ 需在「角色授权」页重新勾选。
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select, text

from app.infrastructure.database import getSessionFactory
from app.models.menu_config import MenuConfig
from app.models.rbac import PermissionGrant


#: 自定义分区：code → (label, icon, sort_order)
RESTORED_SECTIONS: dict[str, tuple[str, str, int]] = {
    "ontologycon": ("本体治理", "cluster", 372),
    "serviceconfig": ("数据治理", "cluster", 374),
    "sectionprocess": ("流程管理", "workflow", 376),
    "agentmg": ("Agent 管理", "robot", 378),
}

#: 恢复的条目：code → (label, path, parent_code, icon, sort_order)
RESTORED_ITEMS: dict[str, tuple[str, str, str, str, int]] = {
    "item.agentOrchestration": ("通用 Agent 编排", "/agent-orchestrations", "agentmg", "cluster", 383),
    "item.agentTasks": ("Agent 任务", "/agent-tasks", "agentmg", "cluster", 384),
    "item.dataQualityGenerate": ("数据质量生成", "/data-quality/generate", "serviceconfig", "audit", 373),
}

#: 分区 → 归入该分区的既有条目（按语义）
SECTION_CHILDREN: dict[str, list[str]] = {
    "ontologycon": [
        "item.ontology",
        "item.ontologyProperties",
        "item.discoveryReview",
        "item.semanticRelease",
    ],
    "serviceconfig": [
        "item.dataQuality",
        "item.dataQualityRuleParams",
        "item.dataQualityReport",
        "item.lineage",
        "item.entityMapping",
        "item.dataDomains",
    ],
    "sectionprocess": [
        "item.workflowInstances",
        "item.workflowApprovals",
        "item.workflowDefinitions",
    ],
    "agentmg": [
        "item.agentRuntime",
        "item.agents",
    ],
}


async def restore() -> None:
    factory = getSessionFactory()
    async with factory() as session:
        existing = {
            row.code: row
            for row in (await session.execute(select(MenuConfig))).scalars().all()
        }
        for code, (label, icon, sortOrder) in RESTORED_SECTIONS.items():
            if code in existing:
                continue
            session.add(
                MenuConfig(
                    code=code,
                    parent_id=None,
                    label_key=label,
                    icon_code=icon,
                    sort_order=sortOrder,
                    path=None,
                    visible=True,
                )
            )
        await session.flush()
        existing = {
            row.code: row
            for row in (await session.execute(select(MenuConfig))).scalars().all()
        }
        for code, (label, path, parent, icon, sortOrder) in RESTORED_ITEMS.items():
            if code in existing:
                continue
            session.add(
                MenuConfig(
                    code=code,
                    parent_id=existing[parent].id,
                    label_key=label,
                    icon_code=icon,
                    sort_order=sortOrder,
                    path=path,
                    visible=True,
                )
            )
        await session.flush()
        # ⚠️ 必须**重新读**：上一轮 `existing` 是插入条目**之前**的快照，
        # 直接用它判存在 ⇒ 新建的条目被当成「不存在」而跳过补授权
        # （2026-12-16 实测：三个恢复条目因此一条授权都没拿到）。
        existing = {
            row.code: row
            for row in (await session.execute(select(MenuConfig))).scalars().all()
        }
        # 子项归位
        for sectionCode, children in SECTION_CHILDREN.items():
            section = existing.get(sectionCode)
            if section is None:
                continue
            for childCode in children:
                child = existing.get(childCode)
                if child is None or child.parent_id == section.id:
                    continue
                child.parent_id = section.id
        await session.flush()
        # 恢复的**条目**补授权：与同类兄弟条目相同的 subject（组织 + 用户）
        item_siblings = {
            "item.agentOrchestration": ["item.agentRuntime", "item.agents"],
            "item.agentTasks": ["item.agentRuntime", "item.agents"],
            "item.dataQualityGenerate": ["item.dataQuality", "item.dataQualityReport"],
        }
        for itemCode, siblings in item_siblings.items():
            if itemCode not in existing:
                continue
            # 先在内存里去重（同一 (subject_type, subject_id) 可能来自多个兄弟项）
            subjects: set[tuple[str, int]] = set()
            for sibling in siblings:
                rows = (
                    await session.execute(
                        select(PermissionGrant).where(
                            PermissionGrant.menu_code == sibling
                        )
                    )
                ).scalars().all()
                for row in rows:
                    subjects.add((row.subject_type, row.subject_id))
            for subjectType, subjectId in sorted(subjects):
                dup = (
                    await session.execute(
                        select(PermissionGrant).where(
                            PermissionGrant.menu_code == itemCode,
                            PermissionGrant.subject_type == subjectType,
                            PermissionGrant.subject_id == subjectId,
                        )
                    )
                ).scalar_one_or_none()
                if dup is None:
                    session.add(
                        PermissionGrant(
                            menu_code=itemCode,
                            subject_type=subjectType,
                            subject_id=subjectId,
                        )
                    )
        await session.flush()

        # 分区补授权（与子项相同的 subject：组织 + 用户）
        for sectionCode, children in SECTION_CHILDREN.items():
            section = existing.get(sectionCode)
            if section is None:
                continue
            subjects: set[tuple[str, int]] = set()
            for childCode in children:
                rows = (
                    await session.execute(
                        select(PermissionGrant).where(
                            PermissionGrant.menu_code == childCode
                        )
                    )
                ).scalars().all()
                for row in rows:
                    subjects.add((row.subject_type, row.subject_id))
            for subjectType, subjectId in sorted(subjects):
                exists = (
                    await session.execute(
                        select(PermissionGrant).where(
                            PermissionGrant.menu_code == sectionCode,
                            PermissionGrant.subject_type == subjectType,
                            PermissionGrant.subject_id == subjectId,
                        )
                    )
                ).scalar_one_or_none()
                if exists is None:
                    session.add(
                        PermissionGrant(
                            menu_code=sectionCode,
                            subject_type=subjectType,
                            subject_id=subjectId,
                        )
                    )
        await session.commit()
        print("恢复完成")


if __name__ == "__main__":
    asyncio.run(restore())
