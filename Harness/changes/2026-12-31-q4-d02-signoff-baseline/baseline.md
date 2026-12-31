# Q4-D02 · 签认记录校正与路由基线 · baseline

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/D线/D02_签认记录校正与路由基线.md`
> 性质：**归档与裁决**（无产品代码改动）｜ 交付目录：`Harness/changes/2026-12-31-q4-d02-signoff-baseline/`
> 硬规则：不代签、不自动发布、不合并、不推 main；不改生产代码；**不直接改**
> `docs/nav/evidence/UI-V15.md` 与 `docs/nav/evidence/UI-V15-G1-签认单.md`（D 线主表归主控）；
> 5433 **只读 SELECT**；密钥/口令脱敏。

## 1. 执行基线

| 项 | 值 | 来源 |
|---|---|---|
| worktree | `.worktrees/q4-d02` | 派单指令 |
| 分支 | `feat/q4-d02-signoff-baseline` | `git rev-parse --abbrev-ref HEAD` |
| 基点 / HEAD | `d9d1ffcdb18101d5ddc3e895636043ad7af8c738` | `git rev-parse HEAD` |
| 基点含义 | = 当时 `origin/main`：`docs(b01-f1): 闭合缺口 #19 —— 5433 已应用 0235 并复核` | `git log --oneline -3` |
| 关键上游 | `79c0e598` = **#403 squash 合入 main**（UI-V15-B 证据 + G1 签认 + D-B01-01/迁移 0235 + CI selective） | `git log --oneline -3` |
| 任务书声明的基线 | `main b8979ad2`，「#403 `e7b4fdc2` 尚未合并」 | `00_总控与派单顺序.md` §本版派单规则；`01_代码基线与第三批移交.md` 抬头 |
| 本包 PG | `localhost:5434 / qa_metadata_test_q4d02`（**本包专用库**） | `backend/.env`（口令已脱敏） |
| 本包 PG 现状 | `alembic_version = 0235`；`menu_config` **0 行**（schema-only，未播种） | 本包只读探针 |
| Neo4j | `localhost:7688`（本包**未使用**） | 派单指令 |
| 5433 | `localhost:5433 / qa_metadata` —— **只读 SELECT**，无任何写动作 | 硬规则 3 |

### 1.1 事实校正：任务书与 `01_代码基线与第三批移交.md` 中的过时结论

| 原结论 | 出处 | 现状（已核实） | 校正 |
|---|---|---|---|
| 「#403 `e7b4fdc2` 尚未合并」 | `00_总控与派单顺序.md:28` | #403 已 squash 合入 main（`79c0e598`） | **已过时**，以 main 为准 |
| 「#401 关闭并转入 #403」 | `01_代码基线与第三批移交.md:14`（D02-R 行） | #403 已合并 ⇒「#401 关闭」这一表述已过时；但同行「签认单与主表不同步」**至今仍成立**（见 §3） | **部分过时**；后半句保留并已重新定位到具体行号 |
| 「基线 main `b8979ad2`」 | `01_代码基线与第三批移交.md:3` | main 已到 `d9d1ffcd`；`b8979ad2` 仍是**样板实拍候选**（≠ 当前主线） | 两个 SHA 角色不同，见 §2 |
| 九键结论（中英文九键已在 `businessObject` 下按嵌套结构实现） | `01_代码基线与第三批移交.md:29` | **属实**（本包复核，见 §2.3） | 保留；C01 仅做运行回归 |

## 2. 签认记录校正

### 2.1 原决定出处 / 角色 / 日期 / 适用版本

| 项 | 值 | 可复核来源 |
|---|---|---|
| 决定载体 | `docs/nav/evidence/UI-V15-G1-签认单.md` §6「签认结论（2026-12-30）」 | 文件 :82–94（:86 为「签认」行） |
| 落盘提交 | `79c0e598`（#403）；该文件由 #403 **新建**（此前 main 无此文件） | `git log --oneline -- docs/nav/evidence/UI-V15-G1-签认单.md` |
| 决定日期 | **2026-12-30** | 签认单 §6 表首列 |
| 决定人 | 签认单**只写「用户 2026-12-30」，未记姓名** | 签认单 :86 |
| 姓名间接依据 | 同日《发布语义决定书》§5 署名 **孙启琳** 兼「发布负责人」+「业务负责人」（用户确认兼任两栏） | `Harness/changes/2026-12-30-v11-b01-f1-cross-scope-publish-status/decision-publish-semantics.md` :45–49 |
| 适用版本（样板） | **`b8979ad2`** | 签认单 §6「候选 SHA」、§1「main」、`UI-V15.md` :5/:545 |
| 适用版本（当前主线） | **`d9d1ffcd`**（含 #403 的迁移 0235 + 关系表 + CI selective） | `git rev-parse HEAD` |
| 样板实拍版本 | `b8979ad2`（`docs/nav/ui/run-v13-after.json` 的 `sha` 字段；shots 目录**无** `after_d9d1ffcd` / `after_79c0e598`） | 实测 |

> ⚠️ **适用版本要分两层写**，否则会误判「签认覆盖当前 main」：
> - **(a) 样板视觉/契约签认** = `b8979ad2`（判定表 68 行、22 张实拍、并排页 22 行/41 张原图）；
> - **(b) 当前主线** = `d9d1ffcd`，相对 (a) 新增 **迁移 0235 + 关系表 `business_object_release_publication`**（改变卡片 `publishStatus` 的派生口径）与 CI selective。
>   签认单 §4/§6 已把 D-B01-01 记为「已修（B1 关系表 + 迁移 0235）」⇒ **签认范围已含 0235**，
>   但 §6「候选 SHA」栏仍写 `b8979ad2`、§1 环境表仍写迁移 **0234** ⇒ 签认单**内部不自洽**（见 §3.3）。

### 2.2 已有有效决定清单（**不重复申请**）

| # | 决定 | 依据 | 日期 | 本包处置 |
|---|---|---|---|---|
| D1 | **样板版本锁定**（候选 `b8979ad2`，68 行 = 67 PASS + 1 用户决定不修） | 签认单 §6 :86 | 2026-12-30 | 引用，不重新申请 |
| D2 | **全站 UI 迁移（UI-V14）开启** | 签认单 §6 :88 | 2026-12-30 | 引用，不重新申请 |
| D3 | **C01-g（分组首排 274px）暂时保持**，不收紧 | 签认单 §6 :89；§4 表 | 2026-12-30 | 引用；**不得重复整改** |
| D4 | **D-B01-01 已修**（B1 关系表 + 迁移 0235） | 签认单 §6 :90；§4 表 | 2026-12-30 | 引用（复核见 §5.4） |
| D5 | **DEV-17 保留中文、不做本地化**（英文态叶标签/数据域名） | `UI-V15.md` §5.0/§7.2/§9；签认单 §3/§4 | 2026-12-29 / 12-30 | 引用；**记为「用户决定不修」，不是待办** |
| D6 | **DEV-10 页标题「业务对象管理」**（页标题 + 导航叶标签同文案） | `UI-V15.md` §7.1；#400 | 2026-12-30 | 引用；已闭合，不再是待裁定项 |
| D7 | **发布语义方案甲**（任一 ACTIVE ⇒ PUBLISHED；域优先于全局） | `decision-publish-semantics.md` §5（**2/2 签署齐全**：发布负责人 + 业务负责人，均为 孙启琳，2026-12-30） | 2026-12-30 | 引用，不重复申请 |
| D8 | **NAV-07 存量菜单迁移已在 5433 执行**（`batchId=20261229T082612-bf61c9`；84→125 行） | `docs/nav/evidence/NAV-07-5433-target-snapshot.md` §6 | 2026-12-29 | 引用（实测复核见 §5.3） |

### 2.3 三处签署栏空白 —— **分列**（不合并成一句）

来源：`docs/nav/evidence/UI-V15-G1-签认单.md` §5「签认」表（:72–78）。三行**互相独立**、结论与依据**各不相同**：

| # | 角色（签认单行号） | 现状（逐格） | 缺什么 | 仓内已有依据 | 本包动作 |
|---|---|---|---|---|---|
| **S1** | **业务负责人**（:76） | 姓名空 · 结论「PASS / FAIL / BLOCKED」**未选** · 日期空 · 签名/依据空 | 缺**具名签署**与**已选结论** | §6 已记「已签认（用户 2026-12-30）」；同日《发布语义决定书》§5 署名「孙启琳」兼业务负责人 | **不代签**。建议主控按 §6 把该栏回填为「已签认 / 2026-12-30」，姓名依据须由该角色本人确认或经主控授权流程回填 |
| **S2** | **维护者**（:77） | 姓名空 · 结论未选 · 日期空 · 签名/依据空 | 缺**维护者本人签署**与日期；签认单全文**未出现任何维护者姓名** | **无**（仓内检索不到任何维护者签署记录） | **不代签、不推定**（不得由执行者或 AI 补签）。结论：**待补签**，由主控指派维护者本人签署 |
| **S3** | **环境与数据**（:78） | 姓名空 · 结论「可用 / 不可用」**未选** · 日期空 · 签名/依据空 | 缺**可用性判定**与签署人 | §1 环境表（隔离 5180/18000、PG 5434 `qa_metadata_test_ui06`、共享栈 5173/8000/5433、开关 `ENABLE_NAV_CENTERS=true`）+ 探活 200 + 真实库真实数据；§1 记 alembic **0234**，而 5433 现状为 **0235**（`d9d1ffcd`） | **不代签**。事实齐备（见 §5.4），但「可用 / 不可用」的判定与签署须由授权角色作出；建议主控回填时把 §1 的 **0234 → 0235** 一并更正 |

> 三栏的空白**性质不同**：S1 是「已有决定但未落到栏目」；S2 是「真空白、无任何依据」；
> S3 是「事实齐备但缺判定与签署」。**合并成「三栏待签」会掩盖 S1 已有有效决定这一事实。**

### 2.4 九键结论复核（`01_代码基线与第三批移交.md:29`）

结论：**属实**。`frontend/src/i18n/zh-CN.ts` 与 `frontend/src/i18n/en-US.ts` 的 `businessObject` 顶层块下均存在：

| 键路径 | zh-CN | en-US |
|---|---|---|
| `businessObject.columns.responsibility` | ✅ | ✅ |
| `businessObject.colHint.status` | ✅ | ✅ |
| `businessObject.colHint.responsibility` | ✅ | ✅ |
| `businessObject.group.label` / `.none` / `.type` / `.department` / `.user` / `.unassigned` | ✅ ×6 | ✅ ×6 |

⇒ C01 **仅做运行回归**，不得重复实现。

## 3. 主表 vs 签认单 —— **仍矛盾**（4 处，全部在 `UI-V15.md`）

`#403` 把签认单**新建**进 main，同时**未**同步 `UI-V15.md` 的状态层 ⇒ 矛盾**至今仍在**。
本包**只出校正结论与建议 diff，不改这两个文件**（D 线主表归主控）。

### 3.1 矛盾点（逐行）

| # | 文件:行 | 现文（摘） | 冲突对象 |
|---|---|---|---|
| **M1** | `docs/nav/evidence/UI-V15.md:3` | `> 状态：**改后实拍完成 ⇒ WAIT_USER**（…未明确确认前不推广、不锁样板）` | 签认单 :86「已签认 … 样板版本锁定」 |
| **M2** | `docs/nav/evidence/UI-V15.md:453` | §8 BLK-05 行：`用户（G1）尚未对**改后**这一版做首验确认 \| **WAIT_USER** \| **流程阻断**` | 同上 |
| **M3** | `docs/nav/evidence/UI-V15.md:488` | §10 下游接收人行：`…⇒ **首验**。按任务书 §3.2/§5，**未获明确确认前保持 WAIT_USER，不推广、不锁样板**` | 同上 |
| **M4** | `docs/nav/evidence/UI-V15.md:552` | §12 候选与确认表：`\| G1 状态 \| **WAIT_USER**（待用户对 b8979ad2 这一版明确确认推广…） \|` | 同上 |

### 3.2 **不**矛盾的部分（数据层已一致，无需改）

| 维度 | 实测 | 结论 |
|---|---|---|
| §5 判定表行数 | 68 行（§5.1 6 / §5.2 6 / §5.3 9 / §5.4 8 / §5.5 4 / §5.6 11 / §5.7 14 / §5.8 3 / §5.9 7） | ✅ |
| 判定结果分布 | **67 PASS + 1「用户决定保留中文（不修）」**（唯一非 PASS = §5.7 第 51 行 DEV-17） | ✅ 与签认单 §6「67 PASS + 1 用户决定不修」一致 |
| 签认单 :4 抬头 | 「判定表与逐项实测值：…（§5.1–§5.9 判定表 **68 行**）」 | ✅ 与主表一致（#403 已把三处口径统一为 68） |
| 签认单 §3/§4/§5.9 | DEV-01…DEV-20 20 项、274px 例外、0235 | ✅ 与主表 §5.0/§7/§8 一致 |

⇒ **矛盾只在「状态层」（谁签了、签没签），不在「判定层」（测了什么、结论是什么）。**

### 3.3 建议 diff（**由主控执行；本包不改**）

> 原则（任务书 §1「保留历史状态并追加当前结论」）：**不删历史状态**，改为「历史状态（保留）+ 当前结论」并列。

**`docs/nav/evidence/UI-V15.md`**

```diff
--- a/docs/nav/evidence/UI-V15.md
+++ b/docs/nav/evidence/UI-V15.md
@@ -3 @@
-> 状态：**改后实拍完成 ⇒ WAIT_USER**（按任务书 §3.2 / §5：首验交用户；用户未明确确认前不推广、不锁样板）
+> 状态：**已签认**（用户 2026-12-30）⇒ **样板版本锁定**；全站 UI 迁移（UI-V14）开启。
+> 依据：`docs/nav/evidence/UI-V15-G1-签认单.md` §6。
+> 历史状态（保留）：2026-12-30 签认之前本行为「改后实拍完成 ⇒ WAIT_USER」（按任务书 §3.2 / §5）。
@@ -453 @@ (§8 剩余阻断 BLK-05)
-| **BLK-05** | 用户（G1）尚未对**改后**这一版做首验确认 | **WAIT_USER** | **流程阻断**：任务书 §3.2/§5 明示，未获明确确认前不推广、不锁样板 |
+| **BLK-05** | 用户（G1）对**改后**这一版的首验确认 | **已闭合**（2026-12-30 用户签认，见 `UI-V15-G1-签认单.md` §6） | —（历史：签认前为 WAIT_USER / 流程阻断） |
@@ -488 @@ (§10 下游接收人 · 用户行)
-… ⇒ **首验**。按任务书 §3.2/§5，**未获明确确认前保持 WAIT_USER，不推广、不锁样板**；确认时需记录**确认原话、日期、候选 SHA（`b8979ad2`）与截图路径**。
+… ⇒ **首验（已完成）**。用户已于 **2026-12-30 确认**（依据 `UI-V15-G1-签认单.md` §6；候选 SHA `b8979ad2`；截图路径 `docs/nav/ui/shots/v13-after/**`）⇒ **样板版本锁定**，UI-V14 推广已开启。
@@ -552 @@ (§12 候选与确认 · G1 状态行)
-| G1 状态 | **WAIT_USER**（待用户对 `b8979ad2` 这一版明确确认推广；确认时记录确认原话、日期、候选 SHA、截图路径） |
+| G1 状态 | **已签认**（2026-12-30，用户；候选 `b8979ad2`）⇒ **样板版本锁定**；UI-V14 开启（依据：`UI-V15-G1-签认单.md` §6） |
```

**`docs/nav/evidence/UI-V15-G1-签认单.md`**（环境版本自洽；签署栏**由主控按授权流程回填**，本包不代签）

```diff
@@ -1 §1 候选版本 @@
-| 后端 | `qa-system-backend:nav-1229`（含迁移 0234） |
-| 共享栈 | `5173` / `8000` / `5433 qa_metadata`（alembic 0234、`ENABLE_NAV_CENTERS=true`） |
+| 后端 | `qa-system-backend:nav-1229`（含迁移 **0235**；5433 已应用并复核，见 `d9d1ffcd`） |
+| 共享栈 | `5173` / `8000` / `5433 qa_metadata`（alembic **0235**、`ENABLE_NAV_CENTERS=true`） |
+| 样板实拍版本 | `b8979ad2`（22 张原图 + `docs/nav/ui/run-v13-after.json`；**0235 之后未重新实拍**） |
```

## 4. 三本账 —— **分账**（不得混记）

| 账 | 对象 | 口径 | 数字 | 归属文件 | 本包动作 |
|---|---|---|---|---|---|
| **账 ①：判定账** | 样板页 `/business-objects` 的**逐项视觉/交互判定** | 68 **判定行** = §5.1–§5.8 的 61 行 + §5.9 的 C01 七项 ⇒ **67 PASS + 1 用户决定不修** | 68 行 | `docs/nav/evidence/UI-V15.md` §5 | 只引用 + 校验行数/结果分布（已复核一致） |
| **账 ②：推广账** | 七中心全站**推广场景范围** | 76 **场景** = 68 菜单码场景 + 8 上下文场景（`state.*`） | 76 行 | `docs/1230/…/03_七中心路由与验收矩阵.csv`（另 09 表 19 行、10 表逐视口） | 只引用 + 校验 68/8 拆分与路径一致性 |
| **账 ③：路由基线账** | 菜单/路由**基线契约** | 68 **菜单码** + 7 中心 + 34 分组 + 3 投影 + 3 退役 + 9 条默认落地规则 + P-01～P-06 未决 | 68 码 | `docs/nav/menu-map.json`、`backend/app/nav/nav_config_v1.json`、`menu_config` 表 | 核对（见 §5） |

> ⚠️ **账 ① 与账 ③ 都出现「68」，但含义完全不同**（68 判定行 vs 68 菜单码），**纯属数字巧合**。
> 任何「68/68 一致 ⇒ 可互证」的推断都是错的。判据：判定行有「判定点 + 改前实测 + 改后实测 + 证据」四列；菜单码有「path + center + group + 视角 + 开关 + 隐藏 + 处置」字段。

### 4.1 账 ② 的 76 场景拆分（本包实测）

| 段 | 行数 | 内容 |
|---|---|---|
| 菜单码场景 | **68** | 码集与 `menu-map.json` 的 68 items **完全相同**，路径**零差异** |
| 上下文场景 | **8** | `state.directory`(/applications) · `state.workspace`(/procurement) · `state.answer`(/chat) · `state.grant`(/admin/roles) · `state.detail`(/business-objects/:code) · `state.draft`(/ontology?tab=drafts) · `state.preview`(/preview) · `state.designer`(/admin/ai-applications) |

`03` 表的「静态隐藏」列标注 **7** 码 = 基线有效隐藏 7 码（seed 口径）；「原开关」列标注 **3** 码（`ENABLE_AI_APPLICATIONS` ×1、`ENABLE_AGENT_ORCHESTRATION` ×2）。

## 5. 路由基线核对（只引用已完成项的原证据，不重做）

### 5.1 递归接口与关闭回退（原证据引用）

| 项 | 原证据 | 当前实现（复核） |
|---|---|---|
| 递归导航接口 | NAV-02（`docs/nav/evidence/NAV-02.md` :15,:17,:18,:101） | `backend/app/api/v1/menu_config.py:84` `GET /menu-config/navigation`；`backend/app/services/nav_service.py`（`_buildCenters`/`_buildGroups`/`_attachPages`/`_collectWarnings`）；任意深度祖先链（`leaf_codes` 三级截断已修） |
| 关闭回退（后端） | NAV-01 §5「新开关 `ENABLE_NAV_CENTERS`，默认 `false`；关闭时新接口 404 `NAV_CENTERS_DISABLED`」 | `backend/app/config.py:383` `enableNavCenters`（默认 `false`）；`menu_config.py:98` `detail={"code":"NAV_CENTERS_DISABLED"}`；异常 500 `NAV_INTERNAL_ERROR`（`menu_config.py:106`） |
| 关闭回退（前端） | NAV-01 §5「前端收到 404 回退旧壳（旧接口），5xx/网络错误显式错误+重试，不静默回退」 | 测试：`frontend/src/tests/navigationContract.test.ts:194`（404 经 httpClient 归一化后回退旧壳）、`AppLayoutCentersExtra.test.tsx:150,175,195`、`AppLayout.test.tsx:24`、`brandingRender.test.tsx:26` |
| **/home 与 /chat 默认入口** | `menu-map.json` `defaultPageRules[0]`（D1） | `frontend/src/navigation/centerNavigationAdapter.ts:314-328` `resolveDefaultLandingPath`：**`item.home` → `/home`；否则 `item.chat` → `/chat`；否则首个有效 global 叶；否则采购 workspace 优先级；否则首个 utility**。`frontend/src/components/common/DefaultLandingRedirect.tsx`：loading/legacy 态先落 `/home` 并带 `fromRoot`，新导航到达后由外壳纠正 |

### 5.2 基线记录与实测（结论见 `verification.md`）

| 项 | 基线记录 | 实测（HEAD `d9d1ffcd`） |
|---|---|---|
| 68 唯一码 | `menu-map.json.baseline.uniqueItemCodes = 68` | ✅ 一致（`nav_config_v1.json` leaves 68、seed 65+可选 3=68、03 表 68 行，三方码集与路径**零差异**） |
| 7 中心 / 34 分组 | `menu-map.json` | ✅ 一致（`nav_config_v1.json` centers 7 / groups 34） |
| 3 投影 / 3 退役 | `menu-map.json` | ✅ 一致（`06_投影与停用项复核.csv` 亦列 3+3） |
| 基线有效隐藏 7 | `menu-map.json.hiddenSummary` | ✅ seed 自隐藏 7 逐码一致 |
| 实际前端路由 | NAV-01 §2.4「68 路径全覆盖 + 2 重定向 + 13 额外 App 路由」 | ✅ 68 路径全部命中；退役 3 条**仍未回前端**；额外路由 15 条（13 旧 + 2 新） |

### 5.3 存量库（5433）只读实测

`docs/nav/evidence/NAV-07-5433-target-snapshot.md` §6 记录：5433 已执行 NAV-07 迁移
（`batchId=20261229T082612-bf61c9`，`menuRows 84 → 125`），开关 `ENABLE_NAV_CENTERS=true`
（在 gitignore 的 `docker/.env`）。本包**只读 SELECT** 复核（`tools/check_live_menu_q4d02.py`，exit 0）：

| 项 | 实测（5433 `qa_metadata`） |
|---|---|
| `alembic_version` | **0235** |
| `menu_config` | **125 行** = 7 `center.*` + 34 `group.*` + 71 叶 + 13 旧制根 |
| 基线 68 码 | **全部在库**，路径**零漂移** |
| 超出基线的叶码 | 仅 3 个退役墓碑（`item.reports` / `item.supplier360` / `item.supplierRisk`），**均 `visible=false`、未 DELETE** |
| `item.aiapplication`（旧单数码） | **ABSENT**（已改名并入 `item.aiApplications`） |
| 有效隐藏（基线 68 码内，含祖先） | **17**（基线 7 + 存量另隐藏 11；`item.procurementBindings` 存量可见而 seed 隐藏） |
| admin 有效叶码 | 68 − 17 = **51** |
| `permission_grant` / `user_menu_favorite` | 96 行 / 26 行（与快照 §2 一致，未被迁移改动） |

### 5.4 签认单 §1 环境版本核对

| 项 | 签认单 §1 现文 | 实测现状 | 处置 |
|---|---|---|---|
| 后端镜像 | `qa-system-backend:nav-1229`（含迁移 **0234**） | 迁移文件 `0235_business_object_release_publication.py` 已随 #403 进 main；5433 已应用 0235 | 建议更正为 0235（建议 diff 见 §3.3） |
| 共享栈 alembic | **0234** | 5433 实测 **0235** | 同上 |
| 样板实拍 | 候选 `b8979ad2` | ✅ 实拍仍为 `b8979ad2`（`run-v13-after.json`） | 无需改；建议补一行说明「0235 后未重拍」 |
| 部署顺序约束 | 未记 | `d9d1ffcd` 记录：现役后端镜像 alembic head 仍是 0234 ⇒ 换镜像前重启会 `Can't locate revision '0235'` | 登记为**遗留**（见 `verification.md` §6） |

## 6. 本包发现的缺陷 / 漂移（登记，不在本包修）

| 编号 | 内容 | 证据 | 责任 | 处置 |
|---|---|---|---|---|
| **DEF-Q4D02-01** | `docs/nav/tools/verify_nav_baseline.py`（NAV-01 基线校验工具）在 HEAD **exit 1**（`KeyError: 'SECTIONS'`）⇒ **自 2026-12-28 起该「基线校验记录」已不可复现** | 本包实跑：exit 1，traceback 见 `verification.md` §3；根因 `bb657e10`（#349 NAV-07，2026-12-28）把 `seed_menu_config.py` 的 `SECTIONS` 改名为 `LEGACY_SECTIONS` 并新增 `CENTERS`/`GROUPS` | Q4-D10 / NAV-01 主责 | **本包未改该工具**（他人主责文件 + 「已完成不重做」）。本包提供**只读替代** `tools/check_nav_baseline_q4d02.py`（exit 0，覆盖同一批断言），建议 D10 把替代工具并入索引或在原工具上补兼容 |
| **DRIFT-Q4D02-02** | `03` 表「静态隐藏」列按**基线 7 码**；5433 存量实测**有效隐藏 17 码**（多 11 码；另 `item.procurementBindings` 存量可见而 seed 隐藏） | §5.3 实测 | B09 / C07 / D09 | **口径提示**，非缺陷：推广矩阵在现场核验时须按**存量库口径**取有效叶码，不能直接用基线 7 条 |
| **DRIFT-Q4D02-03** | `decision-publish-semantics.md:4` 抬头写「签署**部分完成**（一栏已签、一栏待相应角色）」，同文件 `:49` 写「签署状态：齐全（2/2）」⇒ **抬头与正文自相矛盾** | 实测 | B01-F1 主责 | 建议抬头改为「签署齐全（2/2）」；**本包不改**（他人主责文件），只登记 |
| **DRIFT-Q4D02-04** | `Harness/changes/2026-12-29-v10-a01-ui-nav-visual/*` 仍写「DEV-10 WAIT_USER」「D02（UI-G1 仍 WAIT_USER）」 | 实测 | D10（索引层） | **不改写历史运行**（01 文档：「历史报告中的 open、迁移号和待签状态只作时间点记录」）；建议在 Q4 索引层标注已被 #400/#403 取代 |

## 7. 本包边界与不做的事

| 不做 | 理由 |
|---|---|
| 不改 `docs/nav/evidence/UI-V15.md` / `UI-V15-G1-签认单.md` | D 线主表归主控统一改；本包只出校正结论与建议 diff |
| 不代签 S1/S2/S3 任一栏 | 硬规则：缺正式签署不得代签 |
| 不重复申请 D1–D8 已有有效决定 | 硬规则：已有有效决定不重复申请 |
| 不重做 NAV-01/02/03/07 的实现与取证 | 「已完成不重做，仅补证据项不改产品」 |
| 不写 5433 | 硬规则；本包对 5433 只跑 SELECT |
| 不合并、不推 main、不开 PR | 硬规则 |
| 不把「用户决定不修（DEV-17）」写成待办 | 硬规则 |
