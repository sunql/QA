# Q4-C07 · summary ｜ 双视角及采购五场景真实业务联调

**状态：DONE_WITH_CONCERNS**
**候选**：`fd452d36`（抢救提交：工具 + 证据）→ 本提交（六件套 + 本包补验证据）
**分支**：`feat/q4-c07-dual-view-po` ｜ **基点**：`84167252`（第四批 W0 Wave 1 四包证据）
**性质**：**仅补验收证据**（不改产品代码 / 不改迁移 / 不改 CI 面 / 不代签 / 不发布 / 不合并 / 不推 main / 不开 PR）

---

## 1. 一句话结论

**双视角与采购五场景的现场证据已补齐**：8 身份在同一资产 `SUPPLIER` 上读到**完全一致的 620 字段**（唯一差异是 `editable` 18/0），双视角在**同一资产路径**上切换（不复制实体），采购五场景 ①–⑤ **全部取得预期回执**（含本包补做的撤权实验）；**存量口径**已按 5433 实测锁定（**17 码隐藏 / admin 有效叶 51**），与 03 表基线的 7 码口径**存在 12 码差异，已逐码归因**。
**未解决的**是**平台侧缺口**：采购/只读/业务签核**角色不存在**（`roles` 只有 `admin`/`user`）、**两个真实应用不存在**（`ai_application_grant` 0 行）、待到货 **422 是 fail-closed 的正确拒绝**（源表无行状态列）。

## 2. 核心结论（按交付项）

### 2.1 双视角（NAV-05 现场核验）

| 结论 | 证据 |
|---|---|
| **读侧不裁剪**：8 身份在 `SUPPLIER` 上读到**同一 620 字段、字段值逐行一致**（11 个属性全等） | `02-read-probes.json` → `fieldMatrix.rows` |
| **写侧唯一差异 = `editable`**：admin **18** 个可写字段（全部属 `DWD_AP_INVOICE_DTL`），其余 7 身份 **0** 个 | 同上，逐行 diff |
| **同一资产切换不复制实体**：`/ontology?perspective=business` → **`/ontology?perspective=technical`**（路径保持同一资产，仅换参数） | `shots/perspective/07-browser-perspective-switch.json`（本包新增） |
| **单视角隐藏切换器、双视角显示且默认业务、无权空壳** | `shots/06-browser-shell.json` |
| **写边界全链路**：白名单保存 200 / 技术键同提未覆盖 / 越权 403 ×3 / 锁版 409 `REVISION_CONFLICT` / 回滚 `restored=true` | `04-write-boundary.json` |
| **未授权访问全部拒绝**：对象详情 403「无权访问该业务对象」×7；催货草稿 403 ×7；采购绑定 403 ×7 | `02-read-probes.json` 状态矩阵 |

### 2.2 采购五场景（NAV-R05 §4.4）—— 逐场景「能不能进 / 进得去吗 / 数据对不对 / 回执」

| 场景 | 能不能进 | 进得去吗 | 数据对不对 | 回执 |
|---|---|---|---|---|
| ① **仅催货**（`po_chase`） | ✅ `/procurement` 根自动重定向到 `/procurement/chase`；工作区导航**只有** `item.procurementChase` | ✅ 200，催货表头渲染 | ⚠️ **对 `po_chase` 为空**（`chase/drafts` 对非 admin **403**）；**admin 同接口 200、10 条真实数据** ⇒ 数据本身正确，是**身份闸门** | 卡片「已授权子功能 **1** 项」；直达 `/procurement/copilot` ⇒ **`procurement-workspace-out-of-scope`** |
| ② **仅运行**（`po_run`） | ✅ 默认落 `/procurement/copilot`；导航 = Copilot + 待到货 | ✅ 两子页均 200 | ⚠️ **待到货明细 0 条**（`summary`/`lines` 一律 **422 `BINDING_MISSING_STATUS`**，fail-closed 正确拒绝）；**到货跟踪可用**（200，`totalLines=18678`/`totalOrders=4099`/`orderArrivalRate=85.46`/`allArrivedOrders=3503`） | 卡片「**2** 项」；直达 `/procurement/chase` ⇒ **out-of-scope** |
| ③ **仅设计**（`po_design`） | ✅ `/admin/ai-applications` 可达；目录**只有设计入口** | ⚠️ 页面框架渲染，但 `GET /ai-applications` 非 admin **403「需要管理员权限」** ⇒ **只读内容不可用** | `ai_application_grant` **0 行** ⇒ 应用目录**空** | 目录**无采购卡片** ✅；`/procurement` ⇒ **`procurement-workspace-redirect-no-access`**；子页 ⇒ **`procurement-workspace-no-access`** |
| ④ **无权**（`noauth`） | ❌ 采购域进不去：`centers=[]`、有效叶 **0** | ❌ 采购子页 **`procurement-workspace-no-access`** | N/A（无采购授权）；`/business-objects` 列表 200、详情 403 | 壳层「**暂无授权菜单**」；**与加载失败可区分**（失败走显式错误+重试分支，无权走空态分支） |
| ⑤ **撤权**（本包补做） | ✅ **部分撤权**（`po_run` 撤 pending-delivery）后：卡片 2→**1**、导航只剩 Copilot、**收藏只剩 Copilot** | ✅ 直达 `/procurement/pending-delivery` ⇒ **`procurement-workspace-out-of-scope`** 且**无 `aria-current`** | 撤权叶彻底消失 | ⚠️ **全量撤权**（`po_chase`）⇒ 导航**零叶**、收藏 `{"codes":[]}`、直达被撤权路径显示**壳层空态「暂无授权菜单」**（工作区组件未挂载 ⇒ **看不到** out-of-scope 横幅）；**两者都不越权**，呈现路径不同（已登记） |

### 2.3 功能开关联调（NAV-06）

| 结论 | 证据 |
|---|---|
| `ENABLE_NAV_CENTERS=true` ⇒ 新接口 200，admin 有效叶 **51**（**存量口径**），新接口与 legacy 叶集**一致**（无投影偏差） | `01-nav-matrix.json`、`03-nav-drift.json` |
| `ENABLE_NAV_CENTERS=false` ⇒ 新接口 **404 `NAV_CENTERS_DISABLED`**，**旧接口 200**，浏览器七中心栏不出现并**回落旧菜单**，应用目录与采购卡片仍可用 | `logs/toggle-nav-centers.log`、`shots/navcenters-off/` |
| 采购卡片按**授权叶**计数（1 / 2 / 0 / 5），采购七条旧路径在授权内**原样可达** | `shots/05-browser-walkthrough.json` |
| **设计与使用权限互不推导**（仅设计有入口无采购卡；仅运行有采购卡无设计入口） | 同上 |

### 2.4 存量口径（硬要求）

| 口径 | 静态隐藏 | admin 有效叶 |
|---|---:|---:|
| 03 表基线 | **7** | 61 |
| **5433 存量实测（本包口径）** | **17** | **51** |

**差异归因**：① 6 码 seed 隐藏且存量隐藏（一致）＋ ② **11 码 seed 可见但存量隐藏**（`VISIBLE_CHAIN_FALSE`：dataQualityGenerate/Report/RuleParams、kpiGovernance、opsDashboard、researchCompare/Session、retrievalEval、wikiGraph/Import/Pages）＋ ③ **1 码 seed 隐藏但存量可见**（`item.procurementBindings`）。
**行为侧印证**：`user_biz` 直授含 `item.kpiGovernance`、`user_tech` 直授含 3 个 dataQuality 子页，但这些叶**在导航中不出现** ⇒ 11 码差异在行为侧被完整复现。
**5433 ↔ 隔离克隆库逐码一致**（`visible`、总行数 125、`visible=false` 22、alembic 0235、193 表）⇒ 结论**可直接迁移到 5433**。

### 2.5 两条已知缺口（不是本包缺陷）

| # | 事实 | 定性 |
|---|---|---|
| G1 | 待到货 `summary`/`lines` 一律 **422 `BINDING_MISSING_STATUS`**（8 身份同值，`missing` 长度 1） | **fail-closed 的正确拒绝**（源表无行状态列 ⇒ 无法排除关闭行）；**未绕开、未记成缺陷** |
| G2 | 启动时 `采购本体绑定 seed 失败`：`DWD_PURCHASE_ORDER_DTL` 缺 `['LINE_STATUS','ORDER_STATUS','STATUS_CODE','ORDER_LINE_STATUS']` | **既有缺口**（5433 既有数据状态）；**只留档，未修** |

## 3. 核查摘要（可复核）

| 范围 | 结果 |
|---|---|
| 身份数 | **8**（管理员 / 仅业务 / 仅技术 / 双权 / 无权 / 仅催货 / 仅运行 / 仅设计） |
| 只读探针 | **11 个 × 8 身份 = 88 个真实读数**（HTTP 状态 + 响应体） |
| 字段矩阵 | **620 行 × 8 身份**逐行比对（唯一差异 `editable`） |
| 导航叶核算 | **68 叶逐叶**有效/排除判定（含排除原因） |
| 浏览器取证 | **8 身份 × 8 页**遍历 + 壳层观测 + **本包 3 组补充**（撤权 ×2、开关关闭态、同资产视角切换） |
| 实拍截图 | **64 张**（前代理 58 + 本包 6） |
| 写入 | **1 次**（隔离库对象字段白名单保存）＋ **2 次撤权/复权**（隔离库授权）⇒ **已全部复原** |
| 5433 | **只读 SELECT**，零写入 |
| pytest | **未运行**（本包不新增测试文件，不动 CI 分片面） |

## 4. 逐项验收登记（`05_验收规则与证据模板.md` 模板）

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| NAV-05：四身份同一资产切换与字段权限 | 候选 `fd452d36` + 本提交；隔离栈 8017/5177 | 角色码仅 `admin`/`user`；数据版本 = 5433 克隆（alembic 0235 / 193 表） | `GET /object-workbench/SUPPLIER` × 8 身份 ⇒ 期望字段集合一致、仅 `editable` 不同；双视角切 technical ⇒ 期望同资产路径 | 620 行逐行一致（`editable` 18/0）；`/ontology` 路径保持不变 | `verification.md` §1.1/§1.2/§1.6；`shots/perspective/` | **PASS** ｜ 复验条件：换任一 `qa_metadata_test*` 副本重跑 §8 命令 |
| NAV-06：采购单卡、原路径及功能开关联调 | 同上 | 同上 | 采购卡片按授权叶计数；`ENABLE_NAV_CENTERS` 新旧接口双态 | 卡片 1/2/0/5 项；新接口 false 态 **404 `NAV_CENTERS_DISABLED`**、旧接口 **200**、浏览器回落旧菜单 | `verification.md` §3 | **PASS** |
| NAV-R05 §4.4 ①–⑤：五场景 + 开关 + 直接 API | 同上 | 同上 | ①仅催货 ②仅运行 ③仅设计 ④无权 ⑤撤权 | ①–④ 全部命中；**⑤ 本包补做**：部分撤权命中 `out-of-scope`、收藏不残留 | `verification.md` §2.1/§2.2；`shots/revoke-po-run/` | **PASS**（⑤-B「零叶时呈现壳层空态」已登记为差异，见 C3） |
| NAV-R07：补四身份和采购五场景原始记录 | 同上 | 同上 | 四身份 + 五场景原始记录 | 88 探针读数 + 620 字段矩阵 + 68 叶核算 + 浏览器遍历**已落盘** | `evidence/01`–`04` + `shots/` | **部分 DONE**：原始记录已齐；**「交 `docs/nav/evidence/NAV-R07.md`」未做**（C7） |
| D04：两应用三端六回执，采购零写入零外发 | — | — | 采购零写入零外发 | **零采购写入、零外发**；六回执属 D06 | `verification.md` §2.6 | **部分 DONE**（零写入已核；六回执**不在本包**） |
| UI-V04：二级菜单与唯一当前视角（归 C01） | 同上 | 同上 | 二级栏叶码 / 当前视角 | 已观测 `secondaryNavItems` / `activePerspective`（**未下裁决**） | `shots/06-browser-shell.json` | **引用**（归 C01） |
| UI-V10：工作台双视角保留上下文、普通用户无建模入口（归 C02） | 同上 | 同上 | 普通用户无建模写入口 | 普通用户 `editable=0`、`canEditFields=false` ⇒ **无建模写入口** | `verification.md` §1.2/§1.4 | **部分取证**（上下文保留项归 C02） |
| UI-V11：目录与管理分开、设计运行授权互斥（归 C03） | 同上 | 同上 | 设计/使用互不推导 | 仅设计身份**有设计入口、无采购卡**；仅运行身份反之 | `verification.md` §2.1 场景②③ | **取证**（归 C03） |
| 存量口径硬要求：按 5433 存量口径核验 | 同上 | 同上 | 期望 admin 有效叶 **51**、隐藏 **17** | 实测 **51 / 17**，17 例排除原因全为 `VISIBLE_CHAIN_FALSE`；5433 只读复核**逐码一致** | `03-nav-drift.json`；`baseline.md` §3.1 | **PASS** |
| 任务书 §2：恢复测试资产并复核版本 | 同上 | 同上 | 字段复原 + 授权复原 + 5433 零写入 | `restored=true`；两轮撤权**已复权**，8 身份直授集合与基线**逐条一致**；5433 零写入 | `verification.md` §6；`rollback.md` §2 | **PASS** |
| 任务书 §2：缺证记待验并指明补验条件 | 同上 | 同上 | 待验逐条登记 | **8 条待验**（U1–U8） | `verification.md` §7 | **DONE** |
| 任务书 §2：更新 02 台账 / 交 NAV-R07.md | 同上 | 同上 | 台账回填 + 交接文件 | **未做**（多包共用 SSOT 文件，避免抢占） | `summary.md` §6 C7 | **待统筹/D09 处理** |

## 5. 交付物清单

```
Harness/changes/2026-12-31-q4-c07-dual-view-po/
├── baseline.md      基线：git/环境/隔离栈理由/5433 只读/存量口径差异/身份矩阵/脱敏自查
├── design.md        验证设计：判据表 C1–C26、身份与授权设计、写边界设计、已知不确定项 U1–U6
├── tasks.md         任务书 §1/§2 逐条落地 + 历史边界 8 项处理 + 自建工作项 + 纪律自查
├── verification.md  实测：双视角 / 采购五场景 / 功能开关 / 存量口径 / 已知缺口 / 恢复复核 / 待验
├── rollback.md      本包回退（无产品变更）+ 隔离库复原 + 口令重置披露 + 失败现场保留
├── summary.md       本文件
├── evidence/
│   ├── 01-nav-matrix.json / 02-read-probes.json / 03-nav-drift.json / 04-write-boundary.json   （前代理，未改）
│   └── shots/
│       ├── 05-browser-walkthrough.json / 06-browser-shell.json + 58 张实拍          （前代理，未改）
│       ├── 06-browser-revoked.json + revoked__*.png                                  （本包：全量撤权）
│       ├── revoke-po-run/06-browser-revoked.json + revoked__*.png                    （本包：部分撤权）
│       ├── navcenters-off/06-browser-navcenters-off.json + navcenters-off__*.png      （本包：开关关闭态）
│       └── perspective/07-browser-perspective-switch.json + perspective__*.png       （本包：同一资产视角切换）
├── logs/
│   ├── seed-failure-8017.log    采购本体绑定 seed 启动失败（脱敏）
│   └── toggle-nav-centers.log   ENABLE_NAV_CENTERS 双态实测
└── tools/
    ├── q4c07_probe.py / q4c07_write_probe.py / q4c07_setup_identities.py          （前代理）
    ├── q4c07_nav_drift.py / q4c07_run_stack.sh / q4c07_browser.mjs               （前代理）
    ├── q4c07_revoke.py / q4c07_browser_v2.mjs                                   （本包：参数化，行为不变）
    └── q4c07_browser_perspective.mjs                                             （本包：新增）
```

**提交**：仅本目录（`git add Harness/changes/2026-12-31-q4-c07-dual-view-po/`）。
**不推 main、不开 PR、不代签任何签署栏、不自动合并或发布。**

## 6. concerns（如实登记，不代签）

| # | concern | 性质 | 状态 / 责任 |
|---|---|---|---|
| **C1** | **平台不存在采购角色 / 只读角色 / 五类业务签核角色**（`roles` 仅 `admin`、`user`）⇒ 本包的「采购角色 / 只读角色」**是用菜单直授制造的等价授权组合，不是角色码** | **平台侧缺口（待建角色）** | **待验**（U2）｜ 授权方案（P-06）/ 平台侧；建角色并有可登录身份后重跑 §1、§2 |
| **C2** | **两个真实应用不存在**（`procurement-readonly` / `production-plan-attainment`，`ai_application_grant` = **0 行**）⇒ 「应用授权」维度**无法核验** | **平台侧事实** | **待验**（U3）｜ 应用授权责任人 |
| **C3** | **撤权后「零叶」与「仍有其它叶」的呈现路径不同**：全量撤权 ⇒ 壳层「暂无授权菜单」，**看不到** `procurement-workspace-out-of-scope`（工作区组件未挂载）；部分撤权 ⇒ 正常显示 out-of-scope | **行为差异（不越权，但呈现不一致）** | 已登记 ｜ **待 D09/UI 侧确认**「零叶」是否应另有专门文案（U4） |
| **C4** | **待到货 422 的真实缺口是「入口可用性没算口径能力」**（入口可见但一进去就 422） | **用户已决定先不处理**；**不是本包缺陷**，也不是 fail-closed 的问题 | 用户决定 ｜ 本包只如实记录 |
| **C5** | **采购本体绑定 seed 启动失败** ⇒ 待到货 / 到货跟踪 / 基地过滤不可用（5433 既有数据状态） | **既有缺口**（非本包缺陷） | **待验**（U7）｜ 本体/采购绑定维护方；补齐 `DWD_PURCHASE_ORDER_DTL` 状态列属性后重跑 |
| **C6** | **非 admin 的 `canPublish=true` / `canQueryInstances=true` 仅测了返回值，未实测其行为** | **证据深度不足** | **待验**（U1）｜ Q4-D06 授权后实测 |
| **C7** | **`docs/nav/evidence/NAV-R07.md` 未新建、`02_四线派单与交付台账.csv` 未回填** | **交接口径**（避免与下游包抢同一 SSOT 文件） | **待统筹 / Q4-D09** 收口（U5、U6） |
| **C8** | **5433 上 10 个对象 `publishStatus` 全为「未知」**（`business_object_release_publication` 0 行 + 存量指针全空） | **B03-6 数据治理缺口**，非本包范围 | **待验**（U8）｜ 数据治理 / 发布负责人；本包无发布授权 |
| **C9** | **隔离库 8 个测试身份的口令被本包重置**（前代理口令未落盘 ⇒ 身份不可复现） | **主动披露的状态变更**（仅测试库） | 已复核复原 ｜ `rollback.md` §2.3 |
| **C10** | **本包用了隔离栈（8017/5177）而非共享栈（8000/5173）** | **有意的隔离**（共享栈 admin 口令非默认且本批无授权重置） | 已记录理由（`baseline.md` §2.1）｜ 5433 **零写入** |
| **C11** | **本次未运行任何 pytest**（本包仅补证据、不新增测试文件） | 有意的取舍（不改 CI 分片面） | 复核者若需回归，另按 CI 分片跑 |

## 7. 下游可启动范围

- **Q4-C04**（第一轮：数据中心与应用中心）：可引用 `evidence/01-nav-matrix.json`（admin 有效叶 51）、`evidence/shots/05-browser-walkthrough.json`（采购卡片与工作区实拍）、`shots/navcenters-off/`（开关关闭态回落）。
- **Q4-D09**（NAV 历史遗留收口与七中心联合验收）：可引用 `baseline.md` §3.1 的存量口径归因与 `verification.md` §5；`docs/nav/evidence/NAV-R07.md` 的正式交接仍**待收口**（C7）。
- **Q4-D06**（L1 采购与生产双应用三端联验）：本包已核「采购零写入零外发」；六回执、发布/查实例行为仍属 D06（C6、U1）。
- **Q4-B03 / D01**（授权与真值）：本包 8 身份的直授矩阵与「待建角色」结论可直接引用（C1）。
