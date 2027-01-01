#!/usr/bin/env python3
"""Q4-D04 · 回填 10_UI逐视口取证.csv（185 行：结果 / 图证 / 差异与复测 / 实际路由/角色）。

证据来源只有两类（不虚构）：
  1) 三轮已合入 main 的真实栈证据：docs/nav/ui/shots/q4-c04、q4-c05、q4-c06；
  2) 本包 D04 在隔离栈（8064/5214 → 5434 qa_metadata_test_q4d04，alembic 0235）
     补拍的真实截图：docs/nav/ui/shots/q4-d04 + evidence/q4d04-capture.json。

用法：
  python3 tools/q4d04_fill_csv.py --src <10_UI逐视口取证.csv> --out <filled.csv>
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

S4 = "docs/nav/ui/shots/q4-c04/"
S5 = "docs/nav/ui/shots/q4-c05/"
S6 = "docs/nav/ui/shots/q4-c06/"
SD = "docs/nav/ui/shots/q4-d04/"

F = ["1440x900", "1920x1080", "1280x800", "1024x768", "390x844"]
D = ["1440x900", "1920x1080"]

# 每个场景：viewports / 每视口证据 (图证 / 结果 / 实际路由/角色 / 差异与复测)
# 值写成 callable(vp) 或 dict vp -> tuple(path, result, actual, note)
ROWS: dict[str, dict] = {}


def add(scn: str, vps: list[str], fn) -> None:
    ROWS[scn] = {vp: fn(vp) for vp in vps}


def same(vps: list[str], fn):
    def f(vp):
        return fn(vp)
    return f


# ── 第一轮 C04（数据中心与应用中心） ─────────────────────────────────────
def c04_core(scn, slug, result_note, actual_route):
    def f(vp):
        return (
            f"{S4}{scn}_{slug}_{vp}.png",
            "通过",
            f"合成admin；{actual_route}",
            result_note,
        )
    add(scn, D, f)


D_CORE_C04 = "C04 改后实测（v34 批次，真实栈 8061/5211→5433 只读克隆）；h1 20px/600；无横滚"
c04_core("V03", "ai_applications", "C04 核心项；应用入口唯一 / 局部导航不重复 / 返回保留状态 PASS；403 设计面收口（另图 V03_run_designer_denied_1440x900.png）", "/admin/ai-applications")
c04_core("V04", "procurement_copilot", "C04 核心项；侧栏 wsSlot=0、页内局部导航唯一；场景视图返回「场景」回卡片墙（另图 V04_..._scenario_1440x900.png）", "/procurement/copilot")
c04_core("V05", "procurement_agents", "C04 核心项；去双留白 + CardSurface；局部导航唯一（wsSlot=0 / wsNav=1）", "/procurement/agents")
c04_core("V06", "procurement_pending_delivery", "C04 核心项；422 BINDING_MISSING_STATUS 为 fail-closed 正确拒绝（C07 既有结论，用户决定先不处理；未伪造成功）", "/procurement/pending-delivery")


def v07(vp):
    if vp == "1440x900":
        return (
            f"{S4}V70_procurement_chase_only_1440x900.png",
            "通过",
            "合成user q4c04_po_chase；/procurement/chase",
            "C04 V07 实测（仅催货权限身份）；补 PageHeader 后 h1「催货管理」；raw key common.action 已消除；列表接口 403 为 C07 既有身份闸门",
        )
    if vp == "390x844":
        return (
            f"{SD}V07_procurement_chase_390x844.png",
            "失败",
            "合成admin q4d04_admin；/procurement/chase",
            "失败：390×844 workspace scrollWidth 823 / clientWidth 390 横向溢出（表格未设局部 scroll.x，右侧列被裁切需横滚）；三轮未改该页表格，属既有页面布局；本轮只登记不改产品；责任：采购页/后续 UI 包；复验条件：390 无横滚（390 菜单展开另图 V07_procurement_chase_390x844_menu.png）",
        )
    return (
        f"{SD}V07_procurement_chase_{vp}.png",
        "通过",
        "合成admin q4d04_admin；/procurement/chase",
        "D04 补拍（8064/5214→5434 q4d04，0235）；h1「催货管理」；10 行；无横滚",
    )


add("V07", F, v07)


def v08(vp):
    if vp == "1440x900":
        return (
            f"{S4}V08_rfq_direct_1440x900.png",
            "通过",
            "合成admin；/procurement/rfq（隐藏，直达）",
            "隐藏项（visible=false）不在导航；直达 outOfScope 越范围提示；C04 实测",
        )
    return (
        f"{SD}V08_procurement_rfq_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/procurement/rfq（隐藏，直达）",
        "隐藏项 1920 直达补充（D04）；outOfScope 提示一致；导航不可见由 01-nav-snapshot 证明",
    )


add("V08", D, v08)


def v09(vp):
    return (
        f"{SD}V09_procurement_bindings_{vp}.png",
        "通过",
        "合成admin q4d04_admin；/procurement/bindings（存量可见）",
        "存量口径反向：item.procurementBindings 存量 visible=true ⇒ 导航/局部导航可见（C04 判 PASS 按存量口径）；D04 补两档图（10 行）；既有页面无 PageHeader（h1Count=0）",
    )


add("V09", D, v09)


def v10(vp):
    if vp == "1440x900":
        return (
            f"{S4}V10_knowledge_direct_1440x900.png",
            "通过",
            "合成admin；/procurement/knowledge（隐藏，直达）",
            "隐藏项（visible=false）不在导航；直达 outOfScope 越范围提示；C04 实测",
        )
    return (
        f"{SD}V10_procurement_knowledge_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/procurement/knowledge（隐藏，直达）",
        "隐藏项 1920 直达补充（D04）；outOfScope 提示一致；导航不可见由 01-nav-snapshot 证明",
    )


add("V10", D, v10)


def d04_pending(scn, slug, extra_by_vp):
    def f(vp):
        return (
            f"{SD}{scn}_{slug}_{vp}.png",
            "待验",
            "合成admin q4d04_admin；见路径",
            extra_by_vp(vp),
        )
    add(scn, D, f)


MAIL = "待验：三轮（C04–C06）未对该页做模板迁移/交互实测；D04 补 1440/1920 真实栈渲染图；补验条件：按 10 表检查点补交互实测并记录前后图；责任：应用中心/数据中心 UI 包 + D09"
d04_pending("V11", "agents", lambda vp: (
    "三轮未覆盖该页；D04 补图（16 行）；" + MAIL + "；既有：无 PageHeader（h1=0）"
    + ("、1440 横向溢出 1185/1116（h1=0 同族既有布局）" if vp == "1440x900" else "（1920 无横滚）")
))
d04_pending("V12", "agents_run", lambda vp: "三轮未覆盖该页；D04 补图（空态 0 行）；" + MAIL + "；既有：无 PageHeader（h1=0）；无横滚")
d04_pending("V13", "agent_orchestrations", lambda vp: "三轮未覆盖该页；D04 补图（8 行）；" + MAIL + "；既有：无 PageHeader（h1=0）；无横滚")
d04_pending("V14", "agent_tasks", lambda vp: "三轮未覆盖该页；D04 补图（空态 0 行）；" + MAIL + "；既有：无 PageHeader（h1=0）；无横滚")
d04_pending("V15", "research", lambda vp: "存量隐藏（visible=false，5433 存量口径 DRIFT-Q4D02-02）⇒ 导航不可见 + 直达页渲染；三轮未覆盖该页；D04 补图（研究分析入口）；" + MAIL + "；既有：无 PageHeader（h1=0）；无横滚")
d04_pending("V16", "research_compare", lambda vp: "存量隐藏（visible=false，5433 存量口径 DRIFT-Q4D02-02）⇒ 导航不可见 + 直达页渲染；三轮未覆盖该页；D04 补图（暂无可对比报告空态）；" + MAIL + "；既有：无 PageHeader（h1=0）；无横滚")

# ── 第二轮 C05（智能问答与企业知识） ─────────────────────────────────────
def c05_rows(scn, slug, note, actual, vps):
    def f(vp):
        return (f"{S5}{scn}_{slug}_{vp}.png", "通过", f"合成admin；{actual}", note)
    add(scn, vps, f)


c05_rows("V01", "chat", "C05 改后实测；输入栏不遮挡最后消息（05-chat-layout.json 5 档）；5 档无横滚；英文叶标签保留中文（批准例外 DEV-17）；390 菜单展开另图 V01_chat_390x844_menu.png", "/chat", F)
c05_rows("V02", "home", "C05 回归（v33 批次）；h1 20px/600；无横滚", "/home", D)
c05_rows("V17", "documents", "C05 改后实测；h1「文档中心」20px/600；5 档无横滚；上传弹窗/解析抽屉/知识问答引用另图", "/documents", F)


def v18(vp):
    return (
        f"{S5}V18_wiki_pages_{vp}.png",
        "通过",
        "合成admin；/admin/wiki-pages（存量隐藏，直达）",
        "存量隐藏（visible=false）⇒ 导航不可见 + 直达渲染（按存量口径）；C05 实测；无横滚；既有隐藏 20 码不出现在 admin 导航",
    )


add("V18", D, v18)
c05_rows("V19", "wiki_chat", "C05 改后实测；h1「Wiki Chat」20px/600；无横滚", "/wiki-chat", D)
c05_rows("V20", "wiki_categories", "C05 改后实测；h1「Wiki 分类管理」20px/600；无横滚", "/admin/wiki-categories", D)
c05_rows("V21", "wiki_links", "C05 改后实测；h1「Wiki ↔ Ontology 链接管理」20px/600；无横滚", "/admin/wiki-links", D)


def v22(vp):
    return (
        f"{S5}V22_wiki_graph_{vp}.png",
        "通过",
        "合成admin；/admin/wiki-graph（存量隐藏，直达）",
        "存量隐藏（visible=false）⇒ 导航不可见 + 直达渲染（按存量口径）；C05 实测；无横滚；canvas 模式保留自身 24",
    )


add("V22", D, v22)
c05_rows("V23", "document_relations_review", "C05 改后实测；h1「文档关联待复核」20px/600；10 行；无横滚", "/admin/document-relations-review", D)


def v24(vp):
    return (
        f"{S5}V24_retrieval_evals_{vp}.png",
        "通过",
        "合成admin；/retrieval-evals（存量隐藏，直达）",
        "存量隐藏（visible=false）⇒ 导航不可见 + 直达渲染（按存量口径）；C05 实测；35 行；无横滚",
    )


add("V24", D, v24)


def v25(vp):
    if vp == "1440x900":
        return (
            f"{S5}hidden_V25_wiki_conflicts_direct_1440x900.png",
            "通过",
            "合成admin；/admin/wiki-conflicts（隐藏，直达）",
            "隐藏项：导航不可见 + 直达页渲染（空结果 0 行「没有符合条件的冲突」）；未恢复隐藏菜单",
        )
    return (
        f"{SD}V25_wiki_conflicts_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/admin/wiki-conflicts（隐藏，直达）",
        "隐藏项 1920 直达补充（D04）；导航不可见 + 直达渲染（空结果）；未恢复隐藏菜单",
    )


add("V25", D, v25)


def v26(vp):
    if vp == "1440x900":
        return (
            f"{S5}hidden_V26_wiki_suggestions_direct_1440x900.png",
            "通过",
            "合成admin；/admin/wiki-suggestions（隐藏，直达）",
            "隐藏项：导航不可见 + 直达页渲染（空结果 0 行「没有符合条件的建议」）；未恢复隐藏菜单",
        )
    return (
        f"{SD}V26_wiki_suggestions_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/admin/wiki-suggestions（隐藏，直达）",
        "隐藏项 1920 直达补充（D04）；导航不可见 + 直达渲染（空结果）；未恢复隐藏菜单",
    )


add("V26", D, v26)


def v27(vp):
    if vp == "1440x900":
        return (
            f"{S5}hidden_V27_wiki_coverage_direct_1440x900.png",
            "通过",
            "合成admin；/admin/wiki-coverage（隐藏，直达）",
            "隐藏项：导航不可见 + 直达页渲染（528 格全缺失）；未恢复隐藏菜单",
        )
    return (
        f"{SD}V27_wiki_coverage_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/admin/wiki-coverage（隐藏，直达）",
        "隐藏项 1920 直达补充（D04）；导航不可见 + 直达渲染；未恢复隐藏菜单",
    )


add("V27", D, v27)


def v28(vp):
    return (
        f"{S5}V28_wiki_import_{vp}.png",
        "通过",
        "合成admin；/admin/wiki-import（存量隐藏，直达）",
        "存量隐藏（visible=false）⇒ 导航不可见 + 直达渲染（按存量口径）；C05 实测；h1「知识导入」；无横滚",
    )


add("V28", D, v28)
c05_rows("V29", "contract_clauses", "C05 改后实测；h1「合同条款候选复核」20px/600；空结果 0 行（真实数据）；无横滚；英文叶保留中文（批准例外 DEV-17）", "/contract-clauses", D)


def d04_pending_data(scn, slug, detail, overflow=None):
    def f(vp):
        extra = detail
        if overflow and vp == overflow[0]:
            extra += f"；{vp} 实测 workspace scrollWidth {overflow[1]} / clientWidth {overflow[2]} 横向溢出（既有页面布局，三轮未改该页）"
        elif overflow:
            extra += f"；{vp} 无横滚"
        return (
            f"{SD}{scn}_{slug}_{vp}.png",
            "待验",
            "合成admin q4d04_admin；见路径",
            "三轮（C04–C06）未对该页做模板迁移/交互实测；D04 补 1440/1920 真实栈渲染图；待验：业务与技术字段分离、详情返回保留筛选（按 10 表检查点）；"
            + extra
            + "；责任：数据中心 UI 包 + D09",
        )
    add(scn, D, f)


d04_pending_data("V30", "data_domains", "D04 实测 5 行、业务/技术视角切换器可见；既有：无 PageHeader（h1Count=0）、双留白（C04 C2 已列 /data-domains）")
d04_pending_data("V33", "kpi_governance", "存量隐藏（visible=false，5433 存量口径 DRIFT-Q4D02-02）⇒ 导航不可见 + 直达页渲染；D04 实测 KPI 治理看板（KPI 总数 12 / 已发布 12）；既有：无 PageHeader（h1Count=0）")
d04_pending_data("V35", "local_import", "D04 实测本地数据初始化（数据源 THBI Oracle）；既有：无 PageHeader（h1Count=0）")
d04_pending_data("V37", "ontology_properties", "D04 实测 20 行；既有：无 PageHeader（h1Count=0）、双留白（C04 C2 已列 /ontology-properties）")
d04_pending_data("V38", "discovery_review", "D04 实测 tabs 发现源/运行/评审/AI 建模（5 行）；既有：无 PageHeader（h1Count=0）、双留白（C04 C2 已列 /discovery-review）")
d04_pending_data("V39", "semantic_release", "D04 实测 9 行；既有：无 PageHeader（h1Count=0）、双留白（C04 C2 已列 /semantic-release）")
d04_pending_data("V40", "features", "D04 实测 6 行；既有：无 PageHeader（h1Count=0）", ("1440x900", 1326, 1116))
d04_pending_data("V41", "entity_mapping", "D04 实测 20 行；既有：无 PageHeader（h1Count=0）")
d04_pending_data("V42", "admin_feature_rules", "D04 实测 4 行；既有：无 PageHeader（h1Count=0）、双留白（C04 C2 已列 /admin/feature-rules）")
d04_pending_data("V43", "data_quality", "D04 实测 tabs 5 个（6 行）；既有：无 PageHeader（h1Count=0）", ("1440x900", 1331, 1116))
d04_pending_data("V44", "data_quality_rule_params", "存量隐藏（visible=false，5433 存量口径 DRIFT-Q4D02-02）⇒ 导航不可见 + 直达页渲染；D04 实测 6 行；既有：无 PageHeader（h1Count=0）", ("1440x900", 1502, 1116))
d04_pending_data("V45", "data_quality_generate", "存量隐藏（visible=false，5433 存量口径 DRIFT-Q4D02-02）⇒ 导航不可见 + 直达页渲染；实测 /data-quality/generate 重定向至 /data-quality?tab=generate（tabs 5）；既有：无 PageHeader（h1Count=0）")
d04_pending_data("V46", "data_quality_reports", "存量隐藏（visible=false，5433 存量口径 DRIFT-Q4D02-02）⇒ 导航不可见 + 直达页渲染；实测 /data-quality/reports 重定向至 /data-quality?tab=reports（暂无报告）；既有：无 PageHeader（h1Count=0）", ("1440x900", 1432, 1116))

# ── 数据中心：V31/V34/V36/V47/V73/V74 ──────────────────────────────────
V31_NOTE = "C04 复拍 5 档（1440/1920/1280/1024/390 + 883 对照）；h1 20px/600、顶栏 64；无横滚；批准例外 D5：C01-g 分组首排 274px 保持（用户 2026-12-30 决定不收紧）；长名/多域/空态/暗色另图"


def v31(vp):
    return (
        f"{S4}V31_business_{vp}.png",
        "通过",
        "合成user q4c04_data；/business-objects",
        V31_NOTE,
    )


add("V31", F, v31)


def v32(vp):
    if vp == "1440x900":
        return (
            f"{S4}V32_kpi_catalog_1440.png",
            "通过",
            "合成user q4c04_data；/kpi-catalog",
            "C04：200 / 12 行；既有页面无 PageHeader（C04 C2）；既有横向溢出 1564/1116（C04 C1，非本轮引入）；业务/技术分离说明保留",
        )
    return (
        f"{SD}V32_kpi_catalog_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/kpi-catalog",
        "D04 补拍 1920：12 行；既有横向溢出 1804/1596（C04 C1 同族）；无 PageHeader（C2）；非本轮引入",
    )


add("V32", D, v32)


def v34(vp):
    if vp == "1440x900":
        return (
            f"{S4}V34_object_workbench_1440.png",
            "通过",
            "合成user q4c04_data；/object-workbench",
            "C04 回归：/object-workbench 200（10 对象）；NAV-05 组件级覆盖视角分区/技术入口/非 admin 闸门；既有遗留无 PageHeader/双留白（C04 C2）",
        )
    return (
        f"{SD}V34_object_workbench_{vp}.png",
        "通过",
        "合成admin q4d04_admin；/object-workbench",
        "D04 补拍（真实栈）；无横滚；既有遗留：无 PageHeader（h1Count=0）/双留白（C04 C2）",
    )


add("V34", F, v34)


def v36(vp):
    if vp == "1440x900":
        return (
            f"{S4}V36_ontology_canvas_view_technical_1440x900.png",
            "通过",
            "合成user q4c04_tech；/ontology?perspective=technical&tab=canvas",
            "C04 回归：技术视角多视图画布（节点/拖动），无横滚（另图 V36_ontology_canvas_technical_1440x900.png）；NAV-05 覆盖视角/页签/返回保留（组件级）",
        )
    return (
        f"{SD}V36_ontology_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/ontology?perspective=technical",
        "D04 补拍 1920（technical 列表 21 行；tabs 7）；另图 V36_ontology_canvas_1920x1080.png（画布 1920）；无横滚",
    )


add("V36", D, v36)


def v47(vp):
    if vp == "1440x900":
        return (
            f"{S4}V47_lineage_1440.png",
            "通过",
            "合成user q4c04_data；/lineage",
            "C04 回归：109 条边、SVG + canvas、层级筛选 7/7、无横滚",
        )
    return (
        f"{SD}V47_lineage_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/lineage",
        "D04 补拍 1920（tabs 可视化/管理）；无横滚",
    )


add("V47", D, v47)


def v73(vp):
    if vp == "1440x900":
        return (
            f"{S4}V73_object_detail_Q4C04LONG_1440x900.png",
            "通过",
            "合成user q4c04_data；/business-objects/Q4C04LONG?perspective=business",
            "C04：详情 → 浏览器后退 → /business-objects?q=Q4C04LONG，搜索值保留、1 张卡片保留（另图 V73_object_detail_back_1440x900.png）",
        )
    return (
        f"{SD}V73_object_detail_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/business-objects/AR",
        "D04 补拍 1920 直开详情（真实对象 AR）；「返回后定位原卡片」沿用 1440 Q4C04LONG 实测（URL 保留 q=）",
    )


add("V73", D, v73)


def v74(vp):
    if vp == "1440x900":
        return (
            f"{S4}V74_ontology_drafts_technical_1440x900.png",
            "通过",
            "合成user q4c04_tech；/ontology?tab=drafts&perspective=technical",
            "C04：技术视角草稿管理 Tab，GET /knowledge-drafts 200（空列表）；开发模式 StrictMode 中止首轮请求「网络异常 ×2」为既有观察 C3",
        )
    return (
        f"{SD}V74_ontology_drafts_1920x1080.png",
        "通过",
        "合成admin q4d04_admin；/ontology?tab=drafts&perspective=technical",
        "D04 补拍 1920；同 Tab 渲染、接口 200（空列表）；toast「网络异常 ×2」为既有 StrictMode 观察（C04 C3，非数据失败）",
    )


add("V74", D, v74)

# ── 第三轮 C06（配置运维、安全与系统管理） ───────────────────────────────
def c06_rows(scn, slug, note, vps):
    def f(vp):
        return (f"{S6}{scn}_{slug}_{vp}.png", "通过", "合成admin；见路径", note)
    add(scn, vps, f)


c06_rows("V48", "workflow_definitions", "C06 改后实测；h1「工作流定义」20px/600；1 行（真实）；无横滚；英文另图", D)
c06_rows("V49", "workflow_instances", "C06 改后实测；h1「工作流实例」20px/600；20 行；无横滚", D)
c06_rows("V50", "workflow_approvals", "C06 改后实测；h1「我的待办审批」20px/600；0 行（真实无待办，未伪造）；无横滚", D)
c06_rows("V51", "datasource", "C06 改后实测；5 档无横滚；连接信息脱敏（无口令/密钥）；暗色/英文/390 菜单另图", F)
c06_rows("V52", "dictionaries", "C06 改后实测；h1「字典配置」20px/600；12 行；无横滚", D)
c06_rows("V53", "admin_system_config", "C06 改后实测；h1「系统参数」20px/600；20 行；表格 scroll.x 局部滚动", D)
c06_rows("V54", "models", "C06 改后实测；h1「模型配置管理」20px/600；7 行；暗色另图；无横滚；apiEndpoint 无凭据", D)
c06_rows("V55", "embeddings", "C06 改后实测；h1「Embedding 服务管理」20px/600；3 行；无横滚", D)
c06_rows("V56", "admin_tools", "C06 改后实测；h1「工具配置管理」20px/600；17 行；无横滚", D)
c06_rows("V57", "graph", "C06 改后实测；h1「Neo4j 图库」20px/600；0 行（测试实例真实空库，未伪造）；无横滚", D)
c06_rows("V58", "vectors", "C06 改后实测；h1「Milvus 向量库」20px/600；分页 20 行（共 10229）；无横滚", D)
c06_rows("V59", "status", "C06 改后实测；h1「服务状态」20px/600；13 行（端点脱敏 qa_user:***@）；暗色另图；无横滚", D)
c06_rows("V60", "usage", "C06 改后实测；h1「用量看板」20px/600；30 行；图表随视口缩放（06-chart-resize.json）；暗色另图；无横滚", D)


def v61(vp):
    return (
        f"{S6}V61_ops_dashboard_{vp}.png",
        "通过",
        "合成admin；/ops-dashboard（存量隐藏，直达）",
        "存量隐藏（visible=false）⇒ 导航不可见 + 直达页渲染（按存量口径）；C06 实测；30 行；非 admin 403 另图（role_ops_ops_dashboard_403_1440x900.png）",
    )


add("V61", D, v61)
c06_rows("V62", "admin_audit", "C06 改后实测（含 V62 500 修复：entity_id 可空）；h1「审计日志」20px/600；5 档无横滚；筛选/分页/展开行详情另图；非 admin 403 另图", F)
c06_rows("V63", "admin_organizations", "C06 改后实测；h1「组织管理」20px/600；树形+列表 Tab；树滚动容器；无横滚", D)
c06_rows("V64", "admin_users", "C06 改后实测；h1「用户管理」20px/600；20 行；1440 溢出修复（1129/1116→1116/1116）；暗色/英文另图", D)
c06_rows("V65", "admin_roles", "C06 改后实测；h1「角色管理」20px/600；8 行（含合成角色）；暗色/英文另图；无横滚", D)
c06_rows("V66", "admin_menus", "C06 改后实测；h1「菜单管理」20px/600；390 溢出修复（452/390→390/390）；5 档无横滚；暗色/390 菜单另图", F)
c06_rows("V67", "profile", "C06 改后实测；h1「个人信息」20px/600；表单无溢出；英文另图", D)


def v68(vp):
    return (
        f"{S6}V68_change_password_{vp}.png",
        "通过",
        "合成admin；/change-password（隐藏，直达）",
        "隐藏（visible=false）⇒ 导航不可见 + 直达页渲染（按存量口径）；C06 实测；h1「修改密码」20px/600；3 个密码框；无溢出；英文另图",
    )


add("V68", D, v68)


def v69(vp):
    if vp == "1440x900":
        return (
            f"{S4}V69_applications_admin_1440x900.png",
            "通过",
            "合成admin q4c04_admin；/applications",
            "C04：采购协同卡 1 张（5 子页标签）；应用设计入口 1 张；设计/运行互不推导（另图 V69_applications_design_only_1440x900.png）；h1「应用目录」20px/600；无横滚",
        )
    return (
        f"{SD}V69_applications_{vp}.png",
        "通过",
        "合成admin q4d04_admin；/applications",
        "D04 补拍；h1「应用目录」20px/600；无横滚（390 无横滚）",
    )


add("V69", F, v69)


def v70(vp):
    if vp == "1440x900":
        return (
            f"{S4}V70_procurement_redirect_admin_1440x900.png",
            "通过",
            "合成admin q4c04_admin；/procurement → /procurement/copilot",
            "C04：admin 落地 /procurement/copilot；仅催货身份 → /procurement/chase（另图 V70_procurement_chase_only_1440x900.png）；重定向记录在 03-capture.json",
        )
    return (
        f"{SD}V70_procurement_{vp}.png",
        "通过",
        "合成admin q4d04_admin；/procurement → /procurement/copilot",
        "D04 补拍；落地 /procurement/copilot；h1「采购 Copilot」20px/600；无横滚",
    )


add("V70", F, v70)


def v71(vp):
    return (
        f"{S5}V71_answer_citations_{vp}.png",
        "通过",
        "合成admin；/chat（合成会话 q4c05-chat-001）",
        "C05：回答卡 +「证据·制度条款」2 条（版本 17 + 位置）；显式降级 REAL_RUN_FIELDS_MISSING（未调真实 LLM，不伪装完整）；5 档无横滚",
    )


add("V71", F, v71)


def v72(vp):
    return (
        f"{S6}V72_grant_modal_{vp}.png",
        "通过",
        "合成admin；/admin/roles（授权弹窗，合成角色 q4c06_grantdemo）",
        "C06：授权半选 indeterminate=3 / checked=2；授权树可滚动（2884>450）；containsRealAccount=false（不暴露真实账号）；保存 toast「授权已保存」另图",
    )


add("V72", D, v72)


def v75(vp):
    return (
        f"{S5}V75_preview_{vp}.png",
        "通过",
        "合成admin；/preview?documentKey=SAMPLE-EVAL-001&versionId=20#blk-0001",
        "C05：从 /documents 知识问答引用点击进入（另图 V75_preview_from_test_doc_1440x900.png）；iframe 命中 blk-0001 高亮 1 处；切换版本/撤权受控",
    )


add("V75", D, v75)


def v76(vp):
    return (
        f"{S4}V76_designer_open_{vp}.png",
        "通过",
        "合成admin q4c04_admin；/admin/ai-applications（设计器打开态）",
        "C04：设计器 8 步 Steps 无裁切（1042/1042 @1440、1522/1522 @1920）；设计页与运行目录分离；取消后详情/选中保留",
    )


add("V76", D, v76)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    with open(args.src, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fieldnames = reader.fieldnames
        rows = list(reader)

    filled = 0
    for row in rows:
        scn = row["场景"]
        vp = row["适用视口"]
        spec = ROWS.get(scn)
        if not spec or vp not in spec:
            raise SystemExit(f"缺少映射：{scn} {vp}")
        path, result, actual, note = spec[vp]
        row["实际路由/角色"] = actual
        row["结果"] = result
        row["图证"] = path
        row["差异与复测"] = note
        filled += 1

    if filled != len(rows):
        raise SystemExit(f"填写行数不一致：{filled} != {len(rows)}")

    with open(args.out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, lineterminator='\n')
        w.writeheader()
        w.writerows(rows)
    print(f"filled {filled} rows -> {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
