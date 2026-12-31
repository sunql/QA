#!/usr/bin/env python3
"""Q4-D02 只读路由基线复核工具（自建，替代已失效的 docs/nav/tools/verify_nav_baseline.py）。

背景
----
`docs/nav/tools/verify_nav_baseline.py`（NAV-01 基线校验工具）在 HEAD **exit 1**
（KeyError 'SECTIONS'）：`bb657e10`（#349 NAV-07，2026-12-28）把
`backend/scripts/seed_menu_config.py` 的 `SECTIONS` 改名为 `LEGACY_SECTIONS`
并新增 `CENTERS` / `GROUPS`（由 `backend/app/nav/nav_config_v1.json` 派生），
该工具未同步 ⇒ 自 2026-12-28 起该「基线校验记录」已不可复现。
本工具以**只读、无第三方依赖**（纯标准库）方式复核同一批基线断言。

覆盖断言
--------
1. `docs/nav/menu-map.json` 结构：68 唯一码 / 7 中心 / 34 分组 / 3 投影 / 3 退役 / 7 基线有效隐藏。
2. `backend/app/nav/nav_config_v1.json`（版本化配置 SSOT）leaves=68 与 menu-map 逐码逐路径一致。
3. `backend/scripts/seed_menu_config.py`（新装库种子）ITEMS=65 基础叶，码/路径与 nav_config 一致。
4. 两个可选灰度 seed 脚本共 3 码，码/路径与 nav_config 一致；65 + 3 = 68。
5. 实际前端路由（`frontend/src/App.tsx`）覆盖 menu-map 全部 68 条路径；退役 3 条仍未回到前端。
6. 03 表：76 场景 = 68 菜单码行 + 8 上下文行；68 码与 menu-map 一致、路径零差异。
7. `docs/nav/evidence/UI-V15.md` §5 判定表：68 行 = 67 PASS + 1「用户决定不修」。

用法
----
    python3 -I tools/check_nav_baseline_q4d02.py [--repo-root <path>] [--matrix <csv>]

退出码
------
    0 = 全部断言通过；1 = 有断言失败；2 = 环境/输入缺失。

约束
----
* **只读**：仅读文件、仅跑 `git show`；不写库、不改仓、不装依赖。
* 不含任何凭据；不打印口令/密钥。
"""

from __future__ import annotations

import argparse
import ast
import csv
import json
import re
import subprocess
import sys
from pathlib import Path

BASELINE_SHA = "b63c7a93ec13d42e19a763e635ea518b5863f409"
MENU_CODE_COUNT = 68
BASE_ITEM_COUNT = 65
OPTIONAL_ITEM_COUNT = 3
HIDDEN_COUNT = 7
SCENARIO_ROWS = 76
CONTEXT_ROWS = 8

FAILURES: list[str] = []


def check(condition: bool, message: str) -> bool:
    print(f"{'OK  ' if condition else 'FAIL'} {message}")
    if not condition:
        FAILURES.append(message)
    return condition


def git_show(repo: Path, rev: str, path: str) -> str:
    return subprocess.run(
        ["git", "-C", str(repo), "show", f"{rev}:{path}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout


def seed_items(repo: Path) -> list[dict]:
    """静态取 `seed_menu_config.py` 的基础叶字面量（不导入 ⇒ 无副作用、无依赖）。

    NAV-07（#349）后 `ITEMS` 是由 `LEGACY_ITEMS` 派生的列表推导
    （只把 `parent` 换成目标分组、另存 `legacy_parent`）⇒ 取 `LEGACY_ITEMS` 字面量，
    其 `code`/`path`/`visible` 与 `ITEMS` 逐项相同。
    """
    tree = ast.parse((repo / "backend/scripts/seed_menu_config.py").read_text(encoding="utf-8"))
    for wanted in ("LEGACY_ITEMS", "ITEMS"):
        for node in tree.body:
            name = None
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                name = node.target.id
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                name = node.targets[0].id
            if name == wanted:
                try:
                    value = ast.literal_eval(node.value)
                except ValueError:
                    continue  # ITEMS 现为列表推导 ⇒ 落到 LEGACY_ITEMS
                if isinstance(value, list):
                    return value
    raise RuntimeError("seed_menu_config.py 未找到基础叶字面量")


def optional_items(repo: Path) -> list[dict]:
    """从两个可选灰度 seed 脚本静态取 ITEMS 字面量。"""
    out: list[dict] = []
    for rel in (
        "backend/scripts/seed_ai_applications_menu.py",
        "backend/scripts/seed_agent_orchestration_menu.py",
    ):
        tree = ast.parse((repo / rel).read_text(encoding="utf-8"))
        for node in tree.body:
            target = None
            if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                target = node.target.id
            elif isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                target = node.targets[0].id
            if target == "ITEMS":
                out.extend(ast.literal_eval(node.value))
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", default=str(Path(__file__).resolve().parents[4]))
    parser.add_argument("--matrix", default="", help="03_七中心路由与验收矩阵.csv 路径（可选）")
    args = parser.parse_args()
    repo = Path(args.repo_root).resolve()

    menu_map_path = repo / "docs/nav/menu-map.json"
    nav_cfg_path = repo / "backend/app/nav/nav_config_v1.json"
    for p in (menu_map_path, nav_cfg_path):
        if not p.exists():
            print(f"FAIL 找不到 {p}")
            return 2

    menu_map = json.loads(menu_map_path.read_text(encoding="utf-8"))
    nav_cfg = json.loads(nav_cfg_path.read_text(encoding="utf-8"))

    # ---------- 1. menu-map.json 结构 ----------
    items = menu_map["items"]
    codes = {i["code"] for i in items}
    mm_path = {i["code"]: i["path"] for i in items}
    check(len(items) == MENU_CODE_COUNT, f"menu-map items = {MENU_CODE_COUNT}（实测 {len(items)}）")
    check(len(codes) == MENU_CODE_COUNT, f"menu-map 唯一码 = {MENU_CODE_COUNT}（实测 {len(codes)}）")
    check(len(set(mm_path.values())) == MENU_CODE_COUNT, "menu-map 路径无重复")
    check(len(menu_map["centers"]) == 7, f"menu-map 中心 = 7（实测 {len(menu_map['centers'])}）")
    check(len(menu_map["groups"]) == 34, f"menu-map 分组 = 34（实测 {len(menu_map['groups'])}）")
    check(len(menu_map["projections"]) == 3, f"menu-map 投影 = 3（实测 {len(menu_map['projections'])}）")
    check(len(menu_map["retired"]) == 3, f"menu-map 退役 = 3（实测 {len(menu_map['retired'])}）")
    check(
        len(menu_map["hiddenSummary"]["baselineEffectiveHidden"]) == HIDDEN_COUNT,
        f"menu-map 基线有效隐藏 = {HIDDEN_COUNT}（实测 {len(menu_map['hiddenSummary']['baselineEffectiveHidden'])}）",
    )

    # ---------- 2. nav_config_v1.json（版本化配置 SSOT） ----------
    check(len(nav_cfg["centers"]) == 7, f"nav_config 中心 = 7（实测 {len(nav_cfg['centers'])}）")
    check(len(nav_cfg["groups"]) == 34, f"nav_config 分组 = 34（实测 {len(nav_cfg['groups'])}）")
    check(len(nav_cfg["leaves"]) == MENU_CODE_COUNT, f"nav_config leaves = 68（实测 {len(nav_cfg['leaves'])}）")
    check(set(nav_cfg["leaves"]) == codes, f"nav_config leaves 与 menu-map 码集一致（差集 {sorted(set(nav_cfg['leaves']) ^ codes)}）")

    # ---------- 3. 现役新装库种子 ----------
    base = seed_items(repo)
    base_codes = {i["code"] for i in base}
    base_hidden = sorted(i["code"] for i in base if i.get("visible", True) is False)
    check(len(base) == BASE_ITEM_COUNT, f"新装库 seed 基础叶 = {BASE_ITEM_COUNT}（实测 {len(base)}）")
    check(
        base_hidden == sorted(menu_map["hiddenSummary"]["baselineEffectiveHidden"]),
        f"seed 自隐藏与 menu-map 基线隐藏一致（实测 {len(base_hidden)} 条：{base_hidden}）",
    )
    check(base_codes <= codes, f"seed 基础叶码均在 menu-map 内（差集 {sorted(base_codes - codes)}）")
    seed_path = {i["code"]: i.get("path") for i in base}
    drift = [(c, seed_path.get(c), mm_path.get(c)) for c in sorted(base_codes) if seed_path.get(c) != mm_path.get(c)]
    check(not drift, f"seed 基础叶路径与 menu-map 一致（差集 {drift}）")

    optional = optional_items(repo)
    opt_codes = {i["code"] for i in optional}
    opt_path = {i["code"]: i.get("path") for i in optional}
    check(len(optional) == OPTIONAL_ITEM_COUNT, f"可选灰度叶 = {OPTIONAL_ITEM_COUNT}（实测 {len(optional)}：{sorted(opt_codes)}）")
    check(base_codes | opt_codes == codes, f"seed 65 + 可选 3 = menu-map 68（差集 {sorted((base_codes | opt_codes) ^ codes)}）")
    opt_drift = [(c, opt_path.get(c), mm_path.get(c)) for c in sorted(opt_codes) if opt_path.get(c) != mm_path.get(c)]
    check(not opt_drift, f"可选灰度叶路径与 menu-map 一致（差集 {opt_drift}）")

    # ---------- 4. 实际前端路由覆盖 ----------
    app_routes: set[str] = set()
    for rev in (BASELINE_SHA, "HEAD"):
        try:
            src = git_show(repo, rev, "frontend/src/App.tsx")
        except subprocess.CalledProcessError:
            continue
        for p in re.findall(r'<Route[^>]*path="([^"]+)"', src):
            app_routes.add(p if p.startswith("/") else "/" + p)
    mm_paths = set(mm_path.values())
    uncovered = sorted(mm_paths - app_routes)
    check(not uncovered, f"menu-map 68 条路径在 App.tsx 全部命中（未命中 {uncovered}）")
    retired_paths = {"/supplier-360", "/supplier-risk", "/reports"}
    check(not (retired_paths & app_routes), f"退役 3 条路由未回到前端（命中 {sorted(retired_paths & app_routes)}）")
    print(f"INFO App.tsx 无菜单码的额外路由 = {sorted(app_routes - mm_paths)}")

    # ---------- 5. 03 表 76 场景 ----------
    if args.matrix:
        rows = list(csv.DictReader(open(args.matrix, encoding="utf-8-sig")))
        check(len(rows) == SCENARIO_ROWS, f"03 表场景行 = {SCENARIO_ROWS}（实测 {len(rows)}）")
        item_rows = [r for r in rows if r["菜单码或上下文"].startswith("item.")]
        ctx_rows = [r for r in rows if not r["菜单码或上下文"].startswith("item.")]
        check(len(item_rows) == MENU_CODE_COUNT, f"03 表菜单码行 = 68（实测 {len(item_rows)}）")
        check(len(ctx_rows) == CONTEXT_ROWS, f"03 表上下文行 = 8（实测 {len(ctx_rows)}）")
        csv_codes = {r["菜单码或上下文"] for r in item_rows}
        check(csv_codes == codes, f"03 表 68 码与 menu-map 一致（差集 {sorted(csv_codes ^ codes)}）")
        bad = [(r["菜单码或上下文"], r["路径"], mm_path.get(r["菜单码或上下文"])) for r in item_rows if r["路径"] != mm_path.get(r["菜单码或上下文"])]
        check(not bad, f"03 表路径与 menu-map 一致（差集 {bad}）")
        hidden_flagged = sorted(r["菜单码或上下文"] for r in rows if r["静态隐藏"].strip().lower() == "true")
        check(
            hidden_flagged == sorted(menu_map["hiddenSummary"]["baselineEffectiveHidden"]),
            f"03 表「静态隐藏」= 基线 7 码（实测 {len(hidden_flagged)}）",
        )

    # ---------- 6. UI-V15.md 判定表 ----------
    v15 = (repo / "docs/nav/evidence/UI-V15.md").read_text(encoding="utf-8")
    section = None
    rows: list[tuple[str, str, str]] = []
    for line in v15.split("\n"):
        m = re.match(r"### (5\.\d)", line)
        if m:
            section = m.group(1)
            continue
        if re.match(r"### (6|7)\b", line):
            section = None
        if section and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells and re.match(r"^(\d+|C01-[a-g]|13-[abc])$", cells[0]):
                rows.append((section, cells[0], cells[-1]))
    passed = [r for r in rows if "PASS" in r[2]]
    notfix = [r for r in rows if "PASS" not in r[2] and "不修" in r[2]]
    check(len(rows) == 68, f"UI-V15 §5 判定行 = 68（实测 {len(rows)}）")
    check(len(passed) == 67, f"UI-V15 PASS = 67（实测 {len(passed)}）")
    check(len(notfix) == 1, f"UI-V15 用户决定不修 = 1（实测 {len(notfix)}）")

    print()
    if FAILURES:
        print(f"FAILED ({len(FAILURES)}):")
        for f in FAILURES:
            print(f"  - {f}")
        return 1
    print("ALL CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
