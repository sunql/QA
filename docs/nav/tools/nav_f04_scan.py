#!/usr/bin/env python3
"""NAV-F04 · 只读静态扫描：路由全集 / 组件 / 标题来源 / padding 候选。

只读 `frontend/src/App.tsx`、`frontend/src/pages/**`、`docs/nav/menu-map.json`，
不写产品文件、不连数据库、不修改任何历史证据。

输出（默认写到 docs/nav/evidence/NAV-F04/）：
  - 01_routes_scan.json  逐路由结构化结果（组件、标题来源候选、padding 候选、菜单码）
  - 01_routes_scan.csv   逐路由摘要（供人工复核/台账填报）
  - 01_page_files_padding.csv  页面文件级「外层 padding 候选」扫描（对照历史 48 计数）
"""
from __future__ import annotations

import argparse
import csv
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
FRONTEND_SRC = ROOT / "frontend" / "src"
APP_TSX = FRONTEND_SRC / "App.tsx"
MENU_MAP = ROOT / "docs" / "nav" / "menu-map.json"

ROUTE_RE = re.compile(r'<Route\b[^>]*?path="([^"]+)"[^>]*?element=\{([\s\S]*?)\}\s*/>')
IMPORT_DEFAULT_RE = re.compile(r'^import\s+([A-Za-z0-9_]+)\s+from\s+"(\.[^"]+)"', re.M)
IMPORT_NAMED_RE = re.compile(r'^import\s+\{([^}]+)\}\s+from\s+"(\.[^"]+)"', re.M)

PADDING_RE = re.compile(r'\bpadding(?:Top|Right|Bottom|Left|Inline|Block)?\s*[:=]\s*([^,;}\n]+)')
H1_RE = re.compile(r"<h1\b")
H2_RE = re.compile(r"<h2\b")
H3_RE = re.compile(r"<h3\b")
TITLE_RE = re.compile(r"<Title\b[^>]*level=\{\s*(\d)|<Typography\.Title\b|<Card\b[^>]*\btitle=")
PAGE_HEADER_USE_RE = re.compile(r"<PageHeader\b")
PAGE_HEADER_IMPORT_RE = re.compile(r"import\s+PageHeader\s+from\s+[\"'][^\"']*PageHeader[\"']")
LOCAL_IMPORT_RE = re.compile(r'^import\s+(?:([A-Za-z0-9_]+)\s*,?\s*)?(?:\{([^}]+)\})?\s*from\s+"(\.[^"]+)"', re.M)

# 静态别名/重定向（App.tsx 的 <Navigate> 与已知入口根）
REDIRECT_NOTES = {
    "data-quality/generate": "重定向 → /data-quality?tab=generate（组件 = DataQualityPage）",
    "data-quality/reports": "重定向 → /data-quality?tab=reports（组件 = DataQualityPage）",
    "procurement": "根入口重定向（默认 /procurement/copilot；仅催货权限 → /procurement/chase）",
}


def resolve_tsx(base: Path) -> Path | None:
    for cand in (base.with_suffix(".tsx"), base.with_suffix(".ts"), base / "index.tsx"):
        if cand.exists():
            return cand
    return None


def parse_imports(text: str) -> dict[str, Path]:
    imports: dict[str, Path] = {}
    for name, spec in IMPORT_DEFAULT_RE.findall(text):
        p = resolve_tsx((APP_TSX.parent / spec).resolve())
        if p:
            imports[name] = p
    for names, spec in IMPORT_NAMED_RE.findall(text):
        p = resolve_tsx((APP_TSX.parent / spec).resolve())
        if p:
            for n in names.split(","):
                n = n.strip().split(" as ")[-1].strip()
                if n:
                    imports[n] = p
    return imports


def local_children_using_page_header(page_file: Path) -> list[str]:
    """页面同目录/子目录本地导入组件中，直接使用 PageHeader 的文件（仅一层）。"""
    try:
        text = page_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    hits: list[str] = []
    for m in LOCAL_IMPORT_RE.finditer(text):
        spec = m.group(3)
        if not spec.startswith("."):
            continue
        target = resolve_tsx((page_file.parent / spec).resolve())
        if not target or target == page_file:
            continue
        try:
            child = target.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if PAGE_HEADER_IMPORT_RE.search(child) and PAGE_HEADER_USE_RE.search(child):
            rel = target.relative_to(FRONTEND_SRC)
            if str(rel) not in hits:
                hits.append(str(rel))
    return hits


def scan_page_file(page_file: Path) -> dict:
    text = page_file.read_text(encoding="utf-8", errors="replace")
    lines = text.splitlines()
    padding_hits = []
    for i, line in enumerate(lines, 1):
        for m in PADDING_RE.finditer(line):
            expr = m.group(1).strip().strip('"\'`')
            if not re.search(r"\d", expr):
                continue
            padding_hits.append({"line": i, "expr": expr, "code": line.strip()[:160]})
    # 外层 padding 候选：根返回 JSX 附近的 `style={{ padding: N }}` / `padding: "Npx"`
    root_padding = []
    for h in padding_hits:
        expr = h["expr"]
        if re.fullmatch(r"(16|24|8|12)\s*(px)?", expr) or re.match(r"\"?(16|24)(px)?( \d+px)?\"?$", expr):
            root_padding.append(h)
    uses_pager_header = bool(
        PAGE_HEADER_IMPORT_RE.search(text) and PAGE_HEADER_USE_RE.search(text)
    )
    child_headers = [] if uses_pager_header else local_children_using_page_header(page_file)
    title_sources = {
        "pageHeader": uses_pager_header,
        "childPageHeader": child_headers,
        "h1": len(H1_RE.findall(text)),
        "h2": len(H2_RE.findall(text)),
        "h3": len(H3_RE.findall(text)),
        "TitleLevel": [int(x) for x in re.findall(r"<Title\b[^>]*level=\{\s*(\d)", text)],
        "typographyTitle": len(re.findall(r"<Typography\.Title\b", text)),
        "cardTitle": len(re.findall(r"<Card\b[^>]*\btitle=", text)),
    }
    return {
        "file": str(page_file.relative_to(FRONTEND_SRC)),
        "hasPageHeader": uses_pager_header,
        "childPageHeaderFiles": child_headers,
        "titleSources": title_sources,
        "paddingHits": padding_hits,
        "rootPaddingCandidates": root_padding,
    }


def load_menu_map() -> tuple[dict[str, dict], dict[str, dict]]:
    data = json.loads(MENU_MAP.read_text(encoding="utf-8"))
    by_path: dict[str, dict] = {}
    by_code: dict[str, dict] = {}
    for item in data.get("items", []):
        path = (item.get("path") or "").lstrip("/")
        by_path[path] = item
        by_code[item["code"]] = item
    for p in data.get("projections", []):
        path = (p.get("path") or "").lstrip("/")
        if path and path not in by_path:
            by_path[path] = {
                "code": p.get("aliasOf") or p.get("code"),
                "displayLabel": p.get("displayLabel"),
                "hidden": False,
                "targetCenter": p.get("targetCenter"),
                "placement": p.get("placement"),
                "perspective": p.get("perspective"),
                "projection": True,
            }
    return by_path, by_code


def title_source_candidate(info: dict) -> str:
    """标题来源候选（静态）：page-header / page-header-child / h1 / h2 / Title(level) / card-title / none。"""
    ts = info.get("titleSources") or {}
    if info.get("hasPageHeader"):
        return "page-header"
    if info.get("childPageHeaderFiles"):
        return "page-header-child"
    if ts.get("h1"):
        return "h1"
    if ts.get("h2"):
        return "h2"
    if ts.get("TitleLevel"):
        return "Title(level=" + ",".join(str(x) for x in ts["TitleLevel"]) + ")"
    if ts.get("typographyTitle"):
        return "Typography.Title"
    if ts.get("cardTitle"):
        return "card-title"
    return "none"


def scan_routes() -> tuple[list[dict], dict[str, dict]]:
    text = APP_TSX.read_text(encoding="utf-8")
    imports = parse_imports(text)
    by_path, _ = load_menu_map()
    rows: list[dict] = []
    file_cache: dict[str, dict] = {}
    for m in ROUTE_RE.finditer(text):
        path, element = m.group(1), m.group(2).strip()
        if path == "*":
            continue
        comp_match = re.match(r"<(\w+)\b", element)
        comp = comp_match.group(1) if comp_match else None
        is_redirect = element.startswith("<Navigate")
        target_file = imports.get(comp) if comp else None
        menu = by_path.get(path, {})
        # 特殊接线组件：解析到实际页面
        resolved_note = ""
        if comp == "ApplicationsRouteElement":
            target_file = FRONTEND_SRC / "components" / "applications" / "ApplicationDirectoryPage.tsx"
            resolved_note = "接线组件 → ApplicationDirectoryPage"
        elif comp == "ProcurementRootRouteElement":
            resolved_note = "接线组件 → ProcurementWorkspaceRedirect"
        elif comp == "ProcurementRouteLayout":
            resolved_note = "布局路由 → ProcurementWorkspaceLayout（无独立页面）"
        file_info: dict | None = None
        if target_file and target_file.exists():
            key = str(target_file)
            if key not in file_cache:
                file_cache[key] = scan_page_file(target_file)
            file_info = file_cache[key]
        rows.append(
            {
                "route": "/" + path.lstrip("/"),
                "kind": (
                    "redirect" if is_redirect else (
                        "alias-redirect" if path in REDIRECT_NOTES else (
                            "layout" if comp == "ProcurementRouteLayout" else "page"
                        )
                    )
                ),
                "component": comp,
                "componentFile": (
                    str(target_file.relative_to(FRONTEND_SRC)) if target_file and target_file.exists() else None
                ),
                "resolvedNote": resolved_note or REDIRECT_NOTES.get(path, ""),
                "menuCode": menu.get("code"),
                "menuLabel": menu.get("displayLabel"),
                "menuHidden": menu.get("hidden"),
                "center": menu.get("targetCenter"),
                "perspective": menu.get("perspective"),
                "staticScan": file_info,
                "titleSourceCandidate": (title_source_candidate(file_info) if file_info else ("redirect" if is_redirect else None)),
            }
        )
    return rows, file_cache


def scan_all_page_files() -> list[dict]:
    """frontend/src/pages 顶层页面组件（*.tsx，排除 __tests__ 与子目录组件）逐文件扫描。"""
    out = []
    pages_dir = FRONTEND_SRC / "pages"
    for f in sorted(pages_dir.glob("*.tsx")):
        info = scan_page_file(f)
        out.append(info)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "docs" / "nav" / "evidence" / "NAV-F04"))
    args = ap.parse_args()
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)

    routes, _ = scan_routes()
    page_files = scan_all_page_files()

    (out_dir / "01_routes_scan.json").write_text(
        json.dumps({"routes": routes, "pageFiles": page_files}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    with (out_dir / "01_routes_scan.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "路由", "类型", "组件", "组件文件", "菜单码", "菜单名", "存量隐藏", "中心",
                "PageHeader", "h1", "h2", "h3", "TitleLevel", "外层padding候选",
                "padding候选数", "备注",
            ]
        )
        for r in routes:
            info = r["staticScan"] or {}
            ts = info.get("titleSources") or {}
            root_pad = info.get("rootPaddingCandidates") or []
            w.writerow(
                [
                    r["route"], r["kind"], r["component"], r["componentFile"] or "",
                    r["menuCode"] or "", r["menuLabel"] or "",
                    "" if r["menuHidden"] is None else str(r["menuHidden"]).lower(),
                    r["center"] or "",
                    "yes" if info.get("hasPageHeader") else "no",
                    ts.get("h1", ""), ts.get("h2", ""), ts.get("h3", ""),
                    ",".join(str(x) for x in ts.get("TitleLevel", [])),
                    ";".join(f"L{h['line']}:{h['expr']}" for h in root_pad),
                    len(info.get("paddingHits") or []),
                    r["resolvedNote"],
                ]
            )

    with (out_dir / "01_page_files_padding.csv").open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(
            [
                "文件", "PageHeader", "本地子组件PageHeader", "h1", "h2", "h3", "TitleLevel",
                "外层padding候选数", "外层padding候选", "全部padding命中数",
            ]
        )
        for info in page_files:
            ts = info["titleSources"]
            root_pad = info["rootPaddingCandidates"]
            w.writerow(
                [
                    info["file"], "yes" if info["hasPageHeader"] else "no",
                    ";".join(info["childPageHeaderFiles"]),
                    ts["h1"], ts["h2"], ts["h3"],
                    ",".join(str(x) for x in ts["TitleLevel"]),
                    len(root_pad),
                    ";".join(f"L{h['line']}:{h['expr']}" for h in root_pad),
                    len(info["paddingHits"]),
                ]
            )

    page_routes = [r for r in routes if r["kind"] == "page"]
    print(
        json.dumps(
            {
                "routes": len(routes),
                "pageRoutes": len(page_routes),
                "uniqueComponentFiles": len({r["componentFile"] for r in page_routes if r["componentFile"]}),
                "pageFilesScanned": len(page_files),
                "pageFilesWithOuterPaddingCandidate": sum(1 for p in page_files if p["rootPaddingCandidates"]),
                "pageFilesWithoutPageHeader": sum(1 for p in page_files if not p["hasPageHeader"]),
                "out": str(out_dir),
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
