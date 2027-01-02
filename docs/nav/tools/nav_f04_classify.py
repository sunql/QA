#!/usr/bin/env python3
"""NAV-F04 · 静态扫描 + 真实浏览器读数 → 五类分组 / 台账填报副本 / 交接清单。

输入（只读）：
  docs/nav/evidence/NAV-F04/01_routes_scan.json
  docs/nav/evidence/NAV-F04/02_browser_measure.json
  Harness/changes/2027-01-01-q4-d04-full-site-regression/evidence/10_UI逐视口取证.filled.csv
输出：
  docs/nav/evidence/NAV-F04/F04页面扫描.filled.csv     （台账模板列，副本，不覆盖原件）
  docs/nav/evidence/NAV-F04/03_classification.json     （逐路由结构化判定与分组）
  docs/nav/evidence/NAV-F04/03_scroll_readings.csv     （横滚单列：V11/V32/V40/V43/V44/V46@1440 + V32@1920）
  docs/nav/evidence/NAV-F04/03_f03_intersection.csv    （与 F03 交互 38 项交集）
  docs/nav/evidence/NAV-F04/03_exclusive_files.csv     （独占文件清单）
"""
from __future__ import annotations

import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
EV = ROOT / "docs" / "nav" / "evidence" / "NAV-F04"
D04_CSV = ROOT / "Harness" / "changes" / "2027-01-01-q4-d04-full-site-regression" / "evidence" / "10_UI逐视口取证.filled.csv"

# F03 交互 38 项（19 场景 × 1440/1920），来源 docs/1230/.../台账/F03交互38项.csv
F03_SCENES = [
    "V11", "V12", "V13", "V14", "V15", "V16",
    "V30", "V33", "V35", "V37", "V38", "V39", "V40", "V41", "V42",
    "V43", "V44", "V45", "V46",
]

# 明确阻塞（权限/隐藏菜单/数据缺失）的路由
BLOCKED = {
    "/procurement/rfq": "存量隐藏（visible=false）+ 采购工作区 outOfScope；F06 权限裁定后可测（D04 记通过=隐藏不可见+直达越范围提示）",
    "/procurement/knowledge": "存量隐藏（visible=false）+ 采购工作区 outOfScope；F06 权限裁定后可测（D04 记通过=隐藏不可见+直达越范围提示）",
    "/data-quality/reports/share/:token": "数据阻塞：evaluation_report_share 0 行 / 无真实分享 token；页面显示「共享链接无效或已过期」",
    "/data-quality/reports/:id": "数据阻塞：evaluation_report 0 行；id=2 报「评估报告不存在」",
    "/research/:id": "权限/数据阻塞：research_session 真实 id 报「研究会话不存在」（claim 校验）；无可用真实对象",
    "/research/:id/report": "权限/数据阻塞：同 /research/:id（研究会话不存在）；无可用真实对象",
}

# 仅缺证据 / 口径待裁定（非 P1 代码判定的特殊模式页）
ONLY_EVIDENCE = {
    "/ontology": "canvas/分栏模式（data-page-mode 允许自有滚动）；标题为 Title level=4（h4 20px/600）非 PageHeader h1；边距单层 24；D04 V36 通过；是否要求 canvas 页补 PageHeader/唯一 h1 待 D 裁定",
    "/lineage": "canvas 模式；页面为 Card 标题（16px/600）无 PageHeader/h1；外壳 0 + 页根 16 单层；D04 V47 通过；是否要求补 PageHeader/唯一 h1 待 D 裁定",
    "/research/compare": "空态（无真实对比报告数据）：页面仅 Empty 空态、无页标题；单层 24；真实有数据态标题与布局需补证据（F03 亦列待验）",
}

# 特殊情况（标题来源 / 备注）
SPECIAL_NOTES = {
    "/home": "h1 20px/600 为首页自定义问候（非 PageHeader）；壳 24 + 页根 24 = 48 双留白",
    "/procurement/bindings": "父级已提供标题（工作区 h4「采购协同工作区」20px/600）+ 页面 h2「采购源绑定（管理台）」21px/700 ⇒ 真实重复（双标题）；壳 24 + 页面块 24 = 48 双留白；V09 按存量可见",
    "/procurement/rfq": "父级已提供标题（工作区 h4）+ 页面 h2「询价草稿」21px/700；outOfScope 遮罩下仍渲染；壳 24 + 页面 24 = 48",
    "/procurement/knowledge": "父级已提供标题（工作区 h4）+ 页面 h2「采购知识检索」21px/700；outOfScope 遮罩下仍渲染；壳 24 + 页面 24 = 48",
    "/data-quality/generate": "嵌入页（DataQualityPage Tabs 的「规则生成向导」页签，App 路由重定向）；无 PageHeader/h1；壳24 + Tabs 根24 + tab 内容24 = 72 三层",
    "/data-quality/reports": "嵌入页（DataQualityPage Tabs 的「评估报告」页签，App 路由重定向）；无 PageHeader/h1；壳24 + Tabs 根24 + tab 内容24 = 72 三层；1440 横滚",
    "/data-quality": "DataQualityPage 容器页：无 PageHeader/h1；壳24 + Tabs 根24 = 48 双留白；1440 横滚",
    "/business-objects/:code": "对象详情分支（与 V31 列表共用 BusinessObjectPage.tsx）：详情分支无 PageHeader（h2 21px/700）；壳24+页根24=48；列表路由 /business-objects 已达标",
    "/object-workbench": "D04 V34 通过但模板未对齐：无 PageHeader（h2 21px/700）；壳24+页根24=48 双留白（C04-C2 点名）",
    "/data-domains": "C04-C2 点名：无 PageHeader（h2 21px/700）；壳24+页根24=48（V30 待验）",
    "/semantic-release": "C04-C2 点名：无 PageHeader（h2 21px/700）；壳24+页根24=48（V39 待验）",
    "/ontology-properties": "C04-C2 点名：无 PageHeader（Title level=3 / h3）；壳24+页根24=48（V37 待验）",
    "/discovery-review": "C04-C2 点名：无 PageHeader（h2 21px/700）；壳24+页根24=48（V38 待验）",
    "/admin/feature-rules": "C04-C2 点名：无 PageHeader/无页标题；壳24+页根24=48（V42 待验）",
    "/kpi-catalog": "V32：无 PageHeader/h1；单层边距 24；横滚 1440 1804/1116、1920 1804/1596（既有）",
    "/features": "V40：无 PageHeader/h1；单层边距 24；横滚 1440 1326/1116（1920 正常）",
    "/data-quality/rule-params": "V44：无 PageHeader（h2 21px/700）；壳24+页根24=48；横滚 1440 1502/1116（1920 正常）",
    "/agents": "V11：无 PageHeader/h1；单层边距 24；横滚 1440 1185/1116（1920 正常）",
    "/agents/run": "V12：无 PageHeader；标题为 Card 内 h4「Agent 运行时 · 直接调用」20px/600；外层 24 单层（卡内 12）",
    "/agent-orchestrations": "V13：无 PageHeader；标题为 Card 内 h4「Agent 编排配置」20px/600；单层 24（卡内 12）",
    "/agent-tasks": "V14：无 PageHeader；标题为 Card 内 h4「Agent 任务」20px/600；单层 24（卡内 12）",
    "/kpi-governance": "V33：无 PageHeader（h2「KPI 治理看板」21px/700）；单层 24",
    "/local-import": "V35：无 PageHeader/h1（Card 标题「本地数据初始化」16px/600）；单层 24",
    "/entity-mapping": "V41：无 PageHeader/无任何页标题；单层 24",
    "/research": "V15：无 PageHeader（Title level=4 / h4「研究分析」20px/600）；壳24 + 页根16 = 40",
    "/research/history": "无 PageHeader（Title level=4 / h4「历史会话」20px/600，位于返回行）；壳24 + 页根16 = 40",
    "/research/compare": "V16：空态无标题；单层 24；无真实对比数据",
    "/admin/wiki-conflicts": "V25 存量隐藏：无 PageHeader（h2「冲突检测」21px/700）；壳24+页根24=48（C05 C2 已登记隐藏页未对齐）",
    "/admin/wiki-suggestions": "V26 存量隐藏：无 PageHeader（h2「结构化建议」21px/700）；壳24+页根24=48（C05 C2）",
    "/admin/wiki-coverage": "V27 存量隐藏：无 PageHeader（h2「覆盖度看板」21px/700）；壳24+页根24=48（C05 C2）",
    "/data-quality/rules/batch-create": "动态子路由（76 场景外）：无 PageHeader（h3「批量新建规则」）；壳24+页根24=48",
    "/data-quality/reports/new": "动态子路由（76 场景外）：无 PageHeader（h2「新建评估报告」21px/700）；壳24+页根24=48",
    "/data-quality/reports/compare": "动态子路由（76 场景外）：无 PageHeader（h3「报告对比」）；单层 24",
    "/documents/workbook-review/:catalogId": "动态子路由（76 场景外，catalogId=303 真实数据）：无 PageHeader/h1；壳24+页根24=48",
    "/ontology": "canvas/分栏模式；Title level=4（h4「业务语义管理」20px/600）非 PageHeader；外壳 0 + 页根 24 单层",
    "/lineage": "canvas 模式；Card 标题「数据血缘」16px/600 无 PageHeader/h1；外壳 0 + 页根 16 单层",
    "/procurement": "根入口重定向 → /procurement/copilot（V70）：实测落地 /procurement/copilot，h1 20px/600、单层 24（chat 模式）",
    "/preview": "V75 上下文：PageHeader h1 20px/600；单层 24（缺文档标识提示为上下文态）",
    "/profile": "V67：PageHeader 达标；单层 24",
    "/change-password": "V68 存量隐藏，直达页 PageHeader 达标；单层 24",
}

CATEGORY_MAP = {
    "已达标": "已达标",
    "仅缺证据": "仅缺证据",
    "P1视觉": "P1视觉",
    "待权限（阻塞）": "待权限（阻塞）",
    "P0阻断": "P0阻断",
}


def load_scenes() -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    with D04_CSV.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            raw_path = row["路径"].strip()
            route = raw_path.split("?")[0]
            item = {
                "scene": row["场景"],
                "center": row["中心"],
                "name": row["名称"],
                "menu_code": row["菜单码或上下文"],
                "owner_pkg": row["责任包"],
                "static_hidden": row["静态隐藏"] == "True",
            }
            lst = out.setdefault(route, [])
            if not any(x["scene"] == item["scene"] for x in lst):
                lst.append(item)
    return out


def style_ok(m: dict) -> bool:
    h1s = [h for h in m.get("h1s", []) if h.get("visible")]
    if len(h1s) != 1:
        return False
    h = h1s[0]
    return (
        h.get("fontSize") == "20px"
        and h.get("fontWeight") == "600"
        and bool(h.get("inPageHeader"))
    )


def effective_inset(m: dict) -> int | None:
    anchor = m.get("contentAnchor") or ""
    delta = m.get("contentLeftDelta")
    cum = m.get("cumulativePaddingLeft")
    if anchor.startswith("heading") and isinstance(delta, int) and 24 <= delta <= 80:
        return max(delta, cum or 0)
    return cum


COMPONENT_OVERRIDE = {
    "/data-quality/generate": "frontend/src/pages/DataQualityPage.tsx",
    "/data-quality/reports": "frontend/src/pages/DataQualityPage.tsx",
    "/procurement": "frontend/src/pages/ProcurementCopilotPage.tsx",
}

CENTER_BATCH = {
    "智能问答": "批次 2（知识问答）",
    "企业知识": "批次 2（知识问答）",
    "应用": "批次 1（应用与数据）",
    "数据": "批次 1（应用与数据）",
    "配置运维": "批次 3（运维安全系统）",
    "安全": "批次 3（运维安全系统）",
    "系统管理": "批次 3（运维安全系统）",
}


def batch_for(route: str, centers: list[str]) -> str:
    batches = [CENTER_BATCH[c] for c in centers if c in CENTER_BATCH]
    if batches:
        return batches[0]
    if route.startswith(("/data-quality", "/research", "/business-objects", "/object-workbench", "/procurement")):
        return "批次 1（应用与数据）"
    if route.startswith(("/documents", "/admin/wiki", "/preview")):
        return "批次 2（知识问答）"
    return "批次 1（应用与数据）"


def describe_h1(m: dict) -> tuple[str, str]:
    h1s = [h for h in m.get("h1s", []) if h.get("visible")]
    if h1s:
        h = h1s[0]
        src = "PageHeader" if h.get("inPageHeader") else "非 PageHeader（页面自定义 h1）"
        return "1", f"{h['fontSize']}/{h['fontWeight']}（{h.get('color')}，{src}）"
    headings = m.get("headings", [])
    if headings:
        preferred = [x for x in headings if x["tag"] in ("h1", "h2", "h3")] or headings
        first = preferred[0]
        return "0", f"无 h1；{first['tag']} {first['fontSize']}/{first['fontWeight']}（{first['text'][:24]}）"
    return "0", "无 h1/无可见页标题"


def classify(route: str, m: dict, scan_row: dict) -> tuple[str, str, list[str]]:
    flags: list[str] = []
    if route in BLOCKED:
        return "待权限（阻塞）", BLOCKED[route], ["blocked"]
    if route in ONLY_EVIDENCE:
        return "仅缺证据", ONLY_EVIDENCE[route], ["only-evidence"]
    vh1 = m.get("visibleH1Count", 0)
    h1s = [h for h in m.get("h1s", []) if h.get("visible")]
    if vh1 != 1:
        flags.append("无唯一可见h1")
    else:
        h = h1s[0]
        if not (h.get("fontSize") == "20px" and h.get("fontWeight") == "600"):
            flags.append(f"h1 字号/字重 {h.get('fontSize')}/{h.get('fontWeight')} ≠ 20px/600")
        if not h.get("inPageHeader"):
            flags.append("h1 非 PageHeader")
    shell = m.get("shellPaddingLeft") or 0
    root = m.get("rootPaddingLeft") or 0
    eff = effective_inset(m) or 0
    if (shell >= 24 and (root >= 16 or eff >= 40)) or (root >= 24 and eff >= 40):
        flags.append(f"双留白/多层边距（累计 {eff}px）")
    if m.get("horizontalOverflow"):
        flags.append(
            f"横向溢出 {m.get('scrollWidth')}/{m.get('clientWidth')} (+{m.get('scrollWidth') - m.get('clientWidth')})"
        )
    if flags:
        return "P1视觉", "；".join(flags), flags
    return "已达标", "", flags


def main() -> int:
    scan = json.loads((EV / "01_routes_scan.json").read_text(encoding="utf-8"))
    meas = json.loads((EV / "02_browser_measure.json").read_text(encoding="utf-8"))
    scenes = load_scenes()
    scan_by_route = {r["route"]: r for r in scan["routes"]}
    shots_by_key = {}
    for s in meas.get("shots", []):
        shots_by_key[(s["route"], s["viewport"])] = s["file"]

    rows = []
    details = {}
    groups: dict[str, list[str]] = {k: [] for k in CATEGORY_MAP}

    measure_1440 = {k.split("@")[0]: v for k, v in meas["measurements"].items() if v.get("viewport") == "1440x900"}
    routes_sorted = sorted(measure_1440.keys())

    for route in routes_sorted:
        m = measure_1440[route]
        srow = scan_by_route.get(route, {})
        scene_items = scenes.get(route, [])
        scene_str = "/".join(x["scene"] for x in scene_items) if scene_items else "—（动态/子路由）"
        centers = sorted({x["center"] for x in scene_items}) if scene_items else []
        owner_pkgs = sorted({x["owner_pkg"] for x in scene_items}) if scene_items else []
        historical = (
            f"{'/'.join(owner_pkgs)}（UI-V14）＋D04 185行" if scene_items else "基线既有（76 场景外）"
        )
        category, reason, flags = classify(route, m, srow)
        groups[category].append(route)

        h1_count, style_desc = describe_h1(m)
        vh1 = m.get("visibleH1Count", 0)
        h1s = [h for h in m.get("h1s", []) if h.get("visible")]
        if vh1 == 1 and h1s:
            h = h1s[0]
            font_cell = f"{h['fontSize']}/{h['fontWeight']}（{h['text'][:24]}）"
        else:
            font_cell = style_desc
        shell = m.get("shellPaddingLeft") or 0
        root = m.get("rootPaddingLeft") or 0
        eff = effective_inset(m)
        outer_cell = f"{shell}（外壳）"
        if route in ("/data-quality/generate", "/data-quality/reports"):
            inner_cell = f"{root}（Tabs 根）+24（tab 内容）→累计 {eff}（三层）"
        elif route in ("/procurement/bindings", "/procurement/rfq", "/procurement/knowledge"):
            inner_cell = f"{root}（页面根 0；工作区内容块 24）→累计 {eff}（双层）"
        else:
            inner_cell = f"{root}（页面根）"
            if eff is not None and eff != shell + root:
                inner_cell += f"→内容锚点 {eff}"

        sw = m.get("scrollWidth")
        cw = m.get("clientWidth")
        overflow_cell = f"{sw}/{cw}" + ("（横滚）" if m.get("horizontalOverflow") else "（无横滚）")
        if route == "/kpi-catalog":
            m1920 = meas["measurements"].get("/kpi-catalog@1920x1080", {})
            overflow_cell += f"；1920: {m1920.get('scrollWidth')}/{m1920.get('clientWidth')}（横滚）"

        if category == "已达标":
            reuse = "复用（不改）"
            owner = "F04/A（复用）"
            retest = "已实测达标；F03 交互另列" if scene_str in ("V01/V71", "V03/V76", "V65/V72") else "已实测达标"
        elif category == "仅缺证据":
            reuse = "仅补证（本扫描已补布局读数；交互另归 F03）"
            owner = "D 裁定 / F04-A"
            retest = "布局已实测；口径/真实数据态待补证"
        elif category == "P1视觉":
            reuse = "确需代码修改（交 F05，按批；本线不改）"
            owner = "F05（A公共层 / C页面）"
            retest = "待 F05 改后同视口复测（1440/1920）；F03 基线先存"
        else:
            reuse = "阻塞（待权限/数据）"
            owner = "F06/B（权限）/D（数据）"
            retest = "阻塞解除后复测"

        evidence_parts = [
            f"docs/nav/evidence/NAV-F04/02_browser_measure.json#{route}@1440x900",
        ]
        shot = shots_by_key.get((route, "1440x900"))
        if shot:
            evidence_parts.append(shot)
        note = SPECIAL_NOTES.get(route, "")
        test_result_cell = reason or note or "实测达标（唯一可见 h1 20px/600；单层边距；无横滚）"
        if category == "P1视觉" and reason and note:
            test_result_cell = f"{reason}；{note}"

        rows.append(
            {
                "路由": route,
                "场景": scene_str,
                "组件路径": COMPONENT_OVERRIDE.get(
                    route,
                    ("frontend/src/" + srow["componentFile"]) if srow.get("componentFile") else "",
                ),
                "历史归属": historical,
                "角色": "合成 admin（专用隔离库）",
                "h1数": h1_count,
                "字号字重": font_cell,
                "外层边距": outer_cell,
                "内层边距": inner_cell,
                "横滚读数": overflow_cell,
                "问题级别": category,
                "复用或修改": reuse,
                "责任线": owner,
                "PR": "#408（证据草案，Draft）",
                "证据": "；".join(evidence_parts),
                "复测结果": test_result_cell,
            }
        )
        details[route] = {
            "scene": scene_str,
            "centers": centers,
            "f05Batch": batch_for(route, centers),
            "ownerPkgs": owner_pkgs,
            "componentFile": COMPONENT_OVERRIDE.get(
                route,
                ("frontend/src/" + srow["componentFile"]) if srow.get("componentFile") else None,
            ),
            "component": srow.get("component"),
            "htmlMenuCode": srow.get("menuCode"),
            "menuHidden": srow.get("menuHidden"),
            "measurements": {
                "visibleH1Count": m.get("visibleH1Count"),
                "h1s": m.get("h1s"),
                "pageHeaderCount": m.get("pageHeaderCount"),
                "headings": m.get("headings"),
                "shellPaddingLeft": m.get("shellPaddingLeft"),
                "rootPaddingLeft": m.get("rootPaddingLeft"),
                "cumulativePaddingLeft": m.get("cumulativePaddingLeft"),
                "contentLeftDelta": m.get("contentLeftDelta"),
                "contentAnchor": m.get("contentAnchor"),
                "effectiveInset": eff,
                "scrollWidth": m.get("scrollWidth"),
                "clientWidth": m.get("clientWidth"),
                "horizontalOverflow": m.get("horizontalOverflow"),
                "overflowElements": m.get("overflowElements"),
                "url": m.get("url"),
                "alerts": m.get("alerts"),
                "toasts": m.get("toasts"),
                "outOfScope": m.get("outOfScope"),
                "centerEmpty": m.get("centerEmpty"),
                "consoleErrorCount": m.get("consoleErrorCount"),
            },
            "category": category,
            "reason": reason,
            "flags": flags,
            "note": note,
            "shot": shot,
        }

    header = [
        "路由", "场景", "组件路径", "历史归属", "角色", "h1数", "字号字重", "外层边距", "内层边距",
        "横滚读数", "问题级别", "复用或修改", "责任线", "PR", "证据", "复测结果",
    ]
    with (EV / "F04页面扫描.filled.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=header)
        w.writeheader()
        w.writerows(rows)

    # 横滚单列
    scroll_targets = ["/agents", "/kpi-catalog", "/features", "/data-quality", "/data-quality/rule-params", "/data-quality/reports"]
    with (EV / "03_scroll_readings.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["场景", "路由", "视口", "scrollWidth/clientWidth", "溢出量", "是否横滚", "最宽溢出元素", "证据"])
        for route in scroll_targets:
            for vp in ("1440x900", "1920x1080"):
                if vp == "1920x1080" and route != "/kpi-catalog":
                    continue
                m = meas["measurements"].get(f"{route}@{vp}")
                if not m:
                    continue
                sw, cw = m.get("scrollWidth"), m.get("clientWidth")
                top = m.get("overflowElements") or []
                top_desc = (
                    f"{top[0]['tag']} w={top[0]['width']} overBy={top[0]['overBy']}" if top else "—"
                )
                scene = "/".join(x["scene"] for x in scenes.get(route, [])) or "—"
                w.writerow(
                    [
                        scene, route, vp, f"{sw}/{cw}", (sw - cw) if sw and cw else "",
                        "是" if m.get("horizontalOverflow") else "否", top_desc,
                        f"docs/nav/evidence/NAV-F04/02_browser_measure.json#{route}@{vp}",
                    ]
                )

    # F03 交集
    with (EV / "03_f03_intersection.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["场景", "路由", "视口(2)", "F03行数", "F04分类", "F04问题摘要", "组件文件", "F03交集说明"])
        for scene in F03_SCENES:
            matched = [(r, d) for r, d in details.items() if scene in d["scene"].split("/")]
            if not matched:
                w.writerow([scene, "", 2, 2, "未匹配", "", "", "未能匹配路由"])
                continue
            route, d = matched[0]
            w.writerow(
                [
                    scene, route, 2, 2, d["category"],
                    d["reason"] or d["note"] or "实测达标",
                    d["componentFile"] or "",
                    f"该场景 1440/1920 两行属 F03 待验，且被 F04 纳入盘点；F05 若改此页，F03 先存改前基线、F07 重跑",
                ]
            )

    # 独占文件清单：按页面组件文件汇总 P1/仅缺证据/阻塞 涉及文件
    file_rows = {}
    for route, d in details.items():
        f = d["componentFile"]
        if not f or not f.startswith("frontend/src/pages/"):
            continue
        f = f[len("frontend/src/"):]
        if f not in ("pages/DataQualityPage.tsx",):
            pass
        if d["category"] not in ("P1视觉", "仅缺证据", "待权限（阻塞）"):
            continue
        entry = file_rows.setdefault(
            f,
            {"routes": [], "scenes": [], "categories": set(), "sharedRisk": ""},
        )
        entry["routes"].append(route)
        if d["scene"] not in ("—（动态/子路由）", "—"):
            entry["scenes"].append(d["scene"])
        entry["categories"].add(d["category"])
    with (EV / "03_exclusive_files.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["文件", "涉及路由", "涉及场景", "F04分类", "独占性", "F05批次", "备注"])
        for f in sorted(file_rows):
            e = file_rows[f]
            routes_j = "；".join(sorted(set(e["routes"])))
            scenes_j = "/".join(sorted(set(e["scenes"]))) or "—"
            cats = "/".join(sorted(e["categories"]))
            exclusive = "独占（仅本线 F05 改）"
            note = ""
            if f == "pages/ProcurementChasePage.tsx":
                exclusive = "非独占：F02 独占（本表不列改）"
                note = "V07 属 F02 独占；F04 只登记"
            elif f == "pages/BusinessObjectPage.tsx":
                exclusive = "半独占：同文件含已达标列表路由 V31"
                note = "只改详情分支，禁止回归列表 V31（PageHeader 已达标）"
            elif f == "pages/DataQualityPage.tsx":
                exclusive = "半独占：同文件承载 V44/V45/V46 嵌入页"
                note = "同文件承载 V43 容器与 V45/V46 嵌入页；须一次性设计（根 padding / tab 内层 / 标题 / 表格 scroll.x）"
            elif f in ("pages/ProcurementBindingsPage.tsx",):
                exclusive = "独占（F05）；但属采购工作区嵌入页"
                note = "父级工作区已有 h4 标题（真实重复）；去双留白 + PageHeader"
            elif f in ("pages/ProcurementRfqPage.tsx", "pages/ProcurementKnowledgePage.tsx"):
                exclusive = "独占（隐藏项，阻塞待 F06）"
                note = "存量隐藏 + outOfScope；F06 裁定后再排 F05"
            elif f in ("pages/OntologyPage.tsx", "pages/LineagePage.tsx"):
                exclusive = "独占（canvas 模式，口径待 D 裁定）"
                note = "仅缺证据/口径待裁定；若 D 裁定需 PageHeader 再排 F05"
            if f == "pages/AdminFeatureRulesPage.tsx":
                exclusive = "独占（仅本线 F05 改）"
            batches = sorted({details[r].get("f05Batch") for r in e["routes"]})
            w.writerow(
                [
                    "frontend/src/" + f, routes_j, scenes_j, cats, exclusive,
                    "/".join(batches), note,
                ]
            )

    summary = {
        "measuredRoutes1440": len(routes_sorted),
        "groups": {k: len(v) for k, v in groups.items()},
        "groupRoutes": groups,
        "p0": 0,
        "notes": {
            "P0": "本扫描未见遮挡/错路由/越权/不可操作实测依据 ⇒ P0阻断=0",
            "历史48": "UI-01 §4 记 54 处 / 48 文件（原始逐页名单未入版本库，无法逐一对应）；本轮以 96dbb8e6 重建并浏览器实测",
        },
    }
    (EV / "03_classification.json").write_text(
        json.dumps({"summary": summary, "details": details}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(json.dumps(summary, ensure_ascii=False, indent=1))
    for cat in ("P1视觉", "仅缺证据", "待权限（阻塞）"):
        print(cat, groups[cat])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
