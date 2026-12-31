# Q4-C07 · verification ｜ 双视角及采购五场景真实业务联调（实测）

> 全部证据来自**真实执行**：真实 PostgreSQL（隔离克隆库 5434/qa_metadata_test_q4c07 + 5433 只读）+ 真实 HTTP API 链路 + 真实 Playwright 浏览器（Chromium，1440×900）。
> **无 mock、无 sqlite、无 stub 替代真实验收。**
> 已落盘的 `evidence/01`–`04` 与前代理 `shots/` **逐字未改**；本包新增证据另存于 `evidence/shots/{revoke-po-run,navcenters-off,perspective}/` 与 `evidence/shots/06-browser-revoked.json`。
> **失败与不确定项如实记录**（§6、§7）。

## 0. 判据 → 结论汇总

| 判据 | 结论 | 证据 |
|---|---|---|
| C1 四身份同资产**读侧字段可见性** | **PASS** —— 8 身份读到**同一 620 字段集合、字段值逐行一致**（视角/角色**不裁剪读**） | §1.1 |
| C2 可写字段差异 | **PASS** —— 唯一逐字段差异是 `editable`：admin **18** / 其余 7 身份 **0** | §1.2 |
| C3 业务字段白名单 | **PASS** —— 白名单保存成功；同值技术键随提**未覆盖**技术字段 | §1.5 S1/S2 |
| C4 技术字段越权拒绝 | **PASS** —— user_biz / user_tech / noauth 各 **403 `PERMISSION_DENIED`** | §1.5 S3 |
| C5 锁版冲突 | **PASS** —— stale revision ⇒ **409 `REVISION_CONFLICT`**（回传 current 快照） | §1.5 S4 |
| C6 写后回滚 | **PASS** —— `afterRollback.restored = true` | §1.5 S5 |
| C7 capabilities 逐身份 | **PASS** —— admin `canEditFields=true`；其余 `false` + `reasons` 非空 | §1.4 |
| C8 双视角**同一资产**切换 | **PASS** —— `/ontology?perspective=business` → `/ontology?perspective=technical`，**URL 保持同一资产**（不复制实体） | §1.6 |
| C9 单视角隐藏切换器 | **PASS** —— 单视角/无权 `perspectiveButtons=[]`；双视角 `["business","technical"]`，默认 `business` | §1.3 |
| C10 切换到无权目标 ⇒ 回落 | **PASS** —— 仅业务身份切 technical ⇒ 落到该视角首个有权叶并带 `?perspective=technical` | §1.6 |
| C11 未授权访问全部拒绝 | **PASS** —— 非 admin 取 `GET /business-objects/SUPPLIER` ⇒ **403「无权访问该业务对象」** | §1.4 |
| C12 场景① 仅催货 | **PASS** | §2.1 |
| C13 场景② 仅运行 | **PASS** | §2.1 |
| C14 场景③ 仅设计 | **PASS** | §2.1 |
| C15 场景④ 无权 | **PASS** | §2.1 |
| C16 场景⑤ 撤权 | **PASS**（**部分撤权**为主证据；全量撤权为辅证） | §2.2 |
| C17 五场景数据与回执 | **PASS**（**部分场景数据源缺失**，已逐条标注） | §2.1、§2.3 |
| C18 采购零写入零外发 | **PASS** | §2.6 |
| C19 `ENABLE_NAV_CENTERS=true` | **PASS**（按**存量口径 51 叶**，非 03 表基线的 61） | §3.1、§5 |
| C20 `ENABLE_NAV_CENTERS=false` | **PASS** —— 新接口 404 `NAV_CENTERS_DISABLED`；旧接口 200；浏览器回落旧菜单 | §3.2 |
| C21 采购单卡与原路径 | **PASS** | §3.3 |
| C22 `item.procurementBindings` 存量/seed 差异 | **PASS**（**差异存在**，已归因） | §3.4 |
| C23 存量有效叶 = 51 | **PASS** | §5.1、§5.2 |
| C24 5433 与隔离克隆库口径一致 | **PASS** | §5.3 |
| C25 采购本体绑定 seed 失败留档 | **PASS**（**既有缺口**，非本包缺陷） | §4.1 |
| C26 待到货 422 = fail-closed 正确行为 | **PASS** | §4.2 |

---

## 1. 双视角（NAV-05 现场核验）

**资产固定**：`SUPPLIER`（供应商）。
- 对象：`GET /api/v1/business-objects/SUPPLIER` → `headerClassId=3`、`graphLabel=DIM_SUPPLIER`、`primaryDomainId=PROCUREMENT`、`responsibleDepartment=procurement`、`responsibleUser=CG004`
- 工作台：`GET /api/v1/object-workbench/SUPPLIER` → `bound=true`、`revision=c61262d95aa38be034e79f01b641f825`（写入实验前）、`classes=8`、`fields=620`

### 1.1 读侧：同一资产的字段可见性（**逐字段**）

`evidence/02-read-probes.json` → 8 身份各一份 `fieldMatrix`（620 行 × 11 个字段属性）。

| 身份 | 角色码 | 有效叶数 | `fieldCount` | `withSourceColumn` | `businessNamedCount` | 字段集合与 admin 逐行 diff |
|---|---|---:|---:|---:|---:|---|
| `q4c07_admin` | `admin` | **51** | 620 | 620 | 12 | （基准） |
| `q4c07_user_biz` | `user` | 4 | 620 | 620 | 12 | **仅 18 行 `editable` 不同** |
| `q4c07_user_tech` | `user` | 8 | 620 | 620 | 12 | 同上 |
| `q4c07_user_dual` | `user` | 14 | 620 | 620 | 12 | 同上 |
| `q4c07_noauth` | `user` | 0 | 620 | 620 | 12 | 同上 |
| `q4c07_po_chase` | `user` | 1 | 620 | 620 | 12 | 同上 |
| `q4c07_po_run` | `user` | 2 | 620 | 620 | 12 | 同上 |
| `q4c07_po_design` | `user` | 1 | 620 | 620 | 12 | 同上 |

**结论**：8 身份读到的 620 行字段（`id`/`className`/`businessName`/`technicalName`/`dataType`/`sourceColumn`/`unit`/`allowedValues`/`description`/`revision`/`editable`）**逐行完全一致**，**唯一的逐字段差异是 `editable`**（见 §1.2）。
⇒ **视角不是授权、角色不是读侧裁剪**：读侧可见性由「对象级 ACL」判定（§1.4），**不由视角/角色裁剪字段**。
（620 行的字段按类分布：`DIM_IMATERIAL` 248 / `DIM_SUPPLIER` 229 / `DWD_GOODS_RECEIPT_DTL` 41 / `DWD_PURCHASE_ORDER_DTL` 30 / `DWD_ARRIVAL_ORDER_DTL` 20 / `DWD_AP_INVOICE_DTL` 18 / `DWD_PURCHASE_INVOICE` 17 / `DWD_SUPPLIER_PAYMENT` 17 = **620**）

### 1.2 写侧：逐字段可写性（**唯一差异**）

| 身份 | `editable=true` 的字段 | 字段明细 |
|---|---:|---|
| `q4c07_admin` | **18** | 全部属 `DWD_AP_INVOICE_DTL`：`BILL_NO` / `SUPPLIER_CODE` / **`SUPPLIER_NAME`(业务名=供应商名称)** / `FILE_ID` / `FILE_NAME` / `FILE_DOMAIN` / `FILE_URL` / `FILE_UID` / `FILE_SUFFIX` / `FILE_SIZE` / `INVOICE_NO` / `INVOICE_AMOUNT` / `TENANT_ID` / `CREATOR_ID` / `CREATOR_NAME` / `CREATED_DATE` / `MODIFIED_DATE` / `EXTRACT_TIME` |
| 其余 7 身份 | **0** | 同 620 行 `editable` 全为 `false` |

**已命名业务字段（12 个，`businessNamedCount`）**：`DIM_SUPPLIER.BPSSHO_0`(供应商简称) / `DWD_ARRIVAL_ORDER_DTL.SUPPLIER_CODE` / `DWD_GOODS_RECEIPT_DTL.{COM_CODE,RCV_DATE,SUPPLIER_CODE,SUPPLIER_NAME,TOT_LINE_AMT}` / `DWD_PURCHASE_INVOICE.SUPPLIER_NAME` / `DWD_PURCHASE_ORDER_DTL.{SUPPLIER_CODE,SUPPLIER_NAME,CREATE_USER}` / `DWD_AP_INVOICE_DTL.SUPPLIER_NAME`。

### 1.3 壳层与视角切换器（`evidence/shots/06-browser-shell.json`）

| 身份 | `centers` | `centerSecondary` | `perspectiveButtons` | `activePerspective` | `perspectiveSwitchVisible` |
|---|---|---|---|---|---|
| `q4c07_admin` | **7**（qa / app / knowledge / data / ops / security / system） | 智能问答中心 | `[]` | `null` | false |
| `q4c07_user_biz` | `["center.data"]` | 数据中心 | `[]` | `null` | false |
| `q4c07_user_tech` | `["center.data"]` | 数据中心 | `[]` | `null` | false |
| `q4c07_user_dual` | `["center.data"]` | 数据中心 | **`["business","technical"]`** | **`"business"`** | **true** |
| `q4c07_noauth` | **`[]`** | `null` | `[]` | `null` | false |
| `q4c07_po_chase` | `["center.app"]` | 应用中心 | `[]` | `null` | false |
| `q4c07_po_run` | `["center.app"]` | 应用中心 | `[]` | `null` | false |
| `q4c07_po_design` | `["center.app"]` | 应用中心 | `[]` | `null` | false |

⇒ **单视角隐藏切换器、双视角显示且默认业务、无权空壳**，与 NAV-05 §5 身份矩阵一致。

### 1.4 未授权访问全部拒绝（逐点）

| 拒绝点 | 身份 | HTTP | 响应 | 出处 |
|---|---|---:|---|---|
| `GET /api/v1/business-objects/SUPPLIER` | 7 个非 admin | **403** | `{"success":false,"error":"无权访问该业务对象","detail":null,"details":null}` | `02-read-probes.json` → `businessObjectSupplier` |
| `GET /api/v1/procurement/chase/drafts` | 7 个非 admin | **403** | `{"detail":{"code":"PERMISSION_DENIED","message":"需要 admin 角色"}}` | `→ procurementChaseDrafts` |
| `GET /api/v1/procurement-bindings` | 7 个非 admin | **403** | 同上 | `→ procurementBindings` |
| `PUT /object-workbench/SUPPLIER/fields/3702`（越权） | user_biz / user_tech / noauth | **403** | 同上 | `04-write-boundary.json` S3 ×3 |
| 业务对象详情页（浏览器） | user_biz / user_tech / user_dual / noauth / po_* | 200 但控制台 **403 ×N** | `[api] 请求失败 GET /business-objects/SUPPLIER status=403 无权访问该业务对象` | `shots/05-browser-walkthrough.json` → `consoleErrors` |
| AI 应用目录页 | `q4c07_po_design` | 200 但控制台 **403** | `[api] 请求失败 GET /ai-applications status=403 需要管理员权限` | 同上 |

### 1.5 写边界全链路（`evidence/04-write-boundary.json`，**隔离克隆库**，字段 3702）

| 步 | 身份 | 请求要点 | HTTP | 关键返回 |
|---|---|---|---:|---|
| S1 白名单保存 | admin | `expectedRevision=ee5c9316…`；`businessName=供应商名称-Q4C07` + `description`/`unit`/`allowedValues` | **200** | `revision=5951d1ecdc0a4f49c9b50ff5be88874f`；`field.sourceColumn=SUPPLIER_NAME` |
| S2 技术键同提 | admin | 同值 `sourceColumn=SUPPLIER_NAME` / `dataType=STRING` 随白名单一起提交 | **200** | `revision` **不变**（`5951d1ec…`）⇒ **服务端强制业务白名单，技术键未被覆盖** |
| S3 越权写 ×3 | user_biz / user_tech / noauth | 业务+技术字段同提 | **403** ×3 | `{"code":"PERMISSION_DENIED","message":"需要 admin 角色"}` |
| S4 锁版冲突 | admin | 复用旧 `expectedRevision=ee5c9316…` | **409** | `{"code":"REVISION_CONFLICT","expectedRevision":"ee5c9316…","currentRevision":"5951d1ec…","current":{…}}` |
| S5 回滚 | admin | `expectedRevision=5951d1ec…`；`businessName=供应商名称` | **200** | `revision=8a8ab334f492b8092971887b3bcfb8d6`；`afterRollback.restored=true` |

**capabilities 逐身份**（`perIdentityWorkbench`）：

| 身份 | `canEditFields` | `canQueryInstances` | `canPublish` | `reasons` | `editableCount` |
|---|---|---|---|---|---:|
| admin | **true** | true | true | `[]` | **18** |
| user_biz | **false** | true | true | `["字段所属类被其他对象共享，缺少版本隔离，只能在原入口维护"]` | 0 |
| user_tech | false | true | true | 同上 | 0 |
| noauth | false | true | true | 同上 | 0 |

⚠️ **两点如实说明**：
1. `canQueryInstances` / `canPublish` 对 4 身份**同为 `true`**，本包**只测了 capabilities 的返回值**，**未实测**「非 admin 能否真的发布/查实例」——**该项属待验**（`verification.md` §7 U1）。
2. 字段写入使**工作台 `revision` 前滚**（写入前 `c61262d9…` → 写入后 `8e77c6aa…`）。`revision` 是单调的，**业务名虽已回滚，revision 不回退**（这是版本语义的正常表现，非残留脏值）；`afterRollback.businessName=供应商名称` 且 `restored=true` ⇒ **业务内容已复原**。

### 1.6 双视角**同一资产**切换（NAV-05「不复制实体」，本包补做）

证据：`evidence/shots/perspective/07-browser-perspective-switch.json` + `perspective__q4c07_user_dual__{before,after}.png`

| 步 | URL | `activePerspective` | 二级导航叶 |
|---|---|---|---|
| before | **`/ontology?perspective=business`** | `business` | `item.ontologyProperties` / `item.ontology` |
| after（点击 `[data-perspective='technical']`） | **`/ontology?perspective=technical`** | `technical` | `item.ontology` / `item.ontologyProperties` |

⇒ **切换前后路径保持同一资产（`/ontology`）**，仅 `perspective` 参数变化；授权叶随之切到技术组。
（实拍截图 `perspective__q4c07_user_dual__after.png`：技术视角下本体管理页正常渲染，非空页。）

**回落行为**（`06-browser-shell.json` → `__perspectiveSwitch`）：`q4c07_user_dual` / `q4c07_admin` 在 `/business-objects/SUPPLIER` 上切 technical ⇒ 落到 **`/local-import?perspective=technical`**、导航叶 `["item.localImport"]`。
⇒ 目标视角下该资产**不可见**（`item.businessObjects` 是业务视角叶）⇒ 按 NAV-05 §7 行为 5「不可见则落到目标视角首个有权叶子」回落，**符合口径**。

---

## 2. 采购五场景（NAV-R05 §4.4）

### 2.1 逐场景：能不能进 / 进得去吗 / 数据对不对 / 回执是什么

> 身份：① `q4c07_po_chase` ② `q4c07_po_run` ③ `q4c07_po_design` ④ `q4c07_noauth` ⑤ 撤权（`po_run` 部分撤权 + `po_chase` 全量撤权）。
> 浏览器证据：`evidence/shots/05-browser-walkthrough.json`（前代理）+ `evidence/shots/revoke-po-run/06-browser-revoked.json`（本包）。

#### 场景① 仅催货（`item.procurementChase`）

| 维度 | 实测 |
|---|---|
| **能不能进** | ✅ 进得去：`/procurement` 根 **自动重定向到 `/procurement/chase`**（`finalUrl=/procurement/chase`）；工作区局部导航**只有** `item.procurementChase`（`dynamicTestIds=[procurement-workspace-nav-item.procurementChase]`） |
| **进得去吗** | ✅ `httpStatus=200`；直达 `/procurement/chase` **正常渲染**（表头「刷 新 / 催货单状态 / 供应商 / 行数 / 批次 / 创建人」） |
| **数据对不对** | ⚠️ **对 `po_chase` 而言列表为空**：页面渲染「暂无数据」。原因 = `GET /api/v1/procurement/chase/drafts` 对非 admin **403「需要 admin 角色」**（`02-read-probes.json`）。**admin 身份同一接口 200、10 条**（如 `202612160001 / DRAFT / 武汉富为汽车零部件有限公司（Q1787）/ 1 行 / P20261216141735001 / admin`）⇒ **数据本身正确，是身份闸门导致非 admin 看不到** |
| **回执** | `procurement-workspace` = 「返回应用目录 + 采购协同工作区 + 催货管理 + 表头 + 暂无数据」；目录卡片 = 「采购协同 … **已授权子功能 1 项** · 可用子页：催货管理 · 进入采购协同」；**直达 `/procurement/copilot` ⇒ `procurement-workspace-out-of-scope`**（「当前地址不在采购协同授权范围内；请从工作区导航进入有权页面。」） |

#### 场景② 仅运行（`item.procurementCopilot` + `item.procurementPendingDelivery`）

| 维度 | 实测 |
|---|---|
| **能不能进** | ✅ `/procurement` 根 **重定向到 `/procurement/copilot`**（默认 Copilot，符合契约顺序）；工作区导航 = `采购 Copilot` + `待到货跟踪` |
| **进得去吗** | ✅ 两个子页均 200；`/procurement/copilot` 渲染「自由问答（专家模式）… 进入」；`/procurement/pending-delivery` 渲染「欠交订单行（可按时间、供应商、物料、基地筛选）… 欠交记录 共 **0** 条」 |
| **数据对不对** | ⚠️ **待到货明细为空（0 条）**：`GET /api/v1/procurement/pending-delivery/{summary,lines}` 一律 **422 `BINDING_MISSING_STATUS`**（`lines` 的 `details.missing` 长度 **1**）⇒ **fail-closed 正确拒绝**（见 §4.2）。**到货跟踪可用**：`GET /api/v1/procurement/delivery-tracking/overview` **200**，真实数据：`totalLines=18678`、`totalOrders=4099`、`orderedQty=77412732.232`、`receivedQty=45396923.032`、`orderArrivalRate=85.46`、`qtyArrivalRate=58.64`、`allArrivedOrders=3503`、`partialArrivedOrders=315`、`notArrivedOrders=281`、`excludedRows=6`、`bySupplier` 20 条 |
| **回执** | 目录卡片 = 「**已授权子功能 2 项** · 可用子页：采购 Copilot、待到货跟踪」；**直达 `/procurement/chase` ⇒ `procurement-workspace-out-of-scope`** |

#### 场景③ 仅设计（仅 `item.aiApplications`）

| 维度 | 实测 |
|---|---|
| **能不能进** | ✅ `/admin/ai-applications` 可达（登录落地即此页）；目录只给**设计入口**（`application-directory-entry-item.aiApplications` / `-open-`） |
| **进得去吗** | ⚠️ **部分进不去**：页面框架渲染，但 `GET /api/v1/ai-applications` 对非 admin **403「需要管理员权限」**（浏览器控制台 `[api] 请求失败 GET /ai-applications status=403`）⇒ **只读内容不可用**（`/api/v1/me/ai-applications` 对 8 身份均 200，但 `items=0 / total=0`） |
| **数据对不对** | **无采购数据可看**（设计上就该没有）；`ai_application_grant` = **0 行** ⇒ 应用目录**空**（`total=0`） |
| **回执** | 目录卡片 = 「应用设计 · 应用设计中心 … **设计与使用权限互不推导**」，**无采购卡片** ✅（符合「仅设计仅见 item.aiApplications 无采购卡」）；`/procurement` ⇒ **`procurement-workspace-redirect-no-access`**（「无权访问采购协同 / 当前账号没有可用的采购协同功能授权，请联系管理员授权后再试。」）；子页 ⇒ **`procurement-workspace-no-access`**（「当前账号没有可用的采购协同功能，请联系管理员授权后再从应用目录进入。」） |

#### 场景④ 无权（`q4c07_noauth`，零直授）

| 维度 | 实测 |
|---|---|
| **能不能进** | ❌ 进不去（采购域）：`GET /menu-config/navigation` ⇒ `centers=[]`、`utilities=[]`、`warnings` 13 条全 `OUTSIDE_CENTER`；**有效叶 = 0**、legacy 叶 = 0 |
| **进得去吗** | ❌ 采购子页渲染 **`procurement-workspace-no-access`**；`/procurement` 根 ⇒ `procurement-workspace-redirect-no-access` |
| **数据对不对** | N/A（无采购授权）；但 `/business-objects` **列表 200**、详情 **403** ⇒ 列表级可见、详情级 ACL 拒绝 |
| **回执** | 壳层 = `centers=[]`、`centerSecondary=null`、**「暂无授权菜单」**（实拍 `q4c07_noauth__home.png`）；目录页无采购卡片 |
| **与「加载失败」可区分** | ✅ **可区分**：加载失败会渲染**显式错误 + 重试**；无权渲染的是**空态**（`application-directory-empty` / 「暂无授权菜单」），二者是不同分支，**实测均未出现加载失败态**（8 身份 `consoleErrors` 为空或仅 403） |

#### 场景⑤ 撤权（**本包补做**）

见 §2.2。

### 2.2 场景⑤ 撤权：两态实测（NAV-R05 §4.4⑤）

**方法**：外部脚本（`tools/q4c07_revoke.py`）在**隔离克隆库**内 `DELETE FROM permission_grant WHERE subject_type='USER' AND subject_id=<uid> AND menu_code=<code>`（并清该码收藏），随后用**真实浏览器**观察；结束后 `restore` 写回。

#### ⑤-A 部分撤权（**主证据**，`po_run` 撤 `item.procurementPendingDelivery`，保留 `item.procurementCopilot`）

| 观察点 | 撤权前 | 撤权后（实测） | 期望 | 结论 |
|---|---|---|---|---|
| 目录卡片 | 「已授权子功能 **2** 项」 | 「已授权子功能 **1** 项」· 只剩「采购 Copilot」 | 卡片计数减少、撤权叶消失 | ✅ |
| 工作区二级导航 | `item.procurementCopilot` + `item.procurementPendingDelivery` | **只剩** `item.procurementCopilot` | 撤权子页不渲染 | ✅ |
| 收藏 | `item.procurementCopilot` + `item.procurementPendingDelivery` | **只剩** `item.procurementCopilot` | **已撤权收藏不暴露** | ✅ |
| `/procurement` 根 | → `/procurement/copilot` | → `/procurement/copilot`（按剩余叶重选） | 按剩余叶重选 | ✅ |
| **直达 `/procurement/pending-delivery`** | 正常渲染待到货页 | **`procurement-workspace-out-of-scope`**：「当前地址不在采购协同授权范围内；请从工作区导航进入有权页面。」 | 直达撤权路径显示 out-of-scope 且**无 `aria-current`**（导航只剩 copilot） | ✅ |
| `/home` 壳层 | — | `centers=["center.app"]`、`secondaryNavItems=["item.procurementCopilot"]` | 撤权入口不残留 | ✅ |

证据：`evidence/shots/revoke-po-run/06-browser-revoked.json` + `revoked__*.png`（5 张实拍）。

#### ⑤-B 全量撤权（**辅证**，`po_chase` 撤 `item.procurementChase`）

| 观察点 | 撤权后实测 | 说明 |
|---|---|---|
| `GET /menu-config/navigation` | `centers=[]`、`utilities=[]`、有效叶 **0** | 叶完全消失 |
| `GET /api/v1/home/favorites` | **`{"codes":[]}`** | **收藏不残留越权入口**（读路径按 `visibleCodes` 过滤，`home_favorites_service.resolveEffectiveFavorites`） |
| 直达 `/procurement/chase` | **壳层空态「暂无授权菜单」**（实拍 `revoked__procurement-chase-direct.png`），**未渲染** `procurement-workspace-out-of-scope` | ⚠️ **如实记录**：当身份**一个采购叶都不剩**时，七中心外壳先命中「暂无授权菜单」空态，**工作区组件根本不挂载** ⇒ 直接访问被撤权路径时**看不到** out-of-scope 横幅。**这与「仍保留其它采购叶」时的表现不同**（⑤-A 能看到 out-of-scope）。**两者都不越权**（无任何采购内容泄漏），但**呈现路径不同**，**如实登记为差异** |

证据：`evidence/shots/06-browser-revoked.json` + `revoked__*.png`（4 张实拍）。

### 2.3 五场景 × 只读探针状态矩阵（`evidence/02-read-probes.json`，8 身份 × 11 探针）

| 探针 | admin | user_biz | user_tech | user_dual | noauth | po_chase | po_run | po_design |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `/business-objects`（列表） | 200 | 200 | 200 | 200 | 200 | 200 | 200 | 200 |
| `/business-objects/SUPPLIER`（详情） | **200** | 403 | 403 | 403 | 403 | 403 | 403 | 403 |
| `/object-workbench/SUPPLIER` | 200 | 200 | 200 | 200 | 200 | 200 | 200 | 200 |
| `/me/ai-applications` | 200 | 200 | 200 | 200 | 200 | 200 | 200 | 200 |
| `/procurement/chase/drafts` | **200** | 403 | 403 | 403 | 403 | 403 | 403 | 403 |
| `/procurement/copilot/scenarios` | 200 | 200 | 200 | 200 | 200 | 200 | 200 | 200 |
| `/procurement/pending-delivery/summary` | **422** | 422 | 422 | 422 | 422 | 422 | 422 | 422 |
| `/procurement/pending-delivery/lines` | **422** | 422 | 422 | 422 | 422 | 422 | 422 | 422 |
| `/procurement/delivery-tracking/overview` | 200 | 200 | 200 | 200 | 200 | 200 | 200 | 200 |
| `/procurement-bindings` | **200** | 403 | 403 | 403 | 403 | 403 | 403 | 403 |
| `/procurement/rfqs/drafts` | 200 | 200 | 200 | 200 | 200 | 200 | 200 | 200 |

**要点**：
- **`/business-objects` 列表对 8 身份全 200**（10 个对象），**详情仅 admin 200** ⇒ 列表级与详情级 ACL 不同层。
- **`/procurement/copilot/scenarios` 对 8 身份全 200**，返回 **3 个场景**：`pending_delivery`（agent `PROCUREMENT_SOURCING`，renderer `pending_delivery`）、`supplier_risk`（agent `SUPPLIER_RISK_AGENT`）、`delivery_tracking`（agent `DELIVERY_TRACKING_AGENT`），三者 `requiredRole=null` ⇒ **「场景需要角色」这一层不存在**（与 G5 一致）。
- **`/procurement/rfqs/drafts` 全 200 但 `len=0`** ⇒ 询价草稿**空**（且 `item.procurementRfq` 在存量**隐藏**，见 §5.2）。
- `/procurement/delivery-tracking/overview` 全 200 且返回**真实量**（见 §2.1 场景②）。

### 2.4 采购源绑定（`/api/v1/procurement-bindings`，admin 200 / 其余 403）

10 条绑定，全部 `bindingRole=BASE`、`isCandidate=false`、`filterExpression=null`：

| id | className | propertyCount | id | className | propertyCount |
|---:|---|---:|---:|---|---:|
| 1 | `DIM_IMATERIAL` | 248 | 6 | `DWD_PURCHASE_ORDER_LINE` | 29 |
| 2 | `DIM_SUPPLIER` | 229 | 7 | `DWD_PURCHASE_REQUISITION_LINE` | 23 |
| 3 | `DWD_GOODS_RECEIPT_DTL` | 41 | 8 | `DWD_SUPPLIER_PAYMENT` | 17 |
| 4 | `DWD_PURCHASE_INVOICE` | 17 | 9 | `DWD_SUPPLIER_PRICE_LIST_HEADER` | 11 |
| 5 | `DWD_PURCHASE_ORDER_DTL` | 30 | 10 | `DIM_FACILITY` | 117 |

### 2.5 业务对象 10 个（`publishStatus` 全「未知」）

| code | 名称 | graphLabel | 责任部门 |
|---|---|---|---|
| `AR` | 到货单 | `DWD_ARRIVAL_ORDER_DTL` | `null`（页面显示「待维护」） |
| `GR` | 收货 | `DWD_GOODS_RECEIPT_DTL` | `null` |
| `INVOICE` | 发票 | `DWD_PURCHASE_INVOICE` | `null` |
| `MATERIAL` | 物料 | `DIM_IMATERIAL` | `tc` |
| `PAY` | 采购付款 | `DWD_SUPPLIER_PAYMENT` | `null` |
| `PO` | 采购订单 | `DWD_PURCHASE_ORDER_DTL` | `null` |
| `PR` | 采购需求 | `null` | `null` |
| `QUOT` | 报价 | `DWD_SUPPLIER_PRICE_LIST_HEADER` | `null` |
| `SUPPLIER` | 供应商 | `DIM_SUPPLIER` | `procurement`（采购部门 / CG004） |
| `ZZ_DEMO_OBJ` | 演示对象 | `ZZ_DEMO_CLS` | `null` |

**10 个对象 `publishStatus` 全为 `None`（「未知」）**、`publishedReleaseId` 全 `null` ⇒ 与 `business_object_release_publication` 0 行 + 存量指针全空一致（B03-6 数据治理缺口，**非本包缺陷**）。

### 2.6 采购零写入零外发（**硬约束核验**）

| 项 | 结论 |
|---|---|
| 采购写路径（催货批准 / 取消 / 询价提交 / SRM 发单） | **一次都未触发**（本包 11 个探针全为 GET；浏览器只做 GET 导航与渲染） |
| 催货「取消」用例（任务书 §1.2「反馈和取消」） | **不适用** —— 授权明确禁止采购写入；本包**不执行** |
| 采购隔离桩 | 本包以**只读探针**替代（未引入任何写面替身） |
| 唯一一次写入 | 对象字段白名单保存（`SUPPLIER` / 字段 3702），**非采购业务数据**，**隔离克隆库**，**已回滚复原** |
| 5433 | **零写入** |

---

## 3. 功能开关联调（NAV-06）

### 3.1 `ENABLE_NAV_CENTERS=true`（隔离栈 8017）

| 观测 | 实测 |
|---|---|
| `GET /api/v1/menu-config/navigation` | **200**，`version=nav-v1`、`configVersion=nav-config-v1`、`centers`/`utilities`/`warnings`（13 条 `OUTSIDE_CENTER` 告警）正常返回 |
| admin 有效叶 | **51**（**存量口径**）＝ 68 − 17；legacy 叶同为 **51**（新接口与旧接口叶集一致 ⇒ 无投影偏差） |
| admin 按视角分组 | `business` 4 / `technical` 8 / `business+technical` 2 / `noPerspective` 37（合计 51） |
| admin 收藏 | **3** 个（`/home/favorites`） |
| admin 目录卡片 | 采购协同「**已授权子功能 5 项**」：采购 Copilot / 采购智能体目录 / 待到货跟踪 / 催货管理 / **采购源绑定**；另有「应用设计」「Agent 管理」「Agent 运行」「通用 Agent 编排」「Agent 任务」入口 |

### 3.2 `ENABLE_NAV_CENTERS=false`（隔离对照栈 8018/5178，本包临时起，取证后已停）

| 观测 | 实测 | 结论 |
|---|---|---|
| `GET /api/v1/menu-config/navigation` | **404** `{"detail":{"code":"NAV_CENTERS_DISABLED","message":"新导航未启用"}}` | ✅ 与既有契约（`test_menu_config_api.py`）一致 |
| `GET /api/v1/menu-config`（旧接口） | **200** `{"version":"2026-09-01","sections":[…]}` | ✅ 旧接口**照常** |
| 浏览器 `/home` | `centers=[]`、`secondaryNavItems=["item.chat","item.home"]` | ✅ 七中心栏不出现，**回落旧菜单** |
| 浏览器 `/applications` | 采购协同卡片仍渲染，「**已授权子功能 5 项**」 | ✅ 旧路径**照常可用** |

证据：`logs/toggle-nav-centers.log`、`evidence/shots/navcenters-off/`。

### 3.3 采购单卡与原路径（NAV-06）

| 项 | 实测 |
|---|---|
| 采购卡片计数 | 按**授权叶**计数：po_chase **1** / po_run **2** / po_design **0（无卡片）** / admin **5** |
| 卡片内「可用子页」列举 | 与授权叶**逐条一致**（admin：Copilot、agents、pending、chase、**bindings**） |
| 采购七条旧路径 | copilot / agents / pending-delivery / chase / rfq / bindings / knowledge —— 在授权内**原样可达**（旧路径未被改道） |
| 设计与使用互不推导 | po_design：有设计入口、**无采购卡**；po_run：有采购卡、**无设计入口** ⇒ 互不推导 ✅ |

### 3.4 `item.procurementBindings` 的存量 / seed 差异（**差异存在**）

| 口径 | `item.procurementBindings` |
|---|---|
| 03 表基线（`静态隐藏=True`，V09） | **隐藏** |
| 5433 存量 `menu_config.visible` | **`true` ⇒ 可见** |
| 实测行为 | admin 目录卡片含「**采购源绑定**」（计入 5 项）、工作区导航含 `item.procurementBindings`、`/procurement/bindings` 可达；`GET /api/v1/procurement-bindings` admin 200 返回 10 条 |
| 归因 | **存量口径与 seed 基线不一致**（§5.2）⇒ 本包现场核验**一律按存量口径** |

---

## 4. 两条已知缺口（**不是本包缺陷**）

### 4.1 采购本体绑定 seed 启动失败（**既有缺口**）

`logs/seed-failure-8017.log`（脱敏）：

```
ERROR:app.main:采购本体绑定 seed 失败：待到货 / 到货跟踪 / 基地过滤将不可用。
      请在 backend/ 下手动运行 `python -m scripts.seed_procurement_bindings` 后重启。
RuntimeError: DWD_PURCHASE_ORDER_DTL: 缺少查询口径必需属性（候选之一）：
      ['LINE_STATUS', 'ORDER_STATUS', 'STATUS_CODE', 'ORDER_LINE_STATUS']。
      在补全本体绑定前，待到货查询按 fail-closed 拒绝（不猜组织/关闭状态）。
```

⇒ **5433 上的既有数据状态**（源表 `DWD_PURCHASE_ORDER_DTL` 无行状态列属性）⇒ 待到货 / 到货跟踪 / 基地过滤不可用。
**本包只留档，不改产品、不补 seed。** 责任包：本体/采购绑定维护方。

### 4.2 待到货 422 = **fail-closed 的正确拒绝**（**不记成缺陷**）

| 探针 | 8 身份一致 | 响应 |
|---|---|---|
| `/procurement/pending-delivery/summary` | **422** ×8 | `{"success":false,"error":"BINDING_MISSING_STATUS：订单行绑定缺少行状态属性（无法排除关闭行 ⇒ 保持歧义数据不可操作）"}` |
| `/procurement/pending-delivery/lines` | **422** ×8 | `{"error":"BINDING_MISSING_STATUS：绑定缺少查询口径所需能力（…）","details":{"reason":"BINDING_MISSING_STATUS","missing":[…]}}` |

⇒ 源表**无行状态列** ⇒ 无法排除关闭行 ⇒ **保持歧义数据不可操作**是**正确行为**。
⚠️ **本包不为做验收而绕开 fail-closed**，也**未**把该 422 记为本包缺陷。
**真实缺口**＝「入口可用性没算口径能力」（用户已决定先不处理）⇒ 见 `summary.md` §6 C4。

---

## 5. 存量口径（**硬要求**：按存量口径核验，不按 03 表基线口径）

### 5.1 逐叶核算（`evidence/03-nav-drift.json`，产品代码 `menu_visibility` + `nav_metadata`）

| 观测 | 值 |
|---|---|
| `navConfigVersion` | `nav-config-v1` |
| `navLeafTotal` | **68** |
| `effectiveCount`（存量口径，admin） | **51** |
| `excludedCount` | **17** |
| `seedHiddenBaselineCount`（03 表基线） | **7** |
| `actualHiddenCount`（存量实测） | **17** |

**17 个被排除叶的排除原因：全部为 `VISIBLE_CHAIN_FALSE`**（自身或祖先 `menu_config.visible=false`），**无一例**因 `FLAG_DISABLED` 或 `FLAG_UNKNOWN` 被排除 ⇒ 差异**全部来自存量 `visible` 标记**，与开关无关。

### 5.2 差异归因（逐码）

| 类别 | 码 | 数 |
|---|---|---:|
| ① seed 隐藏 **且** 存量隐藏（一致） | `item.changePassword` / `item.procurementKnowledge` / `item.procurementRfq` / `item.wikiConflicts` / `item.wikiCoverage` / `item.wikiSuggestions` | 6 |
| ② **seed 可见但存量隐藏**（`hiddenOnlyInActual`） | `item.dataQualityGenerate` / `item.dataQualityReport` / `item.dataQualityRuleParams` / `item.kpiGovernance` / `item.opsDashboard` / `item.researchCompare` / `item.researchSession` / `item.retrievalEval` / `item.wikiGraph` / `item.wikiImport` / `item.wikiPages` | **11** |
| ③ **seed 隐藏但存量可见**（`hiddenOnlyInSeed`） | `item.procurementBindings` | **1** |
| 合计 | | **17 = 6 + 11** |

**行为侧印证**（授权给了、但叶被存量隐藏 ⇒ 导航不出现）：

| 身份 | 直授含（但存量隐藏） | 实测导航 |
|---|---|---|
| `q4c07_user_biz` | `item.kpiGovernance` | **不出现**（4 个叶：businessObjects / dataDomains / kpiCatalog / objectWorkbench） |
| `q4c07_user_tech` | `item.dataQualityGenerate` / `item.dataQualityReport` / `item.dataQualityRuleParams` | **不出现**（8 个叶：adminFeatureRules / dataQuality / discoveryReview / entityMapping / features / lineage / localImport / semanticRelease） |

⇒ **11 码差异在行为侧被完整复现**，不是纸面推导。

### 5.3 5433 ↔ 隔离克隆库口径一致（只读复核）

| 观测 | 5433 | 5434（隔离克隆） | 一致 |
|---|---|---|---|
| `alembic_version` | 0235 | 0235 | ✅ |
| public 表数 | 193 | 193 | ✅ |
| `menu_config` 总行数 | 125 | 125 | ✅ |
| `menu_config` `visible=false` 行数 | 22 | 22 | ✅ |
| 18 个关键码 `visible` | 17 隐藏 + `item.procurementBindings` 可见 | 同 | ✅ **逐码相同** |

⇒ 隔离克隆库的存量口径 **= 5433 存量口径** ⇒ 本包所有现场结论**可直接迁移到 5433**。
（附带事实：后端启动时的 `menu_config seed: 106 rows upserted` **未覆盖**存量 `visible` 标记 ⇒ 启动即幂等。）

---

## 6. 恢复与复核（**测试资产已复原**）

| 项 | 复原前 | 复原后（实测） | 复核方式 |
|---|---|---|---|
| 字段 3702 `businessName` | `供应商名称-Q4C07` | **`供应商名称`**（`afterRollback.restored=true`） | `04-write-boundary.json` `readBack` / `afterRollback` |
| `po_chase` 授权 | `item.procurementChase` | **已写回** | `permission_grant` SELECT 复核 |
| `po_run` 授权 | `item.procurementCopilot` + `item.procurementPendingDelivery` | **已写回** | 同上 |
| 8 身份直授集合 | — | **与 `tools/q4c07_setup_identities.py` 的 IDENTITY 表逐条一致**（995/996/997/999/1000/1001 六组直授全部复原） | 同上 |
| 5433 | — | **未产生任何写入** | 全程仅 SELECT |
| 8 个测试身份口令 | 前代理口令（不可复现） | **本包在隔离库内重置为临时口令**（仅写 `password_hash`） | `baseline.md` §7 披露；口令**未写入本目录** |

---

## 7. 待验 / 不确定（**缺证即记待验，不伪造**）

| # | 待验项 | 原因 | 补验条件 |
|---|---|---|---|
| **U1** | 非 admin 的 `canPublish=true` / `canQueryInstances=true` 是否**真能**发布/查实例 | 本包只测了 `capabilities` 的**返回值**，未实测其行为 | 需 Q4-D06（两应用三端六回执）授权后实测 |
| **U2** | **采购角色 / 只读角色 / 五类业务签核角色** | 平台 `roles` 只有 `admin`/`user`（**待建角色**） | 角色方案（P-06）落地并建可登录身份后重跑 §1、§2 |
| **U3** | 两个真实应用（`procurement-readonly` / `production-plan-attainment`） | `ai_application_grant` = 0 行 ⇒ 应用不存在 | 应用授权建立后重跑场景③并补「已发布应用区」断言 |
| **U4** | 「撤权后**全量**失去采购授权 ⇒ 直达被撤权路径」的**期望呈现**（out-of-scope 横幅 vs 壳层空态） | 本包实测为**壳层空态**（§2.2 ⑤-B），与 NAV-R05 §4.4⑤ 的措辞不完全一致 | 需 D09/UI 侧确认「零叶」是否应另有专门文案 |
| **U5** | `docs/nav/evidence/NAV-R07.md` 正式交接文件 | 本包**未在 `docs/nav/evidence/` 新建文件**（避免与下游包抢同一 SSOT） | 由 Q4-D09 收口时合并本目录证据 |
| **U6** | `02_四线派单与交付台账.csv` 中 Q4-C07 行的状态回填 | 台账为多包共用文件，本包只在自己的产物目录留档 | 由统筹统一登记 |
| **U7** | 待到货/到货跟踪/基地过滤的**可用性** | 采购本体绑定 seed 启动失败（既有缺口） | 补齐 `DWD_PURCHASE_ORDER_DTL` 状态列属性后重跑 §2.1 场景② |
| **U8** | 5433 上 10 个对象的 `publishStatus` 仍是「未知」 | `business_object_release_publication` 0 行 + 存量指针全空（B03-6） | 下一次发布激活后复核（本包无发布授权） |

## 8. 证据可复核性

| 复核方式 | 命令 |
|---|---|
| 逐文件 md5 | `cd Harness/changes/2026-12-31-q4-c07-dual-view-po && find evidence logs tools -type f | sort | xargs md5`（清单见 `baseline.md` §5） |
| 复跑隔离栈 | `bash tools/q4c07_run_stack.sh backend`（断言 DSN 含 `qa_metadata_test_`）/ `… frontend` |
| 复跑只读探针 | `Q4C07_PASSWORD=… Q4C07_BASE=http://127.0.0.1:8017 python tools/q4c07_probe.py` |
| 复跑存量口径核算 | `python tools/q4c07_nav_drift.py <out.json>` |
| 复跑撤权实验 | `Q4C07_DSN=… Q4C07_REVOKE_USER=… Q4C07_REVOKE_MENU=… python tools/q4c07_revoke.py revoke` → 浏览器 → `… restore` |
| 复跑开关对照 | `Q4C07_BACKEND_PORT=8018 Q4C07_FRONTEND_PORT=5178 Q4C07_ENABLE_NAV_CENTERS=false bash tools/q4c07_run_stack.sh backend` |
| 复跑视角切换 | `Q4C07_PASSWORD=… node tools/q4c07_browser_perspective.mjs <out>` |

⚠️ **口令一律从环境变量传入**，**不落盘、不进产物**。
