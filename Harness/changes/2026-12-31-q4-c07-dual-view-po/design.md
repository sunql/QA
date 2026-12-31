# Q4-C07 · design ｜ 双视角及采购五场景真实业务联调（验证设计）

> 本包**不设计新实现**，只登记「要验证什么、怎么验证、判据是什么」。
> 判据来源 = 任务书 `C线/C07_双视角及采购五场景真实业务联调.md` + 历史边界项
> `docs/nav/evidence/NAV-05.md` / `NAV-06.md` / `NAV-R05.md`（§4.4 采购五场景）+ `03_七中心路由与验收矩阵.csv`。
> **不得自创阈值**（`05_验收规则与证据模板.md`）。

## 1. 验证对象与不可变边界

| 对象 | 路径 | 本包动作 |
|---|---|---|
| 七中心导航响应 | `GET /api/v1/menu-config/navigation` | 只读核验（8 身份） |
| 旧菜单接口 | `GET /api/v1/menu-config` | 只读核验（开关关闭态回退） |
| 业务对象工作台 | `GET /api/v1/object-workbench/SUPPLIER` | 只读核验（**620 字段逐字段**） |
| 业务对象详情 | `GET /api/v1/business-objects/{code}` | 只读核验（对象级 ACL） |
| 字段写面 | `PUT /api/v1/object-workbench/{code}/fields/{propertyId}` | **仅在隔离克隆库**做白名单保存 + 回滚（授权副本演练） |
| 采购五场景接口 | `/api/v1/procurement/{chase,copilot,pending-delivery,delivery-tracking,rfqs}` | **只读**（零写入零外发） |
| 采购绑定 | `GET /api/v1/procurement-bindings` | 只读 |
| 授权与收藏 | `permission_grant` / `user_menu_favorite` / `GET /api/v1/home/favorites` | 只读 + **隔离库内**撤权/复权演练 |
| 七中心外壳 | 前端 `/applications`、`/procurement/*`、`/home`、`/business-objects*`、`/object-workbench*` | 真实浏览器（Playwright，1440×900）取证 |

**明确不做**（任务书 §1 + 硬规则）：
- ❌ 不改产品代码（本包是「仅补证据」）
- ❌ 不改迁移、不改 `.github/workflows/`、不改 CI 基线文件
- ❌ 不写 5433（仅 SELECT）
- ❌ **不做任何真实采购写入/外发**（催货批准、取消、询价、SRM 发单一律不做）
- ❌ 不代签、不自动合并/发布、不推 main、不开 PR
- ❌ **不绕过 fail-closed**（422 `BINDING_MISSING_STATUS` 是正确拒绝，不当作缺陷、也不为做验收而绕开）
- ❌ **不硬造平台不存在的角色**（`roles` 只有 `admin`/`user` ⇒ 采购角色/只读角色记「待建角色」）

## 2. 判据表（逐条可核销）

### 2.1 双视角（NAV-05 历史边界项）

| # | 判据 | 期望 | 验证手段 | 证据落点 |
|---|---|---|---|---|
| **C1** | 四类账号在**同一资产**（`SUPPLIER`）上的**读侧字段可见性** | 8 身份读到的**字段集合与字段值一致**（视角/角色**不裁剪读**） | `GET /object-workbench/SUPPLIER` × 8 身份 ⇒ 620 行字段矩阵逐行比对 | `evidence/02-read-probes.json`（`fieldMatrix.rows`）、`verification.md` §1.1 |
| **C2** | **可写字段**的差异 | 仅 admin `editable=true`（**18** 个），其余 7 身份 `editable=false`（**0** 个）；`editable` 是**唯一**的逐字段差异 | 字段矩阵 8 身份逐行 diff | `verification.md` §1.2 |
| **C3** | 业务字段白名单 | `businessName`/`description`/`unit`/`allowedValues` 可写；`sourceColumn`/`dataType`（技术键）受保护 | 隔离库白名单保存 + 同值技术键同提 | `evidence/04-write-boundary.json` S1/S2 |
| **C4** | 技术字段越权拒绝 | 非 admin 提交（含技术键）⇒ **403 `PERMISSION_DENIED`「需要 admin 角色」** | user_biz / user_tech / noauth 三身份各一次 | `evidence/04-write-boundary.json` S3 ×3 |
| **C5** | 锁版冲突 | stale `expectedRevision` ⇒ **409 `REVISION_CONFLICT`**（回传 `currentRevision` + `current` 快照） | admin 用旧 revision 再提交 | `evidence/04-write-boundary.json` S4 |
| **C6** | 写后回滚 | 回滚后 `businessName` 复原为「供应商名称」 | admin 反向保存 + 读回 | `evidence/04-write-boundary.json` S5 / `readBack` / `afterRollback` |
| **C7** | capabilities 逐身份 | admin `canEditFields=true`；其余 `canEditFields=false` + `reasons` 非空 | 4 身份 `GET /object-workbench` 的 `capabilities` | `evidence/04-write-boundary.json` `perIdentityWorkbench` |
| **C8** | 双视角**同一资产**切换（不复制实体） | business→technical 后 **URL 仍是同一资产路径**（`/ontology`），只换 `perspective` 参数；授权叶随之切换 | Playwright 点击 `[data-perspective='technical']` | `evidence/shots/perspective/07-browser-perspective-switch.json` |
| **C9** | 单视角隐藏切换器 | 仅业务/仅技术/无权 身份 `perspectiveButtons=[]`、`perspectiveSwitchVisible=false`；双视角 `["business","technical"]` 且默认 `business` | 8 身份壳层观测 | `evidence/shots/06-browser-shell.json` |
| **C10** | 切换到无权目标 ⇒ 回落 | 仅业务身份切 technical ⇒ 落到该视角**首个有权叶**并带 `?perspective=technical` | 壳层 `__perspectiveSwitch` | `evidence/shots/06-browser-shell.json` |
| **C11** | 未授权访问全部拒绝 | 非 admin 取 `GET /business-objects/SUPPLIER` ⇒ **403「无权访问该业务对象」**（对象级 ACL） | 7 身份各一次 | `evidence/02-read-probes.json` `businessObjectSupplier` |

### 2.2 采购五场景（NAV-R05 §4.4，逐场景「能不能进 / 进得去吗 / 数据对不对 / 回执是什么」）

| # | 场景 | 期望 | 验证手段 | 证据落点 |
|---|---|---|---|---|
| **C12** | ① 仅催货 | 目录卡片「已授权子功能 **1** 项」且只有催货标签；工作区局部导航**只有** `item.procurementChase`；`/procurement` 根重定向到 `/procurement/chase`；直达 `/procurement/copilot` ⇒ **`procurement-workspace-out-of-scope`** | 身份 `q4c07_po_chase` 浏览器 4 页 | `evidence/shots/05-browser-walkthrough.json` → `q4c07_po_chase` |
| **C13** | ② 仅运行 | 卡片「已授权子功能 **2** 项」（copilot + pending）；默认落 `/procurement/copilot`；直达 `/procurement/chase` ⇒ **out-of-scope** | 身份 `q4c07_po_run` | 同上 → `q4c07_po_run` |
| **C14** | ③ 仅设计 | 目录**只有** `item.aiApplications` 入口、**无采购卡片**；`/procurement` ⇒ **`procurement-workspace-redirect-no-access`**；子页 ⇒ **`procurement-workspace-no-access`** | 身份 `q4c07_po_design` | 同上 → `q4c07_po_design` |
| **C15** | ④ 无权 | 空导航（`centers=[]`）、无采购卡片；工作区**无权页**（与「加载失败」可区分） | 身份 `q4c07_noauth` | 同上 → `q4c07_noauth`；`06-browser-shell.json` |
| **C16** | ⑤ 撤权 | 卡片计数减少、撤权叶从导航移除且不高亮、**收藏不残留**；直达撤权路径 ⇒ **`procurement-workspace-out-of-scope`** 且无 `aria-current` | 「部分撤权」（`po_run` 撤 `item.procurementPendingDelivery`）为主证据；「全量撤权」（`po_chase`）为辅证 | `evidence/shots/revoke-po-run/06-browser-revoked.json`（本包）、`evidence/shots/06-browser-revoked.json`（本包） |
| **C17** | 五场景「数据对不对」 | 每个场景的回执 = HTTP 状态 + 页面渲染体（不是只看能否进入） | 11 探针 × 8 身份 状态矩阵 | `evidence/02-read-probes.json` |
| **C18** | **采购零写入零外发** | 全程无真实采购写入/外发；催货列表只读、询价草稿为空、pending 422 fail-closed | 只读探针 + 未触发任何 POST/PUT 采购写路径 | `verification.md` §2.6 |

### 2.3 功能开关联调（NAV-06 历史边界项）

| # | 判据 | 期望 | 验证手段 | 证据落点 |
|---|---|---|---|---|
| **C19** | `ENABLE_NAV_CENTERS=true` | 新接口 200；admin 有效叶 **51**（**存量口径**，非 03 表基线的 61） | `GET /menu-config/navigation`（8017） | `evidence/01-nav-matrix.json`、`evidence/03-nav-drift.json` |
| **C20** | `ENABLE_NAV_CENTERS=false` | 新接口 **404 `NAV_CENTERS_DISABLED`**；**旧接口 `GET /menu-config` 照常 200**；浏览器侧七中心栏不出现、回落旧菜单；应用目录与采购卡片仍可用 | 后端 8018（flag=false）+ 前端 5178 | `logs/toggle-nav-centers.log`、`evidence/shots/navcenters-off/` |
| **C21** | 采购单卡与原路径 | 采购卡片按**授权叶**计数；采购七条旧路径（copilot/agents/pending/chase/rfq/bindings/knowledge）原样可达（授权内） | `evidence/shots/05-browser-walkthrough.json` | 同上 |
| **C22** | `item.procurementBindings` 存量/seed 差异 | 存量**可见**（`visible=true`）⇒ admin 目录卡片含「采购源绑定」、工作区导航含该项；seed 基线却标隐藏 | `evidence/03-nav-drift.json` + `05-browser-walkthrough.json`（admin 卡片「5 项」含源绑定） | 同上 |

### 2.4 存量口径与历史遗留（NAV-R05 / D09 / D02）

| # | 判据 | 期望 | 验证手段 | 证据落点 |
|---|---|---|---|---|
| **C23** | 存量有效叶 = **51** | 68 叶中 **17** 码排除（全部 `VISIBLE_CHAIN_FALSE`）；差异归因可逐叶复核 | 产品代码 `menu_visibility`+`nav_metadata` 逐叶核算 + 5433 只读复核 | `evidence/03-nav-drift.json`、`baseline.md` §3 |
| **C24** | 5433 与隔离克隆库口径一致 | 两库 `menu_config` 的 18 个关键码 `visible` **逐码相同**；总行数 125 / `visible=false` 22 相同 | 只读 SELECT 双库 | `baseline.md` §3.1 |
| **C25** | 采购本体绑定 seed 启动失败留档 | `DWD_PURCHASE_ORDER_DTL` 缺状态列属性 ⇒ 待到货/到货跟踪/基地过滤不可用（**既有缺口**，非本包缺陷） | 后端启动日志 | `logs/seed-failure-8017.log` |
| **C26** | 待到货 422 = fail-closed 正确行为 | 8 身份一律 **422 `BINDING_MISSING_STATUS`**（`missing` 长度 1） | 只读探针 | `evidence/02-read-probes.json` |

## 3. 身份与授权设计（**不硬造角色**）

| 需求维度 | 平台是否存在 | 本包做法 |
|---|---|---|
| 管理员 | ✅ `roles.code='admin'` | `q4c07_admin`（超管旁路，全部菜单） |
| 普通用户 | ✅ `roles.code='user'` | `q4c07_user_biz` / `user_tech` / `user_dual` / `noauth` |
| **采购角色** | ❌ **不存在** | **「待建角色」**；以 `permission_grant` **直授采购菜单码** 制造等价授权组合（`po_chase` / `po_run` / `po_design`），并在归档中**明确标注这不是角色码** |
| **只读角色** | ❌ **不存在** | **「待建角色」**；以 `roles.code='user'` + 直授只读叶 + 写面 403 实测表达「只读」 |
| 五类业务签核角色 | ❌ **不存在** | **待建角色**（`baseline.md` G5） |

## 4. 写边界设计（**唯一一次写入，且必回滚**）

| 步 | 动作 | 身份 | 期望 | 落点 |
|---|---|---|---|---|
| S1 | 保存白名单业务字段（`businessName`/`description`/`unit`/`allowedValues`） | admin | 200 + revision 前滚 | `04-write-boundary.json` |
| S2 | 同值技术键（`sourceColumn`/`dataType`）随白名单同提 | admin | 服务端**强制白名单**（技术键不覆盖） | 同上 |
| S3 | 越权写（业务+技术字段同提） | user_biz / user_tech / noauth | 各 **403 `PERMISSION_DENIED`** | 同上 |
| S4 | stale `expectedRevision` 再提交 | admin | **409 `REVISION_CONFLICT`** | 同上 |
| S5 | 反向保存回原值 | admin | 200 + 读回 `restored=true` | 同上 |

对象：`SUPPLIER` / 字段 id **3702**（`DWD_AP_INVOICE_DTL.SUPPLIER_NAME`），**隔离克隆库**内，**非采购业务数据**。

## 5. 已知不确定项（**开工前登记，禁止事后追认**）

| # | 不确定项 | 本包处置 |
|---|---|---|
| U1 | 平台无采购/只读角色码 | 记「待建角色」，用直授制造授权组合并显式标注 |
| U2 | `ENABLE_NAV_CENTERS=false` 态未在共享栈可得 | 另起 **8018/5178** 隔离对照栈（不占共享端口、不起容器），取证后停 |
| U3 | 待到货 422 的入口可用性问题 | 用户已决定先不处理；只如实记录 422 与 fail-closed 正确性 |
| U4 | 采购本体绑定 seed 启动失败 | 既有缺口；只留档不改 |
| U5 | 撤权需要在**同一登录会话**内发生 | 用「外部脚本撤权 + 浏览器随后观察」实现（`tools/q4c07_revoke.py`）；并**做部分撤权与全量撤权两态**以区分「壳层空态」与「out-of-scope」 |
| U6 | 身份口令不可复现 | 前代理口令只存环境变量、未落盘 ⇒ 接管后**在隔离库内重置 8 个测试身份口令**（写 `password_hash`，仅测试库），并在归档中披露 |
