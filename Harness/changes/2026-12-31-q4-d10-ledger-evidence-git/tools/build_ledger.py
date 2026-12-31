#!/usr/bin/env python3
"""Q4-D10 · 跨版本任务台账生成器（57 旧号 ↔ 32 新号双向可查）。

用法（只读）：
    python3 tools/build_ledger.py \
        --src07 "<abs>/docs/1230/.../07_历史57项至第四批32包逐项映射.csv" \
        --src02 "<abs>/docs/1230/.../02_四线派单与交付台账.csv" \
        --outdir "<abs>/Harness/changes/2026-12-31-q4-d10-ledger-evidence-git"

产物：
    ledger-legacy-57.csv    旧号 → 新号（唯一主责）＋ 状态 ＋ 证据 ＋ 勘误
    ledger-package-32.csv  新号 → 旧号（唯一主责集合 / 关联集合）＋ 状态
    ledger-check.json      双向覆盖与孤立项统计（验收用）

原则：不臆测未完成包的结果。状态只取自 07/02 原文 + 本包已实测复核项；
未复核的一律标「待验」。不写任何生产库、不改 07/02 原文件。
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import os

# ── 本包实测复核后的状态覆盖（键＝历史号）────────────────────────────
# 值＝(本轮状态, 状态依据, 证据位置, 勘误)
# 依据只写「已看到的事实」；Wave 2 未完成包不写入。
STATUS_OVERRIDE: dict[str, tuple[str, str, str, str]] = {
    # ── Q4-D10 自有 14 项（已完成仅引用）：证据已登记，未重验 ──
    "A01": (
        "已引用",
        "07 表列「已完成仅引用」；证据目录 72 文件在 main 受版本控制",
        "Harness/changes/2026-12-29-v10-a01-ui-nav-visual/（72 文件受控）",
        "#397 merge commit 0295fd31 已并入 main；其 summary.md:7 记 #381「尚未合入 main」为历史时点，"
        "按内容核对：#381 的 DEV-02 改动已在 main 的 centers.module.css（见 verification.md V-E2）",
    ),
    "C01": (
        "已引用",
        "07 表列「已完成仅引用」；evidence/ 与 43 文件在 main 受版本控制",
        "Harness/changes/2026-12-29-v10-c01-business-object-cards/（43 文件受控）",
        "",
    ),
    "D01": (
        "已引用",
        "07 表列「已完成仅引用」；六件套 + runbook + deliverables 受控",
        "Harness/changes/2026-12-29-v10-d01/（32 文件受控）",
        "",
    ),
    "NAV-01": (
        "已引用",
        "07 表列「已完成仅引用」；交付物 menu-map.json/contract.md/fixtures/ 已在 main",
        "docs/nav/evidence/NAV-01.md；docs/nav/menu-map.json；docs/nav/contract.md；docs/nav/fixtures/",
        "配套基线校验工具 docs/nav/tools/verify_nav_baseline.py 在 HEAD exit 1（KeyError: 'SECTIONS'）"
        "⇒ 校验记录自 2026-12-28 起不可复现（DEF-Q4D02-01，本包独立复现）",
    ),
    "NAV-02": (
        "已引用",
        "07 表列「已完成仅引用」；NAV-02.md:3 = DONE",
        "docs/nav/evidence/NAV-02.md",
        "#348 merge commit 916936fc（squash）已并入 main；该包自述「目标库迁移仍受 NAV-07 结论②阻断，本包不执行迁移/发版」"
        "⇒ 合并成立、现场迁移不成立",
    ),
    "NAV-03": (
        "已引用",
        "07 表列「已完成仅引用」；NAV-03.md:3 = DONE_WITH_CONCERNS",
        "docs/nav/evidence/NAV-03.md；Harness/changes/2026-12-29-v10-a01-ui-nav-visual/verification.md:38-40",
        "",
    ),
    "NAV-07": (
        "已引用",
        "07 表列「已完成仅引用」；隔离库演练七步全过",
        "docs/nav/evidence/NAV-07.md:3,78-93,101-109",
        "#349 merge commit bb657e10 已并入 main；该包自述「目标库 apply 未执行」⇒ 目标库 apply 由 #373 执行，"
        "不得再做目标库 apply；且 #349 的 seed 改名使 NAV-01 基线校验工具失效（见 NAV-01 勘误）",
    ),
    "NAV-R01": (
        "已引用",
        "07 表列「已完成仅引用」；NAV-R01.md:5 = DONE（只交证据）",
        "docs/nav/evidence/NAV-R01.md:5,15,252-263",
        "NAV-R01.md:15 已记「#348 已于 2026-12-27T23:57:03Z 合并，merge commit 916936fc（squash）」"
        "⇒ 本包复核与之一致，无冲突",
    ),
    "NAV-R03": (
        "已引用",
        "07 表列「已完成仅引用」；NAV-R03.md:3 = READY",
        "docs/nav/evidence/NAV-R03.md:3,143-214",
        "",
    ),
    "NAV-R04": (
        "已引用",
        "07 表列「已完成仅引用」；NAV-R04.md:3 = READY，原 15 项 14→15 passed",
        "docs/nav/evidence/NAV-R04.md:3,285-290；docs/nav/evidence/{before,after}-390-*.png",
        "",
    ),
    "UI-V01": (
        "已引用",
        "07 表列「已完成仅引用」；UI-V01.md:3 = REUSE（标准值对齐部分）",
        "docs/nav/evidence/UI-V01.md:22,39,56-58",
        "",
    ),
    "UI-V07": (
        "已引用",
        "07 表列「已完成仅引用」；UI-V07.md:3 = DONE，五档首排 239px ≤ 260px",
        "docs/nav/evidence/UI-V07.md:3,24,69,107；docs/nav/evidence/DEV-12-card-top.md",
        "",
    ),
    "UI-V08": (
        "已引用",
        "07 表列「已完成仅引用」；UI-V08.md:11 = 结论",
        "docs/nav/evidence/UI-V08.md:11,53；Harness/changes/2026-12-29-v10-c01-business-object-cards/",
        "",
    ),
    "UI-B03": (
        "已引用",
        "07 表列「已完成仅引用」；UI-B03.md:13 §0 结论，BLOCKED-UI-B03-PUBLISH 已解除",
        "docs/nav/evidence/UI-B03.md:13,257,286",
        "对象级发布状态契约在 0235 上的真实读回由 Q4-B02 另行实测（5433 上 10 个对象 publishStatus 全「未知」）",
    ),
    # ── W0 Wave 1 四包已合入 main（84167252）──
    "B03": (
        "已交付（在途复验完成）",
        "Q4-B01 已交付；本轮 1373 passed / 9 skipped、timed out 行数 0；exit 6 未触发",
        "Harness/changes/2026-12-31-q4-b01-health-probe-gate/",
        "",
    ),
    "NAV-R02": (
        "已交付（在途复验完成）",
        "Q4-B01 已交付；退出码与候选检查记录按新基线刷新",
        "Harness/changes/2026-12-31-q4-b01-health-probe-gate/",
        "",
    ),
    "B01": (
        "已交付（在途复验完成）",
        "Q4-B02 已交付；48/25/73 逐字复现；0235⇄0234 往返对称",
        "Harness/changes/2026-12-31-q4-b02-0235-verify/",
        "5433 上 10 个对象 publishStatus 全「未知」⇒ 0235 写路径在生产态从未被真实触发",
    ),
    "A02": (
        "已交付（准备与核对）",
        "Q4-D01 已交付；26 条分批审批清单本轮零审批取得批准",
        "Harness/changes/2026-12-31-q4-d01-authorization-continuation/",
        "P0 结构性缺口：真实库 roles 仅 admin/user ⇒ 五类业务签核角色无可登录身份；四眼在平台无落点",
    ),
    "D02": (
        "已交付（归档与裁决）",
        "Q4-D02 已交付；G1 签认确实已发生（2026-12-30），主表 4 处仍 WAIT_USER",
        "Harness/changes/2026-12-31-q4-d02-signoff-baseline/",
        "本包不代签；三处签署栏空白分列（业务负责人/维护者/环境与数据）",
    ),
    "UI-V15": (
        "已交付（归档与裁决）",
        "Q4-D02 已交付；判定账 68 行 = 67 PASS + 1 用户决定不修",
        "Harness/changes/2026-12-31-q4-d02-signoff-baseline/；docs/nav/evidence/UI-V15.md",
        "签认单只在 #403；#401 已 CLOSED 未合并 ⇒ 按内容核对，不按 PR 号推断",
    ),
}

# ── 6 个 PR 的「已合并 vs 现场已验」勘误 ───────────────────────────
PR_ERRATA = {
    "A01": "见 STATUS_OVERRIDE",
    "B03": "",
    "NAV-R02": "",
    "B01": "",
    "D02": "",
    "UI-V15": "",
}


def build(src07: str, src02: str, outdir: str) -> dict:
    rows = list(csv.DictReader(open(src07, encoding="utf-8-sig")))
    pkgs = list(csv.DictReader(open(src02, encoding="utf-8-sig")))

    hist = [r["历史号"] for r in rows]
    assert len(hist) == len(set(hist)), "07 表历史号有重复"
    pkg_ids = [p["第四批ID"] for p in pkgs]
    assert len(pkg_ids) == len(set(pkg_ids)), "02 表包号有重复"

    old2new: dict[str, str] = {r["历史号"]: r["唯一主责"] for r in rows}
    new2old: dict[str, list[str]] = collections.defaultdict(list)
    for r in rows:
        new2old[r["唯一主责"]].append(r["历史号"])

    # 07 的「关联包（非前置）」列 → 反向关联（非主责）
    ref: dict[str, list[str]] = collections.defaultdict(list)
    for r in rows:
        for tok in r["关联包（非前置）"].split():
            if tok.startswith("Q4-"):
                ref[tok].append(r["历史号"])

    pkg_by_id = {p["第四批ID"]: p for p in pkgs}
    # 00 文档口径：本批新设包号 = B09 / C07 / D09 / D10
    NEW_PACKAGE_IDS = {"Q4-B09", "Q4-C07", "Q4-D09", "Q4-D10"}

    # ── 旧号 → 新号 ──
    legacy_out = []
    for r in rows:
        h = r["历史号"]
        status, basis, evidence, errata = STATUS_OVERRIDE.get(
            h,
            (
                "待办（未复核）",
                f"07 表本轮处置＝{r['本轮处置']}；主责包 {r['唯一主责']} 未在本包核对范围内完成",
                r["归档位置"],
                "",
            ),
        )
        legacy_out.append(
            {
                "历史号": h,
                "历史任务": r["历史任务"],
                "报告原判": r["报告原判"],
                "本轮处置": r["本轮处置"],
                "唯一主责新号": r["唯一主责"],
                "反向索引_新号见本旧号": r["唯一主责"],
                "本轮状态": status,
                "状态依据": basis,
                "证据位置": evidence,
                "勘误": errata or PR_ERRATA.get(h, ""),
            }
        )

    # ── 新号 → 旧号 ──
    pkg_out = []
    for pid in pkg_ids:
        p = pkg_by_id[pid]
        owners = sorted(new2old.get(pid, []))
        refs = sorted(set(ref.get(pid, [])) - set(owners))
        if owners:
            origin = "唯一主责历史号"
        else:
            origin = "新增（本批新设，07 表无唯一主责历史号）"
        pkg_out.append(
            {
                "第四批ID": pid,
                "任务": p["任务"],
                "窗口": p["窗口"],
                "承接": p["承接"],
                "唯一主责历史号": " ".join(owners),
                "唯一主责历史号数": len(owners),
                "历史号来源": origin,
                "关联历史号_07关联包列": " ".join(refs),
                "本批新设包号_00口径": "是" if pid in NEW_PACKAGE_IDS else "否",
                "工作类型": p["工作类型"],
                "交付依赖": p["交付依赖"],
                "下游": p["下游"],
                "台账现状_02文件": p["状态"],
                "本轮状态": (
                    "已交付"
                    if pid
                    in {
                        "Q4-B01",
                        "Q4-B02",
                        "Q4-D01",
                        "Q4-D02",
                        "Q4-D10",
                    }
                    else "未完成（待验）"
                ),
            }
        )

    os.makedirs(outdir, exist_ok=True)
    _write(os.path.join(outdir, "ledger-legacy-57.csv"), legacy_out)
    _write(os.path.join(outdir, "ledger-package-32.csv"), pkg_out)

    # ── 双向覆盖统计 ──
    orphan_legacy = [h for h in hist if not old2new.get(h)]
    orphan_pkg = [
        pid
        for pid in pkg_ids
        if not new2old.get(pid) and not ref.get(pid)
    ]
    pkg_without_owner = [pid for pid in pkg_ids if not new2old.get(pid)]
    check = {
        "历史号总数": len(hist),
        "历史号唯一数": len(set(hist)),
        "新号总数": len(pkg_ids),
        "新号唯一数": len(set(pkg_ids)),
        "旧号无归属_孤立项": orphan_legacy,
        "新号无任何历史关联_孤立项": orphan_pkg,
        "新号无唯一主责历史号_标新增": pkg_without_owner,
        "旧号主责数分布": dict(collections.Counter(old2new.values())),
        "结论_双向可查且孤立项为零": (not orphan_legacy) and (not orphan_pkg),
    }
    with open(os.path.join(outdir, "ledger-check.json"), "w", encoding="utf-8") as fh:
        json.dump(check, fh, ensure_ascii=False, indent=2)
    return check


def _write(path: str, rows: list[dict]) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--src07", required=True)
    ap.add_argument("--src02", required=True)
    ap.add_argument("--outdir", required=True)
    a = ap.parse_args()
    check = build(a.src07, a.src02, a.outdir)
    print(json.dumps(check, ensure_ascii=False, indent=2))
    return 0 if check["结论_双向可查且孤立项为零"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
