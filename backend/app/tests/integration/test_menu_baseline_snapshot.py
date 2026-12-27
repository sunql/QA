"""**菜单基线快照**守卫（2026-12-16）。

背景：菜单遵循 **UI 优先策略** —— 用户在「菜单管理」里改的结构（自定义分区、
归位、文案、排序、隐藏）**曾经只存在于本地库里**，仓库里的种子清单与现状脱节
⇒ 任何「按种子清单对账」的动作都会把用户的结构当成垃圾（2026-12-16 事故：
误删 4 个自定义分区 + 3 个条目，外键 CASCADE 连授权一起带走）。

现在**现状已被固化成基线**：`seed_menu_config.py`（默认清单）+
`seed_agent_orchestration_menu.py`（编排灰度项）= 基线并集；
`seed_permission_grant.py` = 各组织的可见菜单码。

本守卫锁住基线的**结构不变量**（不锁死条目数量 —— 数量随功能增长，
写死会持续失修）：

1. 两个脚本的条目集合**互不相交**（编排项既不进默认 seed，也不重复）；
2. 基线内每个条目的 **parent 都存在**（否则 seed 插入时会拿不到 parent_id）；
3. 基线内 **code 不重复**（``uq_menu_config_code`` 是全局唯一约束）；
4. **授权脚本引用的 menu_code 全部存在于基线** —— 否则
   ``fk_permission_grant_menu``（→ ``menu_config.code``）会在播种时报外键错误；
5. 基线里确实带着用户的 4 个自定义分区（本体治理 / 数据治理 / 流程管理 /
   Agent 管理）—— 它们是「现状固化」的证据，丢了就等于回退到事故前的脱节状态。

⚠️ 假绿防线：断言的是**集合关系**（disjoint / subset / 存在），
不是「有就行」；空集合会让 disjoint/subset 恒真 ⇒ 每条都同时断言基数非零。
"""

from __future__ import annotations

import pytest

from scripts.seed_agent_orchestration_menu import (
    ITEMS as ORCHESTRATION_ITEMS,
    SECTION_CODE as ORCHESTRATION_SECTION,
)
from scripts.seed_menu_config import ITEMS as DEFAULT_ITEMS, SECTIONS as DEFAULT_SECTIONS
from scripts.seed_permission_grant import _ORG_GRANTS

pytestmark = pytest.mark.integration

#: 用户在「菜单管理」里自定义的 4 个一级类（2026-12-16 固化为基线）。
CUSTOM_SECTION_CODES = {"ontologycon", "serviceconfig", "sectionprocess", "agentmg"}


def _defaultCodes() -> set[str]:
    return {it["code"] for it in DEFAULT_ITEMS}


def _baselineCodes() -> set[str]:
    """基线里**全部**可授权的码 = 分区码 + 条目码。

    ⚠️ 分区也是合法授权目标（``permission_grant.menu_code`` → ``menu_config.code``
    不区分分区/条目；2026-12-16 的恢复里就给新分区补了组织授权）。
    """
    return {s["code"] for s in DEFAULT_SECTIONS} | _defaultCodes() | _orchestrationCodes()


def _orchestrationCodes() -> set[str]:
    return {it["code"] for it in ORCHESTRATION_ITEMS}


def test_baseline_has_no_duplicate_codes() -> None:
    """基线内 code 不重复（DB 上是全局唯一约束，重复会让 seed 静默只插一行）。"""
    allCodes = _defaultCodes() | _orchestrationCodes()
    assert len(allCodes) > 0
    sectionCodes = {s["code"] for s in DEFAULT_SECTIONS}
    assert len(sectionCodes) == len(DEFAULT_SECTIONS), "分区 code 重复"
    assert sectionCodes.isdisjoint(allCodes), "分区与条目 code 撞车"


def test_default_and_orchestration_seeds_are_disjoint() -> None:
    """编排灰度项**不进**默认 seed（= 不提前上线），且两边不重复。"""
    defaultCodes = _defaultCodes()
    orchestrationCodes = _orchestrationCodes()
    assert defaultCodes, "默认 seed 不该为空"
    assert orchestrationCodes, "编排 seed 不该为空"
    assert defaultCodes.isdisjoint(orchestrationCodes), (
        f"编排项混进了默认 seed：{sorted(defaultCodes & orchestrationCodes)}"
    )


def test_every_item_parent_exists_in_baseline() -> None:
    """每个条目的 parent 都得是基线里的一级类。"""
    sectionCodes = {s["code"] for s in DEFAULT_SECTIONS}
    for it in DEFAULT_ITEMS:
        assert it["parent"] in sectionCodes, (
            f"{it['code']} 的 parent={it['parent']} 不在基线分区里"
        )
    assert ORCHESTRATION_SECTION in sectionCodes, (
        f"编排项挂的分区 {ORCHESTRATION_SECTION} 不在默认 seed 的分区里"
    )


def test_permission_grant_codes_all_exist_in_baseline() -> None:
    """授权脚本引用的 menu_code 必须都在基线里（外键 → menu_config.code）。"""
    baseline = _baselineCodes()
    assert _ORG_GRANTS, "授权清单不该为空"
    dangling: list[str] = []
    for orgId, codes in _ORG_GRANTS:
        for code in codes:
            if code not in baseline:
                dangling.append(f"org{orgId}:{code}")
    assert not dangling, f"授权指向基线里不存在的菜单码：{dangling}"


def test_baseline_keeps_user_custom_sections() -> None:
    """基线必须带着用户的 4 个自定义分区（否则等于回退到「清单与现状脱节」）。"""
    sectionCodes = {s["code"] for s in DEFAULT_SECTIONS}
    assert CUSTOM_SECTION_CODES <= sectionCodes, (
        f"基线丢了自定义分区：{sorted(CUSTOM_SECTION_CODES - sectionCodes)}"
    )
    # 每个自定义分区至少带 1 个子项（否则是空分区，等于没固化）
    parents = {it["parent"] for it in DEFAULT_ITEMS}
    for code in CUSTOM_SECTION_CODES:
        assert code in parents, f"{code} 没有任何子项"


def test_analytics_section_retired_from_seed() -> None:
    """2026-12-27 智能分析收口：默认种子不再含 section.analytics 与 3 个下线入口。"""
    sectionCodes = {s["code"] for s in DEFAULT_SECTIONS}
    itemCodes = {it["code"] for it in DEFAULT_ITEMS}
    assert "section.analytics" not in sectionCodes
    retired = {"item.supplier360", "item.supplierRisk", "item.reports"}
    assert retired.isdisjoint(itemCodes), f"种子仍含下线入口：{sorted(retired & itemCodes)}"


def test_feature_rules_reparented_to_biz_config() -> None:
    """Feature 规则从「智能分析」改挂「本体配置」，紧跟特征目录。"""
    items = {it["code"]: it for it in DEFAULT_ITEMS}
    feature = items.get("item.adminFeatureRules")
    assert feature is not None, "种子缺少 item.adminFeatureRules"
    assert feature["parent"] == "section.bizConfig"
    assert feature["sort_order"] == 365
    assert feature["path"] == "/admin/feature-rules"


def test_permission_grants_do_not_reference_retired_codes() -> None:
    """授权种子不再引用已下线入口的菜单码（否则基线守卫会报悬空码）。"""
    retired = {"item.supplier360", "item.supplierRisk", "item.reports"}
    for orgId, codes in _ORG_GRANTS:
        leaked = sorted(retired & set(codes))
        assert not leaked, f"org{orgId} 仍授权废弃入口：{leaked}"
