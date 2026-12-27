#!/usr/bin/env python3
"""NAV-01 只读基线核对工具。

只读解析 seed 脚本 / 候选 map / menu-map.json / fixtures，不连接数据库、
不写任何业务文件。用于复核 NAV-01 证据中的数字（NAV-02/07 可复用）。

用法（仓库根或 worktree 根）：
    python3 -I docs/nav/tools/verify_nav_baseline.py
退出码：0 = 全部断言通过；1 = 有不一致。
"""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
CANDIDATE = (
    ROOT.parent.parent
    / "docs"
    / "1227"
    / "QA_Harness_NAV-01-NAV-08_V1.0"
    / "参考"
    / "menu-map.candidate.json"
)


def parseSeed(path: Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            name, val = node.targets[0].id, node.value
        elif (
            isinstance(node, ast.AnnAssign)
            and isinstance(node.target, ast.Name)
            and node.value is not None
        ):
            name, val = node.target.id, node.value
        else:
            continue
        try:
            out[name] = ast.literal_eval(val)
        except Exception:
            pass
    return out


def check(condition: bool, message: str, failures: list[str]) -> None:
    if condition:
        print(f"OK   {message}")
    else:
        print(f"FAIL {message}")
        failures.append(message)


def main() -> int:
    failures: list[str] = []
    s = parseSeed(ROOT / "backend/scripts/seed_menu_config.py")
    ai = parseSeed(ROOT / "backend/scripts/seed_ai_applications_menu.py")
    orq = parseSeed(ROOT / "backend/scripts/seed_agent_orchestration_menu.py")
    sections = s["SECTIONS"]
    baseItems = s["ITEMS"]
    optional = ai["ITEMS"] + orq["ITEMS"]
    allItems = {it["code"]: dict(it, source="base") for it in baseItems}
    for it in ai["ITEMS"]:
        allItems[it["code"]] = dict(it, parent=ai["SECTION_CODE"], source="optional")
    for it in orq["ITEMS"]:
        allItems[it["code"]] = dict(it, parent=orq["SECTION_CODE"], source="optional")

    print(f"seed sections={len(sections)} baseItems={len(baseItems)} optional={len(optional)} uniqueItemCodes={len(allItems)}")
    check(len(sections) == 12, "seed 一级类 = 12", failures)
    check(len(baseItems) == 65, "seed 基础叶 = 65", failures)
    check(len(optional) == 3, "可选灰度叶 = 3", failures)
    check(len(allItems) == 68, "唯一 item code = 68 (65+3)", failures)
    check(len({it["code"] for it in baseItems + optional}) == 68, "item code 无重复", failures)
    check(len({it["path"] for it in allItems.values()}) == 68, "item path 无重复", failures)
    sectionCodes = {x["code"] for x in sections}
    check(all(it["parent"] in sectionCodes for it in allItems.values()), "所有叶 parent 均存在", failures)

    hiddenSelf = sorted(c for c, it in allItems.items() if it.get("visible", True) is False)
    hiddenAnc = sorted(
        c
        for c, it in allItems.items()
        if not next(x for x in sections if x["code"] == it["parent"]).get("visible", True)
    )
    hiddenEff = sorted(set(hiddenSelf) | set(hiddenAnc))
    print(f"hidden self={len(hiddenSelf)} ancestor={len(hiddenAnc)} effective={len(hiddenEff)} codes={hiddenEff}")
    check(len(hiddenEff) == 7, "有效隐藏（自身+祖先）= 7（b63c7a93 基线）", failures)
    check(len(hiddenAnc) == 0, "祖先隐藏 = 0（b63c7a93 基线）", failures)

    menuMap = json.loads((ROOT / "docs/nav/menu-map.json").read_text(encoding="utf-8"))
    mapItems = {x["code"]: x for x in menuMap["items"]}
    check(len(menuMap["items"]) == 68, "menu-map items = 68", failures)
    check(set(mapItems) == set(allItems), "menu-map 叶集合 = seed 68 码", failures)
    check(len(menuMap["centers"]) == 7, "menu-map 七大中心 = 7", failures)
    check(len(menuMap["retired"]) == 3, "menu-map 退役码 = 3", failures)
    check(all(x["code"] in allItems for x in menuMap["projections"]), "projections 全部回指现有主码", failures)
    check(all(x.get("canonical") is True for x in menuMap["items"]), "items 均为 canonical 主节点", failures)
    check(
        sorted(x["code"] for x in menuMap["items"] if x["hidden"]) == hiddenEff,
        "menu-map hidden 与 seed 重算一致",
        failures,
    )
    check(
        all(x["aliasOf"] == x["code"] and x["canonical"] is False for x in menuMap["projections"]),
        "projections 标注 aliasOf 且 non-canonical",
        failures,
    )
    check(
        all(x["disposition"] == "下线" for x in menuMap["retired"]),
        "retired 3 条 disposition=下线",
        failures,
    )
    check("item.aiapplication" in {c["code"] for c in menuMap["conflicts"]["customItems"]}, "自定义 item.aiapplication 已单列", failures)

    if CANDIDATE.exists():
        cand = json.loads(CANDIDATE.read_text(encoding="utf-8"))
        cc = {x["code"]: x for x in cand}
        missing = sorted(set(cc) - set(allItems))
        extra = sorted(set(allItems) - set(cc))
        print(f"candidate entries={len(cand)} notInSeed={missing} seedNotInCandidate={extra}")
        check(missing == ["item.reports", "item.supplier360", "item.supplierRisk"], "候选差异仅 3 条已下线码", failures)
        check(extra == [], "seed 无候选缺失码", failures)
    else:
        print(f"SKIP 候选 map 不存在: {CANDIDATE}")

    fixDir = ROOT / "docs/nav/fixtures"
    for p in sorted(fixDir.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        check(d.get("_synthetic") is True, f"fixture synthetic 标记 {p.name}", failures)
        check(d.get("version") == "nav-v1", f"fixture version {p.name}", failures)
    for p in sorted((fixDir / "abnormal").glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        check(d.get("_synthetic") is True, f"abnormal synthetic 标记 {p.name}", failures)
        check(bool(d.get("expected", {}).get("warnings")) or p.stem == "hidden-ancestor", f"abnormal warnings {p.name}", failures)

    if failures:
        print(f"\nFAILED {len(failures)} check(s)")
        return 1
    print("\nALL BASELINE CHECKS PASSED")
    return 0


if __name__ == "__main__":
    sys.exit(main())
