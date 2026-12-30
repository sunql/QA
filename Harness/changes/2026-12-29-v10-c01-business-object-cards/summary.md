# C01 · 总结（summary）

| 项 | 值 |
|---|---|
| 任务包 | C01｜业务对象卡片列表与字段契约收口（V1.0 收口 · C 线 · W1） |
| 基线 main | `d3d6731a8b5f5d047d32d17b397a9798ff3ffe7a` |
| B01 契约来源 | `origin/feat/v10-w0-batch-b03`（`c931e8e0`）`Harness/changes/2026-12-29-v10-b01-publish-responsibility-regression/design.md` §5 |
| 分支 | `feat/c01-business-object-cards` |
| 代码提交 | `892ce5862f8c73469cf24931bef0e8900539764e` |
| 证据提交 | 本目录随分支 HEAD（`git log --oneline feat/c01-business-object-cards -1`） |
| PR | 未开（按控制器要求）；未自动合并；未生产发布 |
| 结论 | **DONE（技术收口完成；无 BLOCKED；i18n 新 key 待控制器补入，当前双语兜底可用）** |

## 1. 交付内容（对应需求 ①②）

- **UI-V08 剩余样板视觉与业务语义**：在 #370/#380 既有页面上收口，不新建页面。
- **字段契约收口**：`readBusinessObjectCardMeta` 从旧合并 `responsibility` 改为独立的
  `{department, user, status, releaseVersion}`，只读 B01 契约字段；移除 `responsibility/owner/status/objectOwner` 兜底。
- **业务语义**：
  - 责任部门 / 责任人各自独立展示（卡片两行、列表两行、详情两标签）；缺项各自「待维护」；**不把部门当人**；
  - 发布状态严格按 B01 映射（`PUBLISHED/ARCHIVED/PENDING/DRAFT/null→待维护`），`null` 不回落已发布，未知回退原文；
  - 对象类型图标（供应商/物料/订单/到货/未知兜底）；
  - 分组：对象类型（头表类 `objectType`）/ 责任部门 / 责任人，缺字段进「未维护」组（排最后）；卡片与列表共用，URL `group=`；
  - 卡片/分组分页复用 URL `page`；详情页头显示同一套状态/责任字段（同一契约结果，不新增请求）。
- **范围待确认项评估**：
  - 卡片对象码 / 域码：纳入原标准（UI-V08 §3.2 + 视觉标准技术字段泄漏）且对样板造成真实差异 ⇒ **修**（业务视角隐藏，技术视角保留）；
  - 列表图谱标签：有用业务标识、UI-V15 已判业务列表 PASS ⇒ **保留（记后续）**；
  - 页标题（DEV-10）/ 英文系统 labels（DEV-17）：按任务书**不改**；
  - 自定义英文业务数据：**原文保留**（测试 + 实拍）。
- **回归**：搜索、过滤、分页、空态、失败态可恢复、重复 toast（实测 1 条）、权限（viewer 列表过滤 + 403）、长文本。
- **测试/证据**：20 条新单测 + 既有用例适配（不降断言）；全量 410 files / 4261 tests 全绿；`tsc -b` 通过；
  真实浏览器 1440×900 前/后实拍（正常/列表/缺字段/空态/技术/长名/英文/详情/分组/失败重试）+ 原始 JSON。

## 2. 验收状态（预期/实际/证据/结果 → 详见 `verification.md` §4）

| 验收项 | 结果 | 证据 |
|---|---|---|
| 真实数据矩阵（仅部门/仅人/都缺/都全 × 已发布/待维护/归档/草稿/PENDING） | ✅ PASS | `verification.md` §2；`evidence/api-business-objects-list.json`；`run-c01-after.json` |
| 两视图一致（列表/卡片）+ 详情一致 | ✅ PASS | §4.1；`shots/C01_{card,list}_normal_after_892ce586.png`、`C01_detail_both_after_892ce586.png` |
| 责任独立 / 缺失独立 / 不把部门当人 | ✅ PASS | 单测 + 实拍 |
| 分组切换（三维度 + 未维护组，卡片/列表） | ✅ PASS | `run-c01-after.json` groupTitles + `shots/C01_group_*` |
| 范围待确认项（卡片 code / 域 code / 图谱标签） | ✅ PASS（修/记后续已逐条） | §4.3 |
| 角色过滤、无权限服务端拒绝 | ✅ PASS | `evidence/authz-check.log`（viewer 列表 200 `[]`；详情/新建/改/删 403） |
| 错误态可恢复、重复 toast | ✅ PASS | `evidence/run-c01-retry.json`（toastCount=1；真实断后端→重启→点重试） |
| 技术字段与系统 labels / 英文自定义数据 | ✅ PASS | `shots/C01_technical_list_*`、`C01_english_custom_*`、单测 |
| 前端测试 / tsc / diff-check | ✅ PASS | `vitest-related.log`(219)、`vitest-full.log`(4261)、`tsc.log`、diff-check exit 0 |
| 1440×900 前后实拍 + 原型逐项差异 | ✅ PASS | §4.2、§5、§6 |
| i18n 文件未改 | ✅ PASS | `git diff d3d6731a -- frontend/src/i18n` 为空 |

## 3. 待控制器补入的 i18n key（需求 ⑨）

本包**未修改** `frontend/src/i18n/*.ts`；新文案在
`frontend/src/pages/business-object/businessObjectUiText.ts` 中「字典优先 + 双语兜底」，
控制器补入后自动生效。需补 9 个 key（zh-CN / en-US）：

| key | zh-CN | en-US |
|---|---|---|
| `businessObject.colHint.status` | 发布状态来自权威发布指针：已发布 / 已归档 / 草稿 / 待维护（未知）。 | Publish status comes from the authoritative release pointer: Published / Archived / Draft / To maintain (unknown). |
| `businessObject.columns.responsibility` | 责任归属 | Responsibility |
| `businessObject.colHint.responsibility` | 责任部门与责任人各自独立展示（来自头表类维护元数据）；缺哪项哪项显示「待维护」，部门不会被当作责任人。 | Responsible department and owner are shown independently (from the header class metadata); whichever is missing shows To maintain, and a department is never shown as the owner. |
| `businessObject.group.label` | 分组 | Group |
| `businessObject.group.none` | 不分组 | No grouping |
| `businessObject.group.type` | 按对象类型 | By object type |
| `businessObject.group.department` | 按责任部门 | By department |
| `businessObject.group.user` | 按责任人 | By owner |
| `businessObject.group.unassigned` | 未维护 | Unassigned |

既有复用 key（无需新增）：`ui03.objectStatus.*`、`nav05.objectCard.{pending,status,responsibleDepartment,responsibility}`、`enums.objectType.*`。

## 4. 改造文件清单

**新增**：`businessObjectGrouping.ts`、`businessObjectKind.ts`、`businessObjectUiText.ts`、
`BusinessObjectGroupSections.tsx/.module.css`、`c01BusinessObjectCards.test.tsx`、
`v13-c01-business-object-cards.spec.ts`、`v13-c01.playwright.config.ts`、
`v13-c01-retry.spec.ts`、`v13-c01-retry.playwright.config.ts`。
**修改**：`BusinessObjectPage.tsx`、`businessObjectCardMeta.ts`、`BusinessObjectCardGrid.tsx/.module.css`、
`businessObjectColumns.tsx`、`BusinessObjectToolbar.tsx/.module.css`、
`ObjectWorkbenchPage.tsx`、`ObjectWorkbenchIntro.tsx`、
`businessObjectResponsibility.test.tsx`、`ui03BusinessObjectCards.test.tsx`、
`businessObjectUsability.test.tsx`、`dataPerspective.test.tsx`。
**未改**：`frontend/src/i18n/*.ts`、后端/alembic/发布语义、历史证据。

## 5. 阻断 / 风险 / 下游

| 项 | 状态 | 说明 |
|---|---|---|
| 控制器 i18n 9 key | 待办（非阻断） | 当前双语兜底可用，不出现裸 key |
| D01 隔离库被外部重置 | 已绕开 | 本包使用独立库 `qa_metadata_test_c01`；记录于 `verification.md` §1 |
| 域/全局发布交叠 D-B01-01 | 已知限制 | UI 不二次推断；需 B2 迁移另行授权（B01 已登记） |
| 存量发布指针回填 B03-6 | 数据治理项 | 需业务授权（B01 已登记） |
| 下游 C02 | 可复用 | `frontend/e2e/v13-c01-business-object-cards.spec.ts` 可按 `NAV_C01_PHASE/NAV_C01_SHA/NAV_C01_SHOTS_DIR` 复用采图；分组选择 `bizobj-group-select`、分组标题 `bizobj-group-title-*`、卡片 `ont01-card-*` testid 稳定 |
| 未确认范围 | 不宣称 | 五档全量未重拍（本包按 1440×900）；`/object-workbench` 只读入口残留仍记 UI-V10（非本页） |

## 6. 约束遵守

- 未 mock 冒充真实验收（Playwright 未拦截 `/api/v1`，真实 18011 + 5434 独立库）；SKIP/取消未当 PASS。
- 未写 5433、未碰 5173/8000/5180/18000；未生产写入；未扩大权限；未隐式发布；未自动合并。
- 未修改 i18n 文件；未覆盖历史证据；修复可回退（见 `rollback.md`）。
