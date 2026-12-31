# Q4-D10 · 跨版本任务台账、证据归档及 Git 纳管 · baseline

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/D线/D10_跨版本任务台账、证据归档及Git纳管.md`
> 分支 `feat/q4-d10-ledger-evidence-git` ｜ 基点/HEAD `84167252`（= main，W0 Wave 1 四包已合入）｜ 日期 2026-12-31
> 工作区：worktree `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-d10`
> 性质：**归档与裁决**。零产品代码改动、零数据库写入、零 `git add`、不代签、不合并、不发布、不开 PR。

---

## 1　任务书要点（唯一需求来源）

| # | 条款（任务书行号） | 原文要点 |
|---|---|---|
| 1 | §1.1 | 首轮核对 07 与 02 双向编号、历史版本、路径、SHA 和摘要；对 #397、#399、#348、#345、#350、#349 的旧状态追加勘误，**区分已合并与现场已验** |
| 2 | §1.2 | 用 `git ls-files` 和 `git status --short` 核实 `docs/1227` 跟踪情况；**只将获准且脱敏的索引按路径列入变更，禁止整目录纳入**；未授权材料仅登记受控位置、责任人及摘要；查旧 B01 总结、D01-R 审批记录和 NAV 例外，缺件指给原责任包 |
| 3 | §1.3 | 每次交接检查**重复证据、失效链接、不同候选和签署范围**；向 D08 交冻结前索引，之后追加裁决引用，无需等待 D08 |
| 4 | §2.1 | 57 个唯一历史号及 32 个唯一新号**双向可查，孤立项为零**；交 `Harness/changes/` 下本次 `evidence-index.csv`、缺口表和脱敏检查记录；**缺证保留待验**；误收文件只撤销本次索引变更，不删除原件 |
| 5 | §2.2 | 取证失败保留失败现场、停止相关写入；按 05 记录候选/授权/输入/预期/实测/证据/复核人；**更新 02**，缺证记待验并指明补验条件；**禁止代签、自动合并或发布** |

**历史边界表（任务书 §历史边界）**：16 行历史号中，**14 行主责为 Q4-D10**（A01、C01、D01、NAV-01、NAV-02、NAV-03、NAV-07、NAV-R01、NAV-R03、NAV-R04、UI-V01、UI-V07、UI-V08、UI-B03，全部为「已完成仅引用」），另 2 行分属他包（B01→Q4-B02、D06→Q4-D08、NAV-R08→Q4-D09）。本包只**引用**已完成项，不重做、不改产品。

---

## 2　代码基线与在途状态

| 项 | 值 | 核实命令 |
|---|---|---|
| 基点 SHA | `84167252`（= main） | `git log --oneline -1` |
| 上游已合入 | `84167252 docs(q4): 第四批 W0 Wave 1 四包证据（B01/B02/D01/D02）` | `git log --oneline -3` |
| 前序 | `3ad8f4cc`（G1 签认两栏落签）、`2e388836`（B01-F1 决定书抬头修正）、`d9d1ffcd`（#19 闭合） | `git log --oneline -5` |
| Wave 2 并行包 | 8 个（A01/B03/B05/B08/C07/B09/D03 + 本包 D10）**并行执行中** | `ls -d Harness/changes/2026-12-31-*` → 仅 4 个 Wave 1 目录 + 本包目录 |
| 本包产物目录 | `Harness/changes/2026-12-31-q4-d10-ledger-evidence-git/`（独占） | `ls` |

**并行纪律遵守**：本包**未跑 pytest**（同机并行跑 pytest 会假红）、未起新容器、未占端口；全部核对为只读。

---

## 3　07 / 02 表基线（实测，不是转述）

数据源（**不在版本控制内**，位于主检出）：

- `docs/1230/QA_Harness_第四批开发工作包_V1.3/07_历史57项至第四批32包逐项映射.csv`
- `docs/1230/QA_Harness_第四批开发工作包_V1.3/02_四线派单与交付台账.csv`

| 核对项 | 预期（任务书/00 文档） | 实测 | 判定 |
|---|---|---|---|
| 07 表行数 = 历史号数 | 57 | **57**（`csv.DictReader` 计数） | ✅ |
| 07 表历史号唯一 | 57 | **57**，重复 0 | ✅ |
| 02 表包号数 | 32 | **32**，唯一 | ✅ |
| 每个历史号有唯一主责新号 | 57/57 | **57/57**，无归属 **0** | ✅ 孤立项 = 0（旧→新方向） |
| 每个新号有历史号或标「新增」 | 32/32 | 24 个有唯一主责历史号；**8 个无唯一主责历史号** ⇒ 已显式标注「新增（本批新设，07 表无唯一主责历史号）」 | ✅ |
| 8 个「新增」包仍有反向可达性 | — | 8 个全部至少被 1 条历史项的「关联包（非前置）」列引用（A03←B02/B04；A04←A02；A06←A04/D05/D06；B04←B03/C02/NAV-R02/NAV-R03/NAV-R08；B05←B04；B08←B05；C05←C03/UI-01/UI-03/UI-05/UI-V13/UI-V14；D03←D03） | ✅ 孤立项 = 0（新→旧方向） |
| 07 的「唯一主责」值是否都存在于 02 | 32/32 | **32/32**（无指向不存在包号的脏引用） | ✅ |

**口径差异（须向 D08 说明，不是缺陷）**：00 文档 §「本版派单规则」称"沿用 28 包，新增 B09、C07、D09、D10"，其"新增"指**新设的包号**；而 07 表的「唯一主责」列有 8 个包为空。本包区分两套口径并同时登记：
- **新设包号**（00 口径）：`Q4-B09`、`Q4-C07`、`Q4-D09`、`Q4-D10`（4 个）
- **无唯一主责历史号**（07 口径，需标「新增」）：`Q4-A03`、`Q4-A04`、`Q4-A06`、`Q4-B04`、`Q4-B05`、`Q4-B08`、`Q4-C05`、`Q4-D03`（8 个）

这 8 个的承接来源在 02 的「承接」列有明确前身标记（`R18.G3、O-18` / `G3/G5 样本治理` / `G5` / `K、B03、R18.G1` / `B04-P` / `B05-P` / `UI-V14` / `D03-P`）—— 即第三批的**准备型包**（`-P` / `-F1`）在本批被拆为"准备新包 + 正式执行旧号"两段。

---

## 4　Git 纳管现状（任务书 §1.2 指定核实项）

| 检查 | 命令 | 结果 |
|---|---|---|
| `docs/1227` 是否被跟踪 | `git ls-files docs/1227` | **0 个文件** |
| `docs/1230` 是否被跟踪 | `git ls-files docs/1230` | **0 个文件** |
| `origin/main` 上是否有 | `git ls-tree -r origin/main -- docs/1230` / `-- docs/1227` | **均为空** |
| 工作区状态 | `git status --short -- docs/1227 docs/1230` | `?? docs/1227/`、`?? docs/1230/`（**未跟踪、未被忽略**） |
| 是否被 `.gitignore` 排除 | `git check-ignore -v <file>` | **无输出 ⇒ 未被忽略**（是"漏纳管"而非"有意排除"） |
| 对照：`docs/nav` | `git ls-files docs/nav \| wc -l` | **356 个文件受控**（证据文件实际在库） |

⇒ **关键区分**：`docs/nav/evidence/*.md`（31 份历史证据）**是受版本控制的**；未纳管的是**任务书与派单台账**（`docs/1227/`、`docs/1230/`）这两个**需求侧目录**。本包不得把前者写成"已纳管"以外的状态，也不得把后者写成"已纳管"。

已排 `backups/` 已在根 `.gitignore`（`backups/`、`*.dump`）；`.worktrees/`、`frontend/node_modules` 亦已排。

---

## 5　上游四包基线（本包只引用，不重做）

| 包 | 状态 | 关键结论（引自已归档证据） | 证据位置 |
|---|---|---|---|
| **Q4-B01**（W0 Wave 1） | 已交付，已合入 `84167252` | 分片 3 确证执行（`phases.jsonl` 3715–3717）；基线 `1 failed, 1372 passed` + 9 条 `probe … timed out after 5.0s` → 本轮 `1373 passed, 9 skipped`、`timed out` 行数 **0**；清理 full 431.9ms → selective 9.1ms，残留 0/186。**修正**：exit 6 的 A 腿在基线前移后命中集合 = ∅ ⇒ 不触发 exit 6。`baseline.csv` 另有陈旧项（**与 exit 6 无关**）：integration 口径 567→574 文件 ⇒ 分片轮转；unit 缺 6 个文件 ⇒ 需第十八次重算 | `Harness/changes/2026-12-31-q4-b01-health-probe-gate/` |
| **Q4-B02**（W0 Wave 1） | 已交付，已合入 `84167252` | 原包 48/25/73 逐字复现；补验脚本 6 passed（真实 PG + 完整 HTTP API 链路）；0235⇄0234 往返对称可逆；读侧恰好 1 条 `UNION ALL`。**缺口 #21**：干扰存在但根因不是 0235 ⇒ 根因是"同库并发跑测"，需隔离库（CI 天然满足）。**5433 上 10 个对象 `publishStatus` 全部「未知」**（关系表 0 行 + 指针全空）⇒ 0235 写路径在生产态从未被真实触发（B03-6，待发布动作授权） | `Harness/changes/2026-12-31-q4-b02-0235-verify/` |
| **Q4-D01**（W0 Wave 1） | 已交付，已合入 `84167252` | **P0 结构性缺口**：真实库 `roles` 只有 admin/user ⇒ 五类业务签核角色在平台上无可登录身份；`l3_acl`=0、`business_rule_set`=0；`semantic_release` 3 条 ACTIVE **无批准人字段**（仅存在≠已批准）；`approval_task` 24 行是工作流审批不可当规则批准 ⇒ **四眼在平台无落点**。O-14 改写为「真值域与授权快照域表级零重叠 ⇒ 不可相减」，唯一同粒度读数 10/20 表、9/848 列。**26 条分批审批清单，本轮零审批取得批准** | `Harness/changes/2026-12-31-q4-d01-authorization-continuation/` |
| **Q4-D02**（W0 Wave 1） | 已交付，已合入 `84167252` | **新缺陷 DEF-Q4D02-01**：`docs/nav/tools/verify_nav_baseline.py` 在 HEAD **exit 1**（`KeyError: 'SECTIONS'`；#349 `bb657e10` 把 seed 的 `SECTIONS` 改名 `LEGACY_SECTIONS`）⇒ NAV-01 基线校验记录自 2026-12-28 起不可复现。**DRIFT-Q4D02-02**：03 表「静态隐藏」按基线标 7 码，5433 存量实测有效隐藏 **17** 码 ⇒ 存量 admin 有效叶 **51** ⇒ B09/C07/D09 须按存量口径。路由基线四路自洽，旧授权码 68 零漂移 | `Harness/changes/2026-12-31-q4-d02-signoff-baseline/` |

---

## 6　本包对上游结论的独立复现（不是转述）

| 编号 | 复核对象 | 复现结果 | 手段 |
|---|---|---|---|
| V-E1 | DEF-Q4D02-01：`verify_nav_baseline.py` 在 HEAD 的退出码 | **exit 1**，stderr `KeyError: 'SECTIONS'`（工具 `:64` 读 `s["SECTIONS"]`；`backend/scripts/seed_menu_config.py:59` 已为 `LEGACY_SECTIONS`） | `python3 docs/nav/tools/verify_nav_baseline.py`（只读，无库无容器） |
| V-E2 | #381（`cd3eb943`，DEV-02）是否在 main | `git merge-base --is-ancestor cd3eb943 origin/main` = **NO**（#381 本身 CLOSED 未合并）；但 `git show origin/main:frontend/src/components/layout/centers.module.css` **已含** DEV-02 改动（`--topbar-divider-color` + DEV-02 注释）⇒ 内容经 #397 squash 进入 main | 只读 git |
| V-E3 | 6 个 PR 的合并态 | #397/#399/#348/#345/#350/#349 全部 `state=MERGED`，其 merge commit 全部为 `origin/main` 祖先（`git merge-base --is-ancestor` 逐个判定） | `gh pr view` + 只读 git |
| V-E4 | 证据链接有效性 | 扫描 31 份 `docs/nav/evidence/*.md` 中全部 `docs/1227|docs/1230` 引用路径 → **缺失 0** | 只读 python 扫描 |
| V-E5 | D10 自有 14 项证据是否真在库 | 全部命中：`2026-12-29-v10-a01-ui-nav-visual`(72)、`…-v10-c01-business-object-cards`(43)、`…-v10-d01`(32)、`docs/nav/evidence/{NAV-01,02,03,07,R01,R03,R04,UI-V01,V07,V08,UI-B03}.md`、`docs/nav/{menu-map.json,contract.md,fixtures/}` | `git ls-files` / `git ls-tree` |

---

## 7　本包不做的事（硬边界）

- ❌ 不代签、不自动合并、不发布、不推 main、不开 PR。
- ❌ 不 `git add` 未获准材料；**本包只出纳管方案**，实际 `git add` 由主控执行。
- ❌ 不改 `docs/1230/` 下任何原文件（`02_四线派单与交付台账.csv` 建议版本另存本包目录）。
- ❌ 不写 5433；不连生产库；不执行任何 DML。
- ❌ 不用 mock 替代真实验收（本包无验收型测试，故无 mock 空间）。
- ❌ 不臆测 Wave 2 未完成包的结果（27 个包在 02 建议版本中保持「待核对」）。
- ❌ 不把「未跟踪」写成「已纳管」。
