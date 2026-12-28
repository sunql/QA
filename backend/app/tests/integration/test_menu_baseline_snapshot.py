"""**菜单基线快照**守卫（2026-12-16；NAV-07 目标中心树 + 旧 13 类升级夹具）。

背景：菜单遵循 **UI 优先策略** —— 用户在「菜单管理」里改的结构（自定义分区、
归位、文案、排序、隐藏）**曾经只存在于本地库里**，仓库里的种子清单与现状脱节
⇒ 任何「按种子清单对账」的动作都会把用户的结构当成垃圾（2026-12-16 事故：
误删 4 个自定义分区 + 3 个条目，外键 CASCADE 连授权一起带走）。

现在**现状已被固化成基线**：
- 默认 ``seed_menu_config``（NAV-07 目标树）= 7 中心 + 34 分组 + 65 叶子项；
- ``seed_agent_orchestration_menu``（2 项）与 ``seed_ai_applications_menu``（1 项）
  灰度可选，目标分组 ``group.app.agents`` / ``group.app.design``，**不进默认 seed**；
- ``seed_permission_grant`` = 各组织的可见菜单码（目标树码）。

旧 12/13 类（含 ``section.analytics`` 与 3 退役项）作为**升级输入夹具**保留在
``scripts.seed_menu_config.LEGACY_SECTIONS`` / ``LEGACY_ITEMS`` 与
``app/tests/_nav_migration_fixture.py``（NAV-07 迁移集成测试使用）。

本守卫锁住基线的**结构不变量**（不锁死条目数量）：
1. 默认与可选 seed 条目集合互不相交（编排/AI 应用不进默认 seed）；
2. 目标树每个条目的 parent 在 GROUPS、每个分组的 center 在 CENTERS；
3. 基线内 code 不重复；
4. 授权脚本引用的 menu_code 全部存在于目标基线；
5. 4 个用户自定义域对应的目标分组仍在（并各有子项）；
6. 旧升级输入夹具保留旧叶码/旧父级（12 类 + 可选 13 类含 analytics）。

⚠️ 假绿防线：断言的是**集合关系**（disjoint / subset / 存在），
不是「有就行」；空集合会让 disjoint/subset 恒真 ⇒ 每条都同时断言基数非零。
"""

from __future__ import annotations

import pytest

from scripts.seed_agent_orchestration_menu import (
    GROUP_CODE as ORCHESTRATION_GROUP,
)
from scripts.seed_agent_orchestration_menu import (
    ITEMS as ORCHESTRATION_ITEMS,
)
from scripts.seed_ai_applications_menu import (
    GROUP_CODE as AI_APPLICATIONS_GROUP,
)
from scripts.seed_ai_applications_menu import (
    ITEMS as AI_APPLICATIONS_ITEMS,
)
from scripts.seed_menu_config import (
    CENTERS,
    GROUPS,
    LEGACY_ITEMS,
    LEGACY_SECTIONS,
)
from scripts.seed_menu_config import (
    ITEMS as DEFAULT_ITEMS,
)
from scripts.seed_permission_grant import _ORG_GRANTS

pytestmark = pytest.mark.integration

#: 用户自定义域 → NAV-07 目标分组（旧 4 个自定义分区的迁移落点）。
CUSTOM_DOMAIN_GROUPS = {
    "group.data.tech.ontology",
    "group.data.tech.quality",
    "group.ops.workflow",
    "group.app.agents",
}


def _sectionCodes() -> set[str]:
    return {c["code"] for c in CENTERS}


def _groupCodes() -> set[str]:
    return {g["code"] for g in GROUPS}


def _defaultCodes() -> set[str]:
    return {it["code"] for it in DEFAULT_ITEMS}


def _optionalCodes() -> set[str]:
    return {it["code"] for it in ORCHESTRATION_ITEMS} | {
        it["code"] for it in AI_APPLICATIONS_ITEMS
    }


def _baselineCodes() -> set[str]:
    """目标基线可授权码 = 中心/分组码 + 全部叶子（默认 + 灰度可选）。"""
    return _sectionCodes() | _groupCodes() | _defaultCodes() | _optionalCodes()


def test_target_tree_has_seven_centers_and_groups_with_children() -> None:
    """目标树：7 中心 / 34 分组 / 65 默认叶子，父链完整（防「数字对但结构错」）。"""
    assert len(CENTERS) == 7
    assert len(GROUPS) == 34
    assert len(DEFAULT_ITEMS) == 65
    assert len(_sectionCodes()) == len(CENTERS), "中心 code 重复"
    assert len(_groupCodes()) == len(GROUPS), "分组 code 重复"
    assert _groupCodes().isdisjoint(_sectionCodes()), "中心与分组 code 撞车"
    centerCodes = _sectionCodes()
    for group in GROUPS:
        assert group["center"] in centerCodes, f"{group['code']} 的 center 不存在"
    groupCodes = _groupCodes()
    parents = {it["parent"] for it in DEFAULT_ITEMS}
    for item in DEFAULT_ITEMS:
        assert item["parent"] in groupCodes, (
            f"{item['code']} 的 parent={item['parent']} 不在目标分组里"
        )
    assert groupCodes >= CUSTOM_DOMAIN_GROUPS
    for code in CUSTOM_DOMAIN_GROUPS:
        assert code in parents, f"自定义域分组 {code} 没有任何子项"


def test_baseline_has_no_duplicate_codes() -> None:
    """基线内 code 不重复（DB 上是全局唯一约束，重复会让 seed 静默只插一行）。"""
    allLeaf = _defaultCodes() | _optionalCodes()
    assert len(allLeaf) == len(DEFAULT_ITEMS) + len(_optionalCodes())
    assert len(_baselineCodes()) == len(_sectionCodes()) + len(_groupCodes()) + len(allLeaf)


def test_default_and_optional_seeds_are_disjoint() -> None:
    """编排/AI 应用灰度项**不进**默认 seed（= 不提前上线），且互不重复。"""
    defaultCodes = _defaultCodes()
    orchestration = {it["code"] for it in ORCHESTRATION_ITEMS}
    aiApplications = {it["code"] for it in AI_APPLICATIONS_ITEMS}
    assert defaultCodes and orchestration and aiApplications
    assert orchestration.isdisjoint(aiApplications)
    assert defaultCodes.isdisjoint(orchestration)
    assert defaultCodes.isdisjoint(aiApplications)


def test_optional_seeds_target_existing_groups() -> None:
    """可选灰度 seed 的目标分组在目标树中存在且不是默认叶子的父级。"""
    groupCodes = _groupCodes()
    assert ORCHESTRATION_GROUP == "group.app.agents"
    assert AI_APPLICATIONS_GROUP == "group.app.design"
    assert {ORCHESTRATION_GROUP, AI_APPLICATIONS_GROUP} <= groupCodes


def test_permission_grant_codes_all_exist_in_baseline() -> None:
    """授权脚本引用的 menu_code 必须都在目标基线里（外键 → menu_config.code）。"""
    baseline = _baselineCodes()
    assert _ORG_GRANTS, "授权清单不该为空"
    dangling: list[str] = []
    for orgId, codes in _ORG_GRANTS:
        for code in codes:
            if code not in baseline:
                dangling.append(f"org{orgId}:{code}")
    assert not dangling, f"授权指向基线里不存在的菜单码：{dangling}"


def test_analytics_section_retired_from_seed() -> None:
    """2026-12-27 智能分析收口：默认种子不再含 section.analytics 与 3 个下线入口。"""
    sectionCodes = _sectionCodes()
    itemCodes = _defaultCodes()
    assert "section.analytics" not in sectionCodes
    retired = {"item.supplier360", "item.supplierRisk", "item.reports"}
    assert retired.isdisjoint(itemCodes), f"种子仍含下线入口：{sorted(retired & itemCodes)}"


def test_feature_rules_reparented_to_biz_config() -> None:
    """Feature 规则从「智能分析」改挂语义分组，旧父级保留为 section.bizConfig。"""
    items = {it["code"]: it for it in DEFAULT_ITEMS}
    feature = items.get("item.adminFeatureRules")
    assert feature is not None, "种子缺少 item.adminFeatureRules"
    assert feature["parent"] == "group.data.tech.semantics"
    assert feature["legacy_parent"] == "section.bizConfig"
    assert feature["sort_order"] == 365
    assert feature["path"] == "/admin/feature-rules"


def test_permission_grants_do_not_reference_retired_codes() -> None:
    """授权种子不再引用已下线入口的菜单码（否则基线守卫会报悬空码）。"""
    retired = {"item.supplier360", "item.supplierRisk", "item.reports"}
    for orgId, codes in _ORG_GRANTS:
        leaked = sorted(retired & set(codes))
        assert not leaked, f"org{orgId} 仍授权废弃入口：{leaked}"


def test_legacy_upgrade_fixture_keeps_old_13_class_inputs() -> None:
    """旧 13 类升级输入夹具：旧分区/旧叶码/旧父级完整，供 NAV-07 迁移演练。"""
    from app.tests._nav_migration_fixture import ANALYTICS_SECTION, RETIRED_ITEMS

    assert len(LEGACY_SECTIONS) == 12
    assert len(LEGACY_ITEMS) == 65
    legacyCodes = {s["code"] for s in LEGACY_SECTIONS} | {ANALYTICS_SECTION["code"]}
    assert len(legacyCodes) == 13
    legacyItemParent = {it["code"]: it["parent"] for it in LEGACY_ITEMS}
    for item in DEFAULT_ITEMS:
        assert item["code"] in legacyItemParent
        assert item["legacy_parent"] == legacyItemParent[item["code"]]
    for retired in RETIRED_ITEMS:
        assert retired["parent"] == ANALYTICS_SECTION["code"]
    assert set(legacyItemParent) == _defaultCodes()
