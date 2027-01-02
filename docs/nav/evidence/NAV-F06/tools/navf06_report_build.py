#!/usr/bin/env python3
"""NAV-F06 · 由探针结果生成导航矩阵 / 页面矩阵 / F06权限差异.filled.csv 副本。

输入（均位于 docs/nav/evidence/NAV-F06/）：
- nav-probe.json（API 探针：导航叶、旧接口、直接 API 状态、隐藏差集）
- ui-probe.json（真实浏览器：四身份+优先身份的页面入口/深链/API 响应）
- hidden-diff.json（设计 7 vs 存量 17 双向差集）
- docs/nav/ui/coverage.json（V 场景 ↔ 菜单码 ↔ 路径）
- docs/nav/menu-map.json（设计隐藏/退役/投影）

输出：
- nav-visibility-matrix.csv
- page-probe-matrix.csv
- api-probe-matrix.csv
- F06权限差异.filled.csv
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
REPO = Path(__file__).resolve().parents[5]
NAV = json.loads((HERE / "nav-probe.json").read_text(encoding="utf8"))
UI = json.loads((HERE / "ui-probe.json").read_text(encoding="utf8"))
HD = json.loads((HERE / "hidden-diff.json").read_text(encoding="utf8"))
COV = json.loads((REPO / "docs/nav/ui/coverage.json").read_text(encoding="utf8"))
MM = json.loads((REPO / "docs/nav/menu-map.json").read_text(encoding="utf8"))

ALL_IDENTITIES = list(NAV["identities"].keys())
CORE = ["navf06_admin", "navf06_biz", "navf06_tech", "navf06_none"]
EXTRA = ["navf06_dual", "navf06_po_chase", "navf06_po_design", "navf06_hidden_grant"]

vmap = {r["code"]: r for r in COV["rows"] if r["code"].startswith("item.")}
retired_map = {r["code"]: r for r in MM["retired"]}
design_set = set(HD["designHidden"])
stock_set = set(HD["effectiveHiddenItemCodesCanonical"])
retired_set = set(HD["retiredCodes"])

# 身份说明（与 env-snapshot.json 一致）
IDENT_DESC = {
    "navf06_admin": "全权 navf06_admin(admin)",
    "navf06_biz": "业务 navf06_biz(user;4 grant)",
    "navf06_tech": "技术 navf06_tech(user;7 grant)",
    "navf06_none": "无权 navf06_none(user;0 grant)",
    "navf06_dual": "双视角 navf06_dual(user;14 grant)",
    "navf06_po_chase": "仅催货 navf06_po_chase(user;1 grant)",
    "navf06_po_design": "仅设计 navf06_po_design(user;1 grant)",
    "navf06_hidden_grant": "隐藏直授 navf06_hidden_grant(user;21 grant)",
    "navf06_revoke": "撤权 navf06_revoke(user;3 grant)",
}


def nav_set(identity: str) -> set[str]:
    info = NAV["identities"].get(identity, {})
    if info.get("blocked"):
        return set()
    return set(info.get("codes") or []) | set(info.get("utilityCodes") or [])


NAV_SETS = {i: nav_set(i) for i in ALL_IDENTITIES}
UI_BY_IDENT = {k: {t["targetId"]: t for t in v.get("targets", [])} for k, v in UI["identities"].items()}


def target_probe(identity: str, vid: str) -> dict | None:
    return UI_BY_IDENT.get(identity, {}).get(vid)


def api_summary(res: dict | None) -> str:
    if not res:
        return "未探测"
    skip_prefixes = ("/auth", "/health", "/menu-config", "/branding", "/home/favorites")
    calls = [
        c
        for c in res.get("apiCalls", [])
        if not any(c["path"].startswith(p) for p in skip_prefixes)
    ]
    if not calls:
        return "无业务 API 调用"
    uniq = []
    for c in calls:
        s = f"{c['method']} {c['path']}→{c['status']}"
        if s not in uniq:
            uniq.append(s)
    return "; ".join(uniq[:4])


def deeplink_summary(res: dict | None) -> str:
    if not res:
        return "未探测"
    parts = []
    actual = res.get("actualPath")
    req = res.get("requestedPath")
    parts.append(f"直达 {actual}" if actual == req else f"重定向 {actual}")
    if res.get("centerEmpty"):
        parts.append("center-empty(暂无授权菜单)")
    f = res.get("flags", {})
    if f.get("denied"):
        parts.append("拒绝提示")
    if f.get("needAdmin"):
        parts.append("需要管理员权限")
    if f.get("requestFailed"):
        parts.append("请求失败")
    if f.get("notFound"):
        parts.append("404/不存在")
    if res.get("h1"):
        parts.append("h1=" + "/".join(res["h1"])[:60])
    if res.get("navActive"):
        parts.append("高亮=" + ",".join(res["navActive"]))
    else:
        parts.append("无高亮")
    if res.get("alerts"):
        parts.append("alert=" + res["alerts"][0][:60])
    return "；".join(parts)


def screenshot_of(identity: str, vid: str) -> str | None:
    res = target_probe(identity, vid)
    if res and res.get("screenshot"):
        return f"NAV-F06/{res['screenshot']}"
    return None


def auth_basis(code: str, identity: str) -> str:
    info = NAV["identities"][identity]
    if identity == "navf06_admin":
        return "admin 旁路（仍受 visible/开关约束；contract §5.1）"
    if identity == "navf06_hidden_grant":
        return "USER 直授全部 17 存量隐藏+3 退役+procurementBindings"
    codes = set()
    if identity == "navf06_biz":
        codes = {"item.businessObjects", "item.dataDomains", "item.kpiCatalog", "item.objectWorkbench"}
    elif identity == "navf06_tech":
        codes = {
            "item.localImport", "item.discoveryReview", "item.semanticRelease", "item.features",
            "item.entityMapping", "item.lineage", "item.dataQuality",
        }
    elif identity == "navf06_po_chase":
        codes = {"item.procurementChase"}
    elif identity == "navf06_po_design":
        codes = {"item.aiApplications"}
    if code in codes:
        return f"USER 直授 {code}（无角色/组织授权）"
    return "未授权（该身份无此码直授/角色/组织授权）"


CATEGORY = {}
for c in design_set & stock_set:
    CATEGORY[c] = "intersection"
for c in design_set - stock_set:
    CATEGORY[c] = "design_only"
for c in stock_set - design_set:
    CATEGORY[c] = "stock_only"
for c in retired_set:
    CATEGORY[c] = "retired"

# ---------- 1. nav-visibility-matrix.csv ----------
order_ids = CORE + EXTRA + ["navf06_revoke"]
with open(HERE / "nav-visibility-matrix.csv", "w", encoding="utf8", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        ["V场景", "菜单码", "名称", "路径", "设计隐藏", "存量隐藏", "分类", "admin导航", "biz导航", "tech导航", "none导航", "dual导航", "po_chase导航", "po_design导航", "hidden_grant导航"]
    )
    all_codes = sorted(set(vmap) | retired_set)
    for code in all_codes:
        v = vmap.get(code)
        ret = retired_map.get(code)
        vid = v["id"] if v else ""
        name = (v["name"] if v else None) or (ret.get("displayLabel") if ret else "")
        path = (v["path"] if v else None) or (ret.get("path") if ret else "")
        if code in CATEGORY:
            cat = CATEGORY[code]
        else:
            cat = "visible"
        row = [vid, code, name, path, "Y" if code in design_set or code in retired_set else "N", "Y" if code in stock_set or code in retired_set else "N", cat]
        for ident in order_ids[:8]:
            row.append("Y" if code in NAV_SETS.get(ident, set()) else "N")
        w.writerow(row)

# ---------- 2. page-probe-matrix.csv ----------
with open(HERE / "page-probe-matrix.csv", "w", encoding="utf8", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(
        ["身份", "角色说明", "V场景", "菜单码", "请求路径", "导航可见", "实际路径", "center-empty", "h1", "高亮", "flags", "业务API响应", "截图"]
    )
    for ident in CORE + EXTRA:
        for target in UI["identities"].get(ident, {}).get("targets", []):
            vid = target["targetId"]
            w.writerow(
                [
                    ident,
                    IDENT_DESC.get(ident, ident),
                    vid,
                    target.get("code", ""),
                    target.get("requestedPath", ""),
                    "Y" if target.get("code") in NAV_SETS.get(ident, set()) else "N",
                    target.get("actualPath", ""),
                    "Y" if target.get("centerEmpty") else "N",
                    "/".join(target.get("h1") or []),
                    ",".join(target.get("navActive") or []),
                    ";".join(k for k, v in (target.get("flags") or {}).items() if v),
                    api_summary(target),
                    target.get("screenshot") or "",
                ]
            )

# ---------- 3. api-probe-matrix.csv ----------
with open(HERE / "api-probe-matrix.csv", "w", encoding="utf8", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    keys = list(next(iter(NAV["apiProbes"].values())).keys())
    w.writerow(["身份", "角色说明"] + keys)
    for ident in ALL_IDENTITIES:
        row = [ident, IDENT_DESC.get(ident, ident)]
        for k in keys:
            cell = NAV["apiProbes"].get(ident, {}).get(k, {})
            row.append(f"{cell.get('status')} {cell.get('summary','')}".strip())
        w.writerow(row)

# ---------- 4. F06权限差异.filled.csv ----------
def expectation(code: str, cat: str, identity: str):
    info = NAV["identities"][identity]
    granted_biz = code in {"item.businessObjects", "item.dataDomains", "item.kpiCatalog", "item.objectWorkbench"} and identity == "navf06_biz"
    granted_tech = code in {"item.localImport", "item.discoveryReview", "item.semanticRelease", "item.features", "item.entityMapping", "item.lineage", "item.dataQuality"} and identity == "navf06_tech"
    if identity == "navf06_admin":
        base = "admin 旁路受 visible 约束："
        if cat == "intersection":
            return base + "隐藏不进导航；深链直达不高亮（预期）"
        if cat == "stock_only":
            return base + "存量可见但本码 visible=false：不进导航（按存量口径）"
        if cat == "design_only":
            return base + "存量 visible=true：进导航（V09 反向可见）"
        if cat == "retired":
            return base + "退役墓碑不进导航；前端无路由"
    if identity == "navf06_hidden_grant":
        if cat == "design_only":
            return "直授设计隐藏码但存量 visible=true ⇒ 应进导航（V09）"
        return "直授隐藏/退役码仍不进导航（隐藏优先于授权）"
    if identity in ("navf06_biz", "navf06_tech", "navf06_none"):
        if granted_biz or granted_tech:
            return "已授权：应进导航且页面可达"
        return "未授权：不进导航；深链应空态/拒绝；不泄漏数据"
    if code == "item.aiApplications" and identity == "navf06_po_design":
        return "直授设计叶：应进导航且设计面可达（实际 API 403 → 既有误拒缺口）"
    if code == "item.procurementChase" and identity == "navf06_po_chase":
        return "直授催货叶：应进导航且催货页可达（实际列表 API 403 → 既有误拒缺口）"
    return "待裁定"


def reason(code: str, cat: str, identity: str) -> str:
    if code == "item.aiApplications" and identity == "navf06_po_design":
        return "既有权限缺口（设计面 requireAdmin；C04 C5 / UI-V14.md:174）"
    if code == "item.procurementChase" and identity == "navf06_po_chase":
        return "既有权限闸门（催货 API requireAdmin；C07 / UI-V14.md:175）"
    if cat == "intersection":
        return "设计隐藏=存量 hidden（menu-map seed=visible=false；存量 visible=false）"
    if cat == "stock_only":
        return "存量口径差 DRIFT-Q4D02-02：设计 seed 可见、存量 visible=false"
    if cat == "design_only":
        return "存量口径差 DRIFT-Q4D02-02 反向：设计 seed 隐藏、存量 visible=true（V09）"
    if cat == "retired":
        return "退役墓碑（#343 已下线；保留行/授权；禁止 DELETE）"
    return "未授权 / 其他"


def adjudication(code: str, cat: str, identity: str) -> str:
    if code == "item.aiApplications" and identity == "navf06_po_design":
        return "待业务裁定（D09；缺陷已登记，本包不代签）"
    if code == "item.procurementChase" and identity == "navf06_po_chase":
        return "待业务裁定（D09；缺陷已登记，本包不代签）"
    if cat in ("stock_only", "design_only"):
        return "待业务裁定（D09；DRIFT-Q4D02-02，本包不代签）"
    if cat == "intersection":
        return "引用既有口径（menu-map hiddenSummary + D02，2026-12-31；无需新裁定）"
    if cat == "retired":
        return "引用既有决定（menu-map retired + D04 06 表 + UI-V14-FULLSITE，2027-01-01）"
    return "引用 contract.md §5.1（未授权空集，合法拒绝）"


def retest(code: str, cat: str, identity: str) -> str:
    if code in ("item.aiApplications", "item.procurementChase") and identity in ("navf06_po_design", "navf06_po_chase"):
        return "另包最小修复后按 F07 同版本复测（导航/页面/API 一致）"
    if cat in ("stock_only", "design_only"):
        return "D09 裁定后（口径统一或豁免）按 F07 同版本复测"
    if cat == "retired":
        return "F07 同版本复测：仍无路由/不进导航；墓碑与授权行保留"
    if cat == "intersection":
        return "F07 同版本复测：仍隐藏、不进导航"
    return "F07 同版本复测：未授权仍不进导航/不渲染"


rows = []
# 21 hidden/retired codes × 4 core identities
hidden_codes = sorted(design_set | stock_set | retired_set)
for code in hidden_codes:
    v = vmap.get(code)
    ret = retired_map.get(code)
    vid = v["id"] if v else ""
    name = (v["name"] if v else None) or (ret.get("displayLabel") if ret else "")
    cat = CATEGORY[code]
    for ident in CORE:
        res = target_probe(ident, vid) if vid else None
        in_nav = code in NAV_SETS.get(ident, set())
        shot = screenshot_of(ident, vid) if vid else None
        ev = [
            f"NAV-F06/nav-probe.json#identities.{ident}",
            f"NAV-F06/ui-probe.json#identities.{ident}.targets[{vid}]" if vid else "",
            f"NAV-F06/hidden-diff.csv#{code}",
        ]
        if shot:
            ev.append(shot)
        rows.append(
            [
                code + (f" ({vid})" if vid else ""),
                "hidden" if (code in design_set or code in retired_set) else "visible",
                "hidden" if (code in stock_set or code in retired_set) else "visible",
                IDENT_DESC.get(ident, ident),
                api_summary(res),
                ("导航可见" if in_nav else "不在导航（无入口）"),
                deeplink_summary(res),
                auth_basis(code, ident),
                expectation(code, cat, ident),
                reason(code, cat, ident),
                adjudication(code, cat, ident),
                retest(code, cat, ident),
                " ; ".join(x for x in ev if x),
            ]
        )
# V03 / V07 defect codes × core + authorized identities
for code, vid, auth_ident in [("item.aiApplications", "V03", "navf06_po_design"), ("item.procurementChase", "V07", "navf06_po_chase")]:
    v = vmap[code]
    for ident in CORE + [auth_ident]:
        res = target_probe(ident, vid)
        in_nav = code in NAV_SETS.get(ident, set())
        shot = screenshot_of(ident, vid)
        ev = [
            f"NAV-F06/nav-probe.json#identities.{ident}",
            f"NAV-F06/ui-probe.json#identities.{ident}.targets[{vid}]",
            f"NAV-F06/api-probe-matrix.csv#{ident}",
        ]
        if shot:
            ev.append(shot)
        rows.append(
            [
                f"{code} ({vid})",
                "visible",
                "visible",
                IDENT_DESC.get(ident, ident),
                api_summary(res),
                "导航可见" if in_nav else "不在导航（无入口）",
                deeplink_summary(res),
                auth_basis(code, ident),
                expectation(code, "defect", ident),
                reason(code, "defect", ident),
                adjudication(code, "defect", ident),
                retest(code, "defect", ident),
                " ; ".join(x for x in ev if x),
            ]
        )
# V09 × hidden_grant
res = target_probe("navf06_hidden_grant", "V09")
rows.append(
    [
        "item.procurementBindings (V09)",
        "hidden",
        "visible",
        IDENT_DESC["navf06_hidden_grant"],
        api_summary(res),
        "导航可见" if "item.procurementBindings" in NAV_SETS["navf06_hidden_grant"] else "不在导航",
        deeplink_summary(res),
        auth_basis("item.procurementBindings", "navf06_hidden_grant"),
        expectation("item.procurementBindings", "design_only", "navf06_hidden_grant"),
        reason("item.procurementBindings", "design_only", "navf06_hidden_grant"),
        adjudication("item.procurementBindings", "design_only", "navf06_hidden_grant"),
        retest("item.procurementBindings", "design_only", "navf06_hidden_grant"),
        "NAV-F06/nav-probe.json#identities.navf06_hidden_grant ; NAV-F06/ui-probe.json#identities.navf06_hidden_grant.targets[V09] ; "
        + (screenshot_of("navf06_hidden_grant", "V09") or ""),
    ]
)

header = ["菜单码", "设计值", "存量值", "角色", "接口叶", "页面入口", "深链响应", "授权依据", "预期", "原因", "裁定人及时间", "复测", "证据"]
with open(HERE / "F06权限差异.filled.csv", "w", encoding="utf8", newline="") as f:
    w = csv.writer(f, lineterminator="\n")
    w.writerow(header)
    w.writerows(rows)

print(
    json.dumps(
        {
            "navMatrixRows": len(ALL_IDENTITIES),
            "pageMatrixRows": sum(len(v.get("targets", [])) for v in UI["identities"].values()),
            "filledRows": len(rows),
            "screenshots": len(UI.get("screenshots", [])),
        },
        ensure_ascii=False,
    )
)