# C01 · 设计（design）

- **任务**：UI-V08 剩余样板视觉与业务语义收口（复用 #370/#380 的状态、列表、详情与操作）
- **代码基线**：`d3d6731a`（main）｜**代码提交**：`892ce586`
- **边界**：纯前端（`frontend/src/pages/**` + 测试 + 采集 spec）；不新建页面、不改后端/迁移/i18n 文件。

---

## 1. 字段契约 → UI 展示映射（B01 §5 稳定契约）

| B01 字段 | 读取处 | 卡片 | 列表 | 详情页头 | 缺失 / 未知口径 |
|---|---|---|---|---|---|
| `publishStatus` | `readBusinessObjectCardMeta().status` | 状态 Tag | 状态 Tag | 状态 Tag | `null`/空 → `nav05.objectCard.pending`（待维护）；未知字面量回退原文；**不回落「已发布」** |
| `publishedReleaseVersion` | `readBusinessObjectCardMeta().releaseVersion` | 状态 title 附注 | 状态 Tag title 附注 | 状态 Tag title 附注 | null → 无附注 |
| `publishedReleaseId` | 契约存在，UI 不直接展示（由版本/状态体现） | — | — | — | — |
| `responsibleDepartmentName` | `readBusinessObjectCardMeta().department` | 「责任部门：{值}」 | 「责任部门：{值}」行 | Tag「责任部门：{值}」 | null → 各自「待维护」；**不看 `responsibleDepartment` 标识冒充名字** |
| `responsibleUserName` | `readBusinessObjectCardMeta().user` | 「责任人：{值}」 | 「责任人：{值}」行 | Tag「责任人：{值}」 | null → 各自「待维护」；**禁止把部门当人 / 禁止 `objectOwner`** |
| `responsibleDepartment` / `responsibleUser` | 不直接渲染（仅后端契约） | — | — | — | 标识解析不到实体时显示名 null ⇒ 待维护（标识保留在 API） |
| 旧别名 `responsibility` / `owner` / `status` / `objectOwner` | **不读取** | — | — | — | 字段契约收口：移除旧合并字段与 ACL 兜底 |

**状态映射（唯一，沿用既有 i18n key）**

| `publishStatus` | 文案 | Tag 颜色 |
|---|---|---|
| `PUBLISHED` | `ui03.objectStatus.PUBLISHED` 已发布 | `success`（样式 `--nav-published-color` = `#21966A`） |
| `ARCHIVED` | `ui03.objectStatus.ARCHIVED` 已归档 | `default` |
| `PENDING` | `ui03.objectStatus.PENDING` 待维护 | `warning` |
| `DRAFT` | `ui03.objectStatus.DRAFT` 草稿 | `default` |
| `null` / 未知 | 待维护（`nav05.objectCard.pending`）/ 原文 | `default` |

---

## 2. 关键设计决策

### D-C01-01 责任部门 / 责任人各自独立（不合并）
- **问题**：原 `readBusinessObjectCardMeta` 返回单一 `responsibility = user ?? department`；只有部门时会被渲染成「责任人：D01 法务部」（把部门当人）。
- **方案**：`BusinessObjectCardMeta` 拆为 `{ department, user, status, releaseVersion }`；卡片/列表/详情各自两行/两标签，缺项各自 `nav05.objectCard.pending`。
- **取舍**：不引入 fallback「部门显示为责任人」——即使业务上部门常同时挂责任人，也必须按契约区分，避免误导与后续权限混淆。
- **回退**：单文件适配层 + 三处渲染，可独立回退。

### D-C01-02 列表与卡片共用同一映射（两视图一致）
- 列表新增「状态」「责任归属（责任部门 + 责任人两行）」列，直接调用 `readBusinessObjectCardMeta` / `formatBusinessObjectStatus` / `businessObjectStatusColor`。
- 列表责任归属合并为**一列两行**（而非 3 列）：
  - 原因：1440 工作区可用宽度约 1068px，9 列会把责任列压成逐字换行（改前试拍复现）；
  - 保留语义：两行各自带「责任部门：」「责任人：」标签、独立「待维护」，仍是独立展示。
- 列表列宽显式设置（代码 100 / 名称 140 / 主域 90 / 附域 90 / 状态 84 / 责任归属 200 / 图标签 110 / 操作 110）；名称与描述 `ellipsis: true`，长文本不撑高行、不越界。
- 业务视角列表仍无「代码」列、主/附域不给原码（沿用 #380 DEV-20）；技术视角两者照旧。

### D-C01-03 范围待确认项逐条评估

| 项 | 原型 | 原标准 | 评估 | 结论 |
|---|---|---|---|---|
| 卡片对象码 | 原型卡片无 code | UI-V08 §3.2「对象码…放详情技术区」；视觉标准通用「技术字段泄漏」 | 业务视角卡片真实出现 code（`供应商 C01BOTH`）⇒ 与样板真实差异且已入原标准 | **修**：业务视角隐藏；技术视角保留（`fieldScope` 复用 DEV-20 口径） |
| 卡片域码原值 | 原型只有中文域（首页域名为「采购管理」等） | UI-V08 §3.2「域码…放详情技术区」 | 业务视角卡片出现 `PROCUREMENT/LOGISTICS/QUALITY` ⇒ 真实差异 | **修**：业务视角隐藏主域/附域原码；技术视角保留 |
| 卡片链接 tooltip / aria-label 中的 code | 无 | 同上（避免技术字段泄漏） | 业务视角 tooltip 仅显示名称；aria-label 用显示名（技术视角保留 code） | **修**（随 D-C01-03 一并） |
| 列表图标签（本体类名） | 原型卡片无 | UI-V08 未列为技术字段；UI-V15 判定表第 55 行业务列表含图标签 PASS | 本体类名是图谱/问答的有用业务标识 | **保留（记后续）**：不隐藏 |
| 卡片图标签 Tag | 原型无 | 同上 | 同上 | **保留** |
| 卡片 description | 原型无 | UI-03 既有实现（两行省略） | 既有证据接受；非本轮待确认项 | **保留** |
| 页标题「业务对象」 | 原型「业务对象管理」 | DEV-10 待用户裁定 | 任务书明确不改 | **不改** |
| 英文态系统 labels | — | DEV-17 用户决定保留中文不本地化 | 任务书明确不修 | **不改**；但**业务数据里的自定义英文值原样保留**（新增测试 + 实拍） |

### D-C01-04 对象类型图标（未知兜底）
- `businessObjectKind.ts`（纯函数）：输入 `code/name/graphLabel/className/classAlias`，按关键词顺序匹配：
  - `supplier`（supplier/vendor/供应商/供方）→ `ShopOutlined`
  - `material`（material/itemmaster/item/物料/存货/inventory）→ `CodeSandboxOutlined`
  - `receipt`（receipt/arrival/incoming/到货/收货/入库）→ `InboxOutlined`
  - `order`（purchaseorder/order/订单/工单）→ `ProfileOutlined`
  - 未命中 → `unknown` → `AppstoreOutlined` 兜底
- 图标容器带 `data-kind`（测试/实拍可核）；`aria-hidden="true"` 保留；不参与任何状态/权限判断。

### D-C01-05 分组（对象类型 / 责任部门 / 责任人 + 未维护组）
- `businessObjectGrouping.ts`（纯函数）：
  - `type`：头表类 `ontology_class.objectType`（`Master/Transaction/Reference/Event`，与本体类分组同口径）；无头表类/类型空 ⇒ `null`；
  - `department`：`responsibleDepartmentName`；`user`：`responsibleUserName`；
  - `null` ⇒ 归「未维护」组，**排最后**；已维护组：类型按 `Master→Transaction→Reference→Event` 固定序，其余按显示名 `localeCompare`。
- 分组维度存 URL `group=type|department|user`（默认 `none` 不写 URL；切换重置 `page=1`，刷新/分享保留）。
- 卡片与列表共用同一分组结果：`BusinessObjectGroupSections`（标题 + 计数 + 内容 render prop）；列表分组内每个表格 `pagination={false}`，页面级 `Pagination` 统一翻页（按当前页行分组，分页语义不变）。
- 对象类型组标题走既有 `enums.objectType.*`（中文「主数据 Master」等）；未维护组走 `businessObject.group.unassigned`（未维护，兜底双语）。

### D-C01-06 卡片分页
- 原卡片视图只渲染 `pagedRows` 却无翻页 UI（>20 条无法翻页）。补 `Pagination` 组件（非 Table）：复用 `useTablePagination()` 的 pageSize/切换器/跳页，页码写 URL `page`；空态/加载/出错时不显示（沿用现有条件渲染）。

### D-C01-07 详情页头一致
- `BusinessObjectPage` 详情路由已有 `getBusinessObject(detailCode)` 权限探测（成功才渲染工作台），顺手保存结果并作为 `summary` 传给 `ObjectWorkbenchPage` → `WorkbenchIdentity`，在页头追加「状态 / 责任部门 / 责任人」三个标签（同一 `readBusinessObjectCardMeta` 映射，缺项各自待维护）。
- 不新增请求、不改 `ObjectWorkbench` 契约（工作台 API 未扩展）；`summary` 缺省时页头行为与改前一致。

### D-C01-08 新增文案与 i18n 边界
- 不改 `frontend/src/i18n/*.ts`。`businessObjectUiText.ts` 集中声明 9 个新 key 及 zh/en 兜底；`renderUiText`：字典存在用字典（控制器补键后自动生效），缺键按 `locale`（`en-US` 用英文，其余中文）兜底，界面不出现裸 key。
- 既有标签复用：`nav05.objectCard.status` / `responsibleDepartment` / `responsibility` / `pending`、`ui03.objectStatus.*`、`enums.objectType.*`。

### D-C01-09 状态映射不做二次推断
- 严格消费 `publishStatus`；不读 manifest 成员关系、不看 `enabled`、不按责任完整性/关联本体推断；域/全局交叠导致的 `ARCHIVED` 如实显示（B01 X 已知限制）。

---

## 3. 改动清单

**新增**
- `frontend/src/pages/business-object/businessObjectGrouping.ts`（纯函数分组）
- `frontend/src/pages/business-object/businessObjectKind.ts`（对象类型/图标识别）
- `frontend/src/pages/business-object/businessObjectUiText.ts`（新文案 key + 双语兜底 + key 清单）
- `frontend/src/pages/business-object/BusinessObjectGroupSections.tsx` + `.module.css`（分组区块）
- `frontend/src/tests/c01BusinessObjectCards.test.tsx`（20 例）
- `frontend/e2e/v13-c01-business-object-cards.spec.ts` + `v13-c01.playwright.config.ts`
- `frontend/e2e/v13-c01-retry.spec.ts` + `v13-c01-retry.playwright.config.ts`

**修改**
- `frontend/src/pages/business-object/businessObjectCardMeta.ts`：拆 `department/user`；只读契约字段；新增 `releaseVersion`；移除旧合并/ACL 读取。
- `frontend/src/pages/business-object/BusinessObjectCardGrid.tsx` + `.module.css`：独立责任两行、类型图标、`fieldScope` 隐藏业务视角 code/域码、tooltip/aria 调整。
- `frontend/src/pages/business-object/businessObjectColumns.tsx`：新增状态列、责任归属两行列；显式列宽 + 名称/描述省略。
- `frontend/src/pages/business-object/BusinessObjectToolbar.tsx` + `.module.css`：分组选择（宽屏右区 + 窄屏筛选面板）。
- `frontend/src/pages/BusinessObjectPage.tsx`：URL `group`、分组渲染、卡片/分组分页、`classById`、卡片 `fieldScope/classById`、详情 `summary`。
- `frontend/src/pages/object-workbench/ObjectWorkbenchPage.tsx` / `ObjectWorkbenchIntro.tsx`：`summary` 可选 prop + 页头状态/责任标签。
- 测试适配（不降断言）：`businessObjectResponsibility.test.tsx`、`ui03BusinessObjectCards.test.tsx`、`businessObjectUsability.test.tsx`、`dataPerspective.test.tsx`。

**未改**：`frontend/src/i18n/*.ts`、后端 / alembic / 发布语义、既有 `docs/nav/**` 证据。

---

## 4. 回退设计

- 产品代码全部在单个前端提交内，`git revert 892ce586` 即回到 main 行为（无迁移、无数据写入、无 API 契约变化）。
- 新文案未入字典，回退不牵连 i18n。
- 隔离库 `qa_metadata_test_c01` 为独立 5434 测试库，可在验证后直接 `DROP DATABASE` 清理；不影响其他库。
