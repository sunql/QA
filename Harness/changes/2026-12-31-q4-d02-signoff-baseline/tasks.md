# Q4-D02 · 签认记录校正与路由基线 · tasks

> 执行环境：worktree `.worktrees/q4-d02`，分支 `feat/q4-d02-signoff-baseline`，基点/HEAD `d9d1ffcd`。
> 本包**只产出文档 + 只读工具**：无产品代码改动、无 seed 执行、无库写入（5433 只 SELECT）。

## 0. 任务分解

| # | 子任务 | 依赖 | 状态 |
|---|---|---|---|
| T1 | 读取任务书与同目录 00 / 01 / 05，核对基线与派单口径 | — | ✅ DONE |
| T2 | 签认原决定出处 / 角色 / 日期 / 适用版本核实 | T1 | ✅ DONE |
| T3 | 签认单 §5 三处签署栏空白**分列** | T2 | ✅ DONE |
| T4 | 主表 `UI-V15.md` ↔ 签认单 逐行比对 + 建议 diff | T2 | ✅ DONE |
| T5 | 「67+1 判定」与「推广矩阵」分账 + 路由基线核对 | T1 | ✅ DONE |
| T6 | 只读基线复核工具（替代已失效的 NAV-01 工具） | T5 | ✅ DONE |
| T7 | 存量库（5433）只 SELECT 核对 | T5 | ✅ DONE |
| T8 | 六件套归档 + 提交（只提交本包目录） | T1–T7 | ✅ DONE |

---

## T1　读任务书与同目录 00 / 01 / 05

| 项 | 值 |
|---|---|
| 命令 | `Read docs/1230/QA_Harness_第四批开发工作包_V1.3/D线/D02_签认记录校正与路由基线.md`；同目录 `00_总控与派单顺序.md`、`01_代码基线与第三批移交.md`、`05_验收规则与证据模板.md` |
| 退出码 | 0 |
| 关键约束摘录 | ①「三处签署栏空白须分列」；②「已有有效决定不重复申请」；③「67+1 判定与推广矩阵分账，缺正式签署不得代签」；④「UI-V15.md 仍是 WAIT_USER，**保留历史状态并追加当前结论**」；⑤「以 03 表为起点对照 menu-map.json、新装库、存量菜单和实际前端路由」；⑥「校验 V01～76，新增路由另加行，旧授权码不变」；⑦「68项判定与76个推广场景分开统计」 |
| 结论 | 任务书是唯一需求来源；本包范围＝归档与裁决，无前置 |

### T1.1 基线与在途 PR 核对（任务书 §6 要求）

| 命令 | 退出码 | 输出摘要 |
|---|---|---|
| `git status --short` | 0 | 空（worktree 干净） |
| `git rev-parse --abbrev-ref HEAD` | 0 | `feat/q4-d02-signoff-baseline` |
| `git rev-parse HEAD` | 0 | `d9d1ffcdb18101d5ddc3e895636043ad7af8c738` |
| `git log --oneline -3` | 0 | `d9d1ffcd`（= main）／`79c0e598`（#403 squash 合入 main）／`b8979ad2`（#400） |
| `git log --oneline -- docs/nav/evidence/UI-V15-G1-签认单.md` | 0 | 仅 `79c0e598` ⇒ **签认单由 #403 新建** |
| `git log --oneline -- docs/nav/evidence/UI-V15.md` | 0 | `79c0e598`、`b7a8338b` |

**结论**：任务书声明的「#403 尚未合并 / 基线 `b8979ad2`」**已过时**（#403 已合并，main=`d9d1ffcd`）；
`b8979ad2` 仍是**样板实拍候选**（角色不同，见 `baseline.md` §1.1）。

---

## T2　签认原决定出处 / 角色 / 日期 / 适用版本

| 命令 | 退出码 | 结论 |
|---|---|---|
| `git show 79c0e598 --stat \| grep -E "nav/evidence\|nav/ui\|changes/"` | 0 | 签认单 93 行**新增**；`UI-V15.md` 181 行改动；`run-v13-after.json` 1808 行；并排页 46 行 |
| `git show 79c0e598 -- docs/nav/evidence/UI-V15.md` | 0 | 改动内容为：判定表口径三处统一为 **68 行**、§7.1/§7.2 归位、§10 控制器行同步、§12/§14 据实表述、#381 补充说明 ⇒ **未触碰状态层（WAIT_USER）** |
| `grep -n "WAIT_USER" docs/nav/evidence/UI-V15.md` | 0 | 4 处：:3、:453、:488、:552 |
| `grep -n "WAIT_USER\|已签认" docs/nav/evidence/UI-V15-G1-签认单.md` | 0 | 仅 1 处命中：:86「已签认（用户 2026-12-30）⇒ 样板版本锁定」 |
| `python3 -c "…run-v13-after.json"` | 0 | `sha=b8979ad2`、`navApiStatus=200`、`authorizedCenters=list:7`、`authorizedLeafCount=61` |
| `ls docs/nav/ui/shots/v13-after/` | 0 | 47 个文件；命名段只有 `after_b8979ad2` / `after_cd3eb943` ⇒ **无 0235 之后的实拍** |

**结论**（详见 `baseline.md` §2.1）：
出处＝`docs/nav/evidence/UI-V15-G1-签认单.md` §6（:82–94）；落盘＝`79c0e598`；
日期＝2026-12-30；**角色栏未记姓名**（间接依据＝同日《发布语义决定书》§5 署名「孙启琳」）；
适用版本＝**样板 `b8979ad2`**（当前主线 `d9d1ffcd` 含 0235，未重拍）。

---

## T3　签认单 §5 三处签署栏空白（分列）

| 命令 | 退出码 | 结论 |
|---|---|---|
| `sed -n '72,79p' docs/nav/evidence/UI-V15-G1-签认单.md` | 0 | §5 表 3 行：**业务负责人 / 维护者 / 环境与数据**，每行「姓名 · 结论 · 日期 · 签名/依据」四格全空 |
| `grep -rn "孙启琳" --include="*.md" .` | 0 | 仅《发布语义决定书》§5（2026-12-30，发布负责人 + 业务负责人兼两栏）⇒ 签认单本身**无姓名** |
| `grep -rni "维护者" docs/nav/evidence/UI-V15-G1-签认单.md` | 0 | 签认单全文**未出现任何维护者姓名** |
| `grep -rn "已签认\|样板版本锁定" --include="*.md" .` | 0 | 仅签认单 :86 + 历史包 `contract-decision-todo.md:4`（无关） |

**结论**（`baseline.md` §2.3）：三栏**分列**——
S1 业务负责人＝「已有决定未落栏」（§6 有决定、无姓名）；
S2 维护者＝「真空白、仓内零依据」；
S3 环境与数据＝「事实齐备、缺可用性判定与签署人」。
**三栏本包一律不代签。**

---

## T4　主表 ↔ 签认单 逐行比对

| 命令 | 退出码 | 结论 |
|---|---|---|
| `grep -n "WAIT_USER" docs/nav/evidence/UI-V15.md` | 0 | 4 处（:3/:453/:488/:552）⇒ **仍矛盾** |
| `python3`（统计 §5 判定行） | 0 | 68 行 = **67 PASS + 1 用户决定不修**（唯一非 PASS＝§5.7 第 51 行 DEV-17）⇒ **判定层两边一致** |
| `grep -n "68 行\|67 PASS" docs/nav/evidence/UI-V15-G1-签认单.md` | 0 | 抬头「§5.1–§5.9 判定表 68 行」+ §6「68 行 = 67 PASS + 1 用户决定不修」⇒ 与主表一致 |

**结论**：矛盾**仅在状态层**，共 4 处，全部在 `UI-V15.md`；
建议 diff 见 `baseline.md` §3.3（**本包不改文件**）。

---

## T5　三本账分账 + 路由基线四路核对

### T5.1 分账

| 命令 | 退出码 | 结论 |
|---|---|---|
| `python3`（解析 03 表） | 0 | 76 行 = **68** 个 `item.*` 行 + **8** 个 `state.*` 行；场景号 V01–V76 连续无缺号 |
| `python3`（比对 03 表 vs menu-map） | 0 | 68 码集合**完全相同**；路径**零差异** |
| `python3`（统计 §5 判定行） | 0 | 68 **判定行** = 67 PASS + 1 不修 |

⇒ 三本账分列（`baseline.md` §4）。⚠️ 账①与账③的「68」是**数字巧合**，口径不同。

### T5.2 R1 基线记录 ↔ R2 新装库

| 命令 | 退出码 | 结论 |
|---|---|---|
| `python3`（`menu-map.json` 结构） | 0 | items 68 / centers 7 / groups 34 / projections 3 / retired 3 / baselineEffectiveHidden 7 |
| `python3`（`nav_config_v1.json`） | 0 | centers 7 / groups 34 / **leaves 68** / legacyParents 71 / legacySections 13 |
| `python3`（AST 解析 `seed_menu_config.py`） | 0 | 基础叶 **65**、自隐藏 **7**（与基线隐藏逐码一致）、码与路径与 menu-map **零差异** |
| `python3`（AST 解析两个可选灰度脚本） | 0 | 3 码（`item.aiApplications` / `item.agentOrchestration` / `item.agentTasks`）、路径一致 |
| `python3`（合并核对） | 0 | 65 + 3 = **68**，与 menu-map 码集**完全相等** |

### T5.3 R4 实际前端路由

| 命令 | 退出码 | 结论 |
|---|---|---|
| `git show b63c7a93…:frontend/src/App.tsx` + HEAD 版，正则取 `<Route path=…>` | 0 | 基线 81 条 → 当前 83 条 |
| 集合差 | 0 | **新增 2 条**：`/applications`、`/procurement`；**移除 0 条** |
| menu-map 68 路径 vs 当前路由 | 0 | **全部命中**（未命中 0） |
| 退役 3 路径 | 0 | `/supplier-360` `/supplier-risk` `/reports` **均不在**当前路由 ⇒ 未回流 |
| 无菜单码的额外路由 | 0 | 15 条（13 旧 + 2 新） |

⇒ **新增路由 `/applications`、`/procurement` 已在 03 表占位**（V69 `state.directory`、V70 `state.workspace`）⇒
**无需另加行**；旧授权码不变（68 码零变化）。

### T5.4 /home 与 /chat 默认入口

| 命令 | 退出码 | 结论 |
|---|---|---|
| `grep -n 'defaultPageRules' menu-map.json` | 0 | D1 规则：`item.home` → `/home`；否则 `item.chat` → `/chat`；否则首个有效 global 叶；workspace/utility 兜底；不绕过权限 |
| `sed -n '314,328p' frontend/src/navigation/centerNavigationAdapter.ts` | 0 | `resolveDefaultLandingPath` 实现与 D1 **逐条一致** |
| `Read frontend/src/components/common/DefaultLandingRedirect.tsx` | 0 | loading/legacy 态先落 `/home` + `fromRoot`；新导航到达后由外壳纠正 |
| `grep -n "enableNavCenters" backend/app/config.py` | 0 | `:383` `ENABLE_NAV_CENTERS` 默认 `false` |

---

## T6　只读基线复核工具（替代已失效的 NAV-01 工具）

| 命令 | 退出码 | 结论 |
|---|---|---|
| `python3 -I docs/nav/tools/verify_nav_baseline.py`（HEAD） | **1** | ❌ `KeyError: 'SECTIONS'`（`docs/nav/tools/verify_nav_baseline.py:64`）⇒ **NAV-01 基线校验记录自 2026-12-28 起不可复现** |
| `git show bb657e10^:backend/scripts/seed_menu_config.py \| grep -n "^SECTIONS"` | 0 | 改名前有 `SECTIONS:52` / `ITEMS:67` |
| `git show bb657e10:backend/scripts/seed_menu_config.py \| grep -n "^SECTIONS\|^ITEMS\|^CENTERS\|^GROUPS\|^LEGACY"` | 0 | 改名后为 `LEGACY_SECTIONS:59` / `LEGACY_ITEMS:74` / `CENTERS:202` / `GROUPS:204` / `ITEMS:208` ⇒ **根因＝#349 NAV-07 改名，工具未同步** |
| `python3 -I Harness/changes/2026-12-31-q4-d02-signoff-baseline/tools/check_nav_baseline_q4d02.py --matrix <03 表>` | **0** | ✅ 30 条断言全 PASS（68 唯一码 / 路径零差异 / 隐藏 7 / 投影 3 / 退役 3 / 03 表 76=68+8 / App.tsx 覆盖 / 68=67+1） |

**处置**：**未改** `docs/nav/tools/verify_nav_baseline.py`（他人主责 + 「已完成不重做」）；
以自建只读工具替代并登记缺陷 **DEF-Q4D02-01**（责任 Q4-D10 / NAV-01 主责）。

---

## T7　存量库（5433）只 SELECT 核对

| 命令 | 退出码 | 结论 |
|---|---|---|
| `D5433=… backend/.venv/bin/python tools/check_live_menu_q4d02.py --dsn-env D5433` | **0** | 见下表 |
| 本包库（5434 `qa_metadata_test_q4d02`）只读探针 | 0 | `alembic_version=0235`；`menu_config` **0 行**（schema-only，未播种）；`permission_grant` 0 / `user_menu_favorite` 0 / `business_object` 0 / `semantic_release` 0 / `users` 0 / `roles` 0 |

**5433 实测结果**（只 SELECT；口令只经环境变量传入，**未写入仓库与证据**）：

| 项 | 实测 |
|---|---|
| `alembic_version` | 0235 |
| `menu_config` | 125 行 = 7 `center.*` + 34 `group.*` + 71 叶 + 13 旧制根 |
| 基线 68 码 | 全部在库（缺 0），路径**零漂移** |
| 超出基线的叶码 | 仅 3 个退役墓碑，均 `visible=false`、**未 DELETE** |
| `item.aiapplication`（旧单数码） | ABSENT（已并入 `item.aiApplications`） |
| 有效隐藏（基线 68 码内，含祖先） | **17**（基线 7 + 另 11；`item.procurementBindings` 存量可见而 seed 隐藏） |
| admin 有效叶码 | **51**（68 − 17） |
| `permission_grant` / `user_menu_favorite` | 96 行 / 26 行（与 `NAV-07-5433-target-snapshot.md` §2 一致） |

**对照原证据**：`NAV-07-5433-target-snapshot.md` §6 记 `batchId=20261229T082612-bf61c9`、`menuRows 84 → 125` ⇒ 与实测 **125 行**一致 ⇒ **NAV-07 迁移已生效的结论成立**。

---

## T8　六件套归档与提交

| 项 | 值 |
|---|---|
| 产出目录 | `Harness/changes/2026-12-31-q4-d02-signoff-baseline/`（本包独占） |
| 文件 | `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md` / `tools/check_nav_baseline_q4d02.py` / `tools/check_live_menu_q4d02.py` |
| 提交范围 | **仅** `Harness/changes/2026-12-31-q4-d02-signoff-baseline/`（`git add <dir>`，**不用 `git add -A`**） |
| 提交信息 | `docs(q4-d02): 签认记录校正与路由基线` |
| 推送 | **不 push、不开 PR、不合并、不改 main** |
| 提交前检查 | `git diff --check`（见 `verification.md` §5） |
