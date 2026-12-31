# Q4-D10 · 跨版本任务台账、证据归档及 Git 纳管 · tasks

> 执行环境：worktree `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-d10`，分支 `feat/q4-d10-ledger-evidence-git`，基点/HEAD `84167252`
> 本包**只产出文档 + 只读工具**：零产品代码改动、零数据库写入、零 `git add`、零容器。
> 并行纪律：同机 8 包并行 ⇒ **未跑 pytest**、未起容器、未占端口；全部核对为只读。

---

## 0　任务分解

| # | 子任务 | 依赖 | 状态 |
|---|---|---|---|
| T1 | 读任务书 + 同目录 00/01/02/05/07/08，核对派单口径与硬规则 | — | ✅ DONE |
| T2 | 建立代码基线，核对 Wave 1 四包已合入 main、Wave 2 8 包在途 | T1 | ✅ DONE |
| T3 | 07 ↔ 02 双向编号核对（57/32），孤立项统计 | T1 | ✅ DONE |
| T4 | 生成 `ledger-legacy-57.csv` / `ledger-package-32.csv` / `ledger-check.json` | T3 | ✅ DONE |
| T5 | 6 个 PR 的合并态核验（`gh pr view` + `git merge-base --is-ancestor`） | T2 | ✅ DONE |
| T6 | 6 个 PR 的**现场态**核验（读各证据文件自述状态行与待验项表） | T5 | ✅ DONE |
| T7 | 出 `errata-pr-6.csv` 勘误表（合并态 / 现场态 / 勘误结论三列分账） | T5,T6 | ✅ DONE |
| T8 | D10 自有 14 项证据逐项登记路径并核实确在库 | T2 | ✅ DONE |
| T9 | 失效链接检查（31 份 evidence md → docs/1227\|docs/1230 引用路径） | T2 | ✅ DONE |
| T10 | 独立复现 DEF-Q4D02-01（`verify_nav_baseline.py` 退出码） | T2 | ✅ DONE |
| T11 | 独立复核 #381 squash 进 #397 的内容血缘（DEV-02） | T2 | ✅ DONE |
| T12 | `docs/1227` / `docs/1230` 跟踪现状核实（`git ls-files` / `git status --short` / `git check-ignore`） | T2 | ✅ DONE |
| T13 | 全量脱敏扫描（凭据 / 二进制 / 元数据 / 归档文件） | T12 | ✅ DONE |
| T14 | 出 `git-tracking-plan.csv`（A/B/C 分级，文件级） | T12,T13 | ✅ DONE |
| T15 | 出 `gaps.csv` 缺口表（37 条，含补验条件与责任包） | T3,T6,T10,T12 | ✅ DONE |
| T16 | 出 `evidence-index.csv`（19 条，按 05 模板字段） | T4,T7,T8,T14,T15 | ✅ DONE |
| T17 | 出 `02_四线派单与交付台账.建议版本.csv`（**不改原文件**） | T3,T16 | ✅ DONE |
| T18 | 出 `desensitization-check.md` 脱敏检查记录 | T13,T14 | ✅ DONE |
| T19 | 六件套归档 + 只提交本包目录 | T4–T18 | ✅ DONE |

---

## T1　读任务书与同目录必读件

| 项 | 值 |
|---|---|
| 命令 | `Read docs/1230/.../D线/D10_跨版本任务台账、证据归档及Git纳管.md`；同目录 `00_总控与派单顺序.md`、`01_代码基线与第三批移交.md`、`02_四线派单与交付台账.csv`、`05_验收规则与证据模板.md`、`07_历史57项至第四批32包逐项映射.csv`、`08_仅补验收证据清单.csv` |
| 退出码 | 0 |
| 关键约束摘录 | ①「57 个唯一历史号及 32 个唯一新号双向可查，孤立项为零」；②「交 `evidence-index.csv`、缺口表和脱敏检查记录」；③「缺证保留待验」；④「误收文件只撤销本次索引变更，不删除原件」；⑤「只将获准且脱敏的索引按路径列入变更，禁止整目录纳入」；⑥「对 #397、#399、#348、#345、#350、#349 的旧状态追加勘误，区分已合并与现场已验」；⑦「更新 02，缺证记待验并指明补验条件」；⑧「禁止代签、自动合并或发布」 |
| 结论 | 任务书是唯一需求来源；本包范围＝归档与裁决，无前置 |
| 注意 | `docs/1230/` **不在版本控制内**，故这批文件在 worktree 中不可见，全部从**主检出**只读读取 |

## T2　基线与在途核对

| 项 | 值 |
|---|---|
| 命令 | `git log --oneline -5`；`git branch --show-current`；`git ls-tree -r origin/main -- docs/1230`；`ls -d Harness/changes/2026-12-31-*` |
| 结果 | HEAD `84167252`（= main，含 W0 Wave 1 四包证据）；`docs/1230` 在 origin/main 上为空；`2026-12-31-*` 目录仅 4 个 Wave 1 包 |
| 结论 | Wave 1 四包已合入；Wave 2 的 8 包（A01/B03/B05/B08/C07/B09/D03 + 本包）**产物未出现在本 worktree** ⇒ 只能登记已见到的 |

## T3　07 ↔ 02 双向编号核对

| 项 | 值 |
|---|---|
| 工具 | `tools/build_ledger.py`（生成器，可复算） |
| 命令 | `python3 tools/build_ledger.py --src07 <abs> --src02 <abs> --outdir .` |
| 退出码 | **0**（脚本在「孤立项 ≠ 0」时返回 1） |
| 结果 | 历史号 57/57 唯一、无归属 **0**；新号 32/32 唯一；无任何历史关联的孤立新号 **0**；无唯一主责历史号的新号 **8**（已标「新增」） |
| 结论 | 双向可查、孤立项为零 |

## T5 / T6 / T7　6 个 PR 的勘误（合并态 vs 现场态）

| 项 | 值 |
|---|---|
| 命令 | `gh pr view {397,399,348,345,350,349} --json number,state,mergedAt,mergeCommit,headRefOid`；`git merge-base --is-ancestor <mc> origin/main`；`Read docs/nav/evidence/NAV-{02,04,05,07}.md`、`NAV-R01.md`；`Read Harness/changes/2026-12-29-v10-a01-ui-nav-visual/summary.md` |
| 退出码 | 0 |
| 结果 | 6/6 MERGED，6/6 merge commit 为 `origin/main` 祖先；现场态 4 项不成立（#345 现场三维度待验、#350 E2E 未运行、#349 目标库 apply 不属本 PR、#397 仅组件/定向级、#399 仅准备级、#348 目标库迁移不属本 PR） |
| 结论 | 产物 `errata-pr-6.csv`（三列分账） |

## T10　独立复现 DEF-Q4D02-01

| 项 | 值 |
|---|---|
| 命令 | `python3 docs/nav/tools/verify_nav_baseline.py` |
| 退出码 | **1** |
| 实测 | `KeyError: 'SECTIONS'`（工具 `:64`）；`backend/scripts/seed_menu_config.py:59` 为 `LEGACY_SECTIONS` |
| 结论 | 缺陷成立且可复现；NAV-01 基线校验记录自 2026-12-28 起不可复现 |

## T11　#381 → #397 内容血缘复核

| 项 | 值 |
|---|---|
| 命令 | `git merge-base --is-ancestor cd3eb943 origin/main`（= NO）；`git show --stat cd3eb943`；`git show origin/main:frontend/src/components/layout/centers.module.css` |
| 结果 | #381 本身未合并（CLOSED），但 DEV-02 改动（`--topbar-divider-color` + DEV-02 注释）**已在 main** |
| 结论 | 勘误口径固化：**按内容核对，不按 PR 号推断**（已写入 `errata-pr-6.csv` 与 `design.md` §3） |

## T9　失效链接检查

| 项 | 值 |
|---|---|
| 方法 | 只读 python 扫描 `docs/nav/evidence/*.md` 中全部 `docs/1227|docs/1230` 路径引用，逐个 `os.path.exists`（根＝主检出） |
| 结果 | 缺失 **0**；`docs/1227/QA_NAV_UI_Harness_V1.3/任务/` 17 份任务书均在 |

## T12–T14　Git 纳管现状与方案

| 项 | 值 |
|---|---|
| 命令 | `git ls-files docs/1227 docs/1230 \| wc -l`（= **0**）；`git status --short -- docs/1227 docs/1230`（= `?? docs/1227/`、`?? docs/1230/`）；`git check-ignore -v <file>`（无输出 ⇒ 未被忽略）；`git ls-files docs/nav \| wc -l`（= 356） |
| 结果 | 两个目录**完全未跟踪且未被忽略**；证据侧 `docs/nav/` 356 文件受控 |
| 方案 | `git-tracking-plan.csv` 117 行，A 级 4 / B 级 94 / C 级 19 |

## T13　脱敏扫描

| 项 | 值 |
|---|---|
| 命令 | `grep -rInE "(password\|passwd\|secret\|token\|api[_-]?key\|BEGIN [A-Z ]*PRIVATE KEY\|postgresql://...)"`；`grep -rInE "(qa_user\|postgres)://[^ \"']*:[^* \"']+@"`；`find`（`.env`/`.zip`/`.xlsx`/`.dump`/`.DS_Store`/`.png`） |
| 结果 | 真凭据 **0**；`.DS_Store` 4；PNG 15；归档类文件 0 |
| 结论 | `desensitization-check.md` |

## T17　02 台账建议版本

| 项 | 值 |
|---|---|
| 方法 | 只读读入 02 原表 → 按行更新 5 行的「状态/候选SHA/PR/CI及门禁/证据/阻断与下一步」→ 其余 27 行仅在「阻断与下一步」尾追加一句不预判声明 → 另存为建议版本 |
| 结果 | 32 行、18 列，列序与原文件一致；**原文件零改动**（`git status` 与 `md5` 均未变） |

## T19　归档与提交

| 项 | 值 |
|---|---|
| 命令 | `git add Harness/changes/2026-12-31-q4-d10-ledger-evidence-git/`；`git commit -m "docs(q4-d10): 跨版本任务台账、证据归档及 Git 纳管"` |
| 边界 | **只提交本包目录**，未 `git add -A`；未 push；未开 PR；未合并 |

---

## 未做与限制

- 未跑 pytest（本包无验收型测试需求，且同机并行跑 pytest 会假红）。
- 未连 5433 / 未连任何数据库；未执行任何 DML。
- 未 `git add`、未改 `docs/1227/`、`docs/1230/` 任一文件。
- 未对 Wave 2 的 27 个包做任何状态判断（在 02 建议版本中保持「待核对」）。
- 「现状实拍 PNG 是否含真实业务数据」本包**未验**（按不入库处理）。
