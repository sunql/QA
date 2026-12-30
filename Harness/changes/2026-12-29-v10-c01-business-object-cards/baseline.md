# C01 · 基线（baseline）

- **任务包**：C01｜业务对象卡片列表与字段契约收口（《QA Harness 下一批收口 V1.0》· C 线 · W1）
- **基线 main**：`d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a`（#380 已合并；#369/#370/#371/#372/#373/#374/#380 均在 main）
- **B01 契约来源**：`origin/feat/v10-w0-batch-b03`（`c931e8e0`）的
  `Harness/changes/2026-12-29-v10-b01-publish-responsibility-regression/design.md` §5
  （本包按约定**未** merge W0 分支）
- **本包分支**：`feat/c01-business-object-cards`（worktree `.worktrees/c01`，从 `origin/main` 建）
- **代码提交**：`892ce5862f8c73469cf24931bef0e8900539764e`（证据提交见 `summary.md`）
- **开工核对时间**：2026-12-29 23:43–23:44（北京时间）

---

## 1. 前置条件核对

| 前置 | 结果 | 证据 |
|---|---|---|
| G380（#380 已合并 + main 基线） | ✅ `origin/main` = `d3d6731a`；`git merge-base --is-ancestor origin/main HEAD` 通过 | `git log --oneline origin/main` |
| #370 责任/发布契约已在 main | ✅ `694b8d00` 含迁移 `0234`、`business_object_publish.py`、`BusinessObjectRead` 7 个可空字段 | `docs/nav/evidence/UI-B03.md`、`backend/app/domain/schemas.py:4126` |
| #380 整改已在 main | ✅ DEV-07/09/12/16/19/18/20 已在 `d3d6731a` | `git show --stat d3d6731a` |
| B01 契约（§5 字段 / 映射 / 缺失语义 / 权限 / 已知限制） | ✅ 已读（见 §2） | `git show origin/feat/v10-w0-batch-b03:Harness/changes/.../design.md` |
| UI-V15 改后实拍 + 61 行判定表 | ✅ 既有证据（未重拍/未覆盖） | `origin/feat/v10-w0-batch-b03:docs/nav/evidence/UI-V15.md` |
| 隔离环境（D01） | ⚠️ 运行中（5181→18001 / PG 5434 `qa_metadata_test_d01` 0234），但**开工后实测该库在 23:46 被外部重置**（users/organizations/roles 归零、C01 种子消失）⇒ 本包改用**独立库 `qa_metadata_test_c01`（5434，alembic 0234）** 与独立端口 **5191（vite）→ 18011（uvicorn）**；未碰 5173/8000/5433、未碰 5180/18000 | `verification.md` §1 |

---

## 2. B01 稳定契约（本包消费口径）

| JSON 字段 | 类型 | 空值语义 | UI 口径 |
|---|---|---|---|
| `publishStatus` | `str \| null` | `null` = 未知（指针空/存量），**不得回落「已发布」** | `null` → 既有 `nav05.objectCard.pending`（待维护）；`PUBLISHED/ARCHIVED/PENDING/DRAFT` → `ui03.objectStatus.*` |
| `publishedReleaseId` | `int \| null` | 指针本身 | 仅用于状态标题附注（版本） |
| `publishedReleaseVersion` | `str \| null` | 无指针 | 状态 title 附注 |
| `responsibleDepartment` / `responsibleDepartmentName` | `str \| null` | 标识保留、显示名 null（未建立关联=未填） | 只显示显示名；null → 待维护（不显示标识冒充名字） |
| `responsibleUser` / `responsibleUserName` | `str \| null` | 同上 | 只显示显示名；null → 待维护（**不伪造人名**） |

- 状态映射（唯一）：`ACTIVE→PUBLISHED`、`ARCHIVED→ARCHIVED`、`VALIDATED→PENDING`、`DRAFT→DRAFT`、指针空/未知→`null`。
- 部门/责任人**各自独立**；禁止用 `objectOwner`（ACL 归属）顶替；标识与显示名分离。
- 已知限制：域/全局发布交叠可能显示 `ARCHIVED`（D-B01-01）——**UI 不得二次推断**；存量对象 `publishStatus=null` 是既定口径。
- 权限：可见性沿用 `resolveObjectDirectoryScope`；不可见对象不出现；详情/写面 403 且不泄漏受限元数据。

---

## 3. 已实现 vs 尚缺（对照 UI-V08 / 原型 / B01）

### 3.1 已实现（复用，不重做）

| 项 | 现状（main） | 说明 |
|---|---|---|
| 卡片网格自适应（#366） | `BusinessObjectCardGrid` + `CardSurface` | 白底 / 1px #DFE6EF / 10px 圆角 / 14px 间距 / 无投影 / 无抬升 |
| 卡片信息顺序 | 图标 → 名称 → 业务域 → 状态 → 责任 → 描述 → 图标签/附域 | UI-03 已对齐原型 |
| 卡片字号/标题色/搜索宽/首排卡片顶 | 正文 14 / 辅助 13 / 标题 20·#161B22 / 宽搜索 / 首排顶 239px | #369/#371/#380 已闭合 |
| 责任/发布真实字段 | `BusinessObjectRead` 7 字段 + 迁移 0234 | #370/B01 |
| 业务视角列表隐藏技术字段（对象代码/域码） | `businessObjectFieldVisibility.ts` + 列表列按作用域裁剪 | #380 DEV-20 |
| 只读写面收口 | `canMaintainObjects` 同口径（新建/建模） | #380 DEV-18 |
| 单条 toast / 失败重试恢复身份 | 全局 error 单槽位 + identityRestoreNonce | #380 DEV-16/19 |
| 双视角只一组 | 二级栏唯一入口 | #380 DEV-07 |
| 帮助默认收起 / 页面标题 / 英文保留中文（用户决定） | `BusinessObjectIntro` / 标题「业务对象」(DEV-10 待用户) / DEV-17 不修 | 既有证据；本包不改 |

### 3.2 尚缺 / 真实差异（本包修复）

| 编号 | 缺口（复现） | 依据 | 处置 |
|---|---|---|---|
| GAP-01 | 卡片把「责任人」合并成一行（`responsibleUserName ?? responsibleDepartmentName`）：**只有部门时把部门显示成责任人**；部门未独立展示 | C01 §2.2「责任人/部门独立展示；缺字段各自待维护，**不把部门当人**」；B01 §5.3 | **修**：`readBusinessObjectCardMeta` 拆 `department` / `user`；卡片两行独立「责任部门 / 责任人」，缺项各自「待维护」 |
| GAP-02 | 列表视图**无状态 / 责任字段**（只有名称/域/图标签/描述/操作）⇒ 与卡片两视图不一致 | C01 §2.2 + 验收「两视图一致」 | **修**：列表加「状态」「责任归属（责任部门/责任人两行独立）」列，共用 `businessObjectCardMeta` 映射 |
| GAP-03 | 无分组能力（对象类型 / 责任部门 / 责任人 / 未维护组） | C01 §2.2 | **修**：`businessObjectGrouping.ts` + 组区块组件 + 工具条分组选择 + URL `group=`（卡片与列表共用） |
| GAP-04 | 卡片业务视角仍显示对象码（链接内）与域码原值（主域/附域） | UI-V08 §3.2「对象码、域码、DWD 和 SQL 放详情技术区」；视觉标准通用「技术字段泄漏」；原型卡片只有图标/名称/中文域/状态 | **修**：业务视角卡片隐藏对象码与域码原值（tooltip 同步不含码）；技术视角保留；图标签保留 |
| GAP-05 | 卡片图标统一 `AppstoreOutlined`，未区分对象类型 | UI-V08 §3.3「沿用图标库区分供应商、物料、订单、到货，未知类型有兜底」 | **修**：`businessObjectKind.ts` 识别 supplier/material/order/receipt/unknown + 对应图标与 `data-kind` |
| GAP-06 | 卡片视图无分页 UI（`pagedRows` 被截到第一页却无翻页入口） | C01 §2.4「验证…分页」；列表/卡片一致 | **修**：卡片与分组视图均渲染 `Pagination`（复用 URL `page` 与模板 pageSize） |
| GAP-07 | 详情页头只显示 `objectOwner`（ACL）等标签，不显示发布状态 / 责任部门 / 责任人 ⇒ 列表/卡片/详情不一致 | C01 §2.4「验证列表/卡片详情一致」 | **修**：`BusinessObjectPage` 把已请求的 `getBusinessObject` 结果传给 `ObjectWorkbenchPage`；页头展示同一套状态/责任部门/责任人 |
| GAP-08 | 新增文案需入 i18n（i18n 文件控制器独占） | C01 硬约束 + B01 §5.6 | **不直接改 i18n**：`businessObjectUiText.ts` 字典优先 + 双语兜底；待补 key 清单见 `summary.md` §待控制器 |
| 后-01 | 列表「图标签」在业务视角的显示 | C01 §2.3 待确认项 | **评估后保留**：图标签=本体类名，是有用业务标识；UI-V15 判定表第 55 行已判业务列表含图标签 PASS ⇒ 不隐藏，不属本包修复 |
| 后-02 | 页标题「业务对象」vs 原型「业务对象管理」 | DEV-10（待用户裁定） | **不改**（任务书明确） |
| 后-03 | 英文态叶标签 / 数据域名保留中文 | DEV-17（用户决定保留） | **不改** |
| 后-04 | 域/全局发布交叠可能显示 ARCHIVED | B01 D-B01-01 已知限制 | **不在 UI 二次推断**；卡片只消费 `publishStatus` |

---

## 4. 本包不改动项（边界）

- 不改后端 / 迁移 / 发布语义 / 数据模型（B01 §5 契约已稳定）。
- 不改 `frontend/src/i18n/*.ts`（控制器独占）。
- 不新建复制页面：复用 `BusinessObjectPage` / `BusinessObjectCardGrid` / `BusinessObjectToolbar` / `ObjectWorkbenchPage`。
- 不重拍/不覆盖 `docs/nav/evidence/UI-V15*.md`、`docs/nav/ui/**` 历史证据。
- 不写 5433；不碰 5173/8000/5180/18000；不生产写入；不自动合并。
