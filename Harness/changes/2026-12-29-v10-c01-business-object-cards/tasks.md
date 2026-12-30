# C01 · 任务清单（tasks）

| # | 任务 | 状态 | 证据 |
|---|---|---|---|
| T1 | 核对基线（main `d3d6731a`）、B01 契约（W0 分支 design §5）、#370/#380 实现、UI-V15 既有证据；确认 DEV-20 已做不重复、DEV-10/17 不改 | ✅ DONE | `baseline.md` |
| T2 | 核对 D01 隔离环境；因 `qa_metadata_test_d01` 被外部重置，自建独立库 `qa_metadata_test_c01`（5434 / 0234）+ 独立后端 18011 + 独立前端 5191 | ✅ DONE | `verification.md` §1；`evidence/seed-c01.sql` |
| T3 | 造真实数据矩阵（仅部门/仅人/都缺/都全 × 已发布/待维护/归档/草稿/PENDING；幽灵标识；未绑类；长名；自定义英文；物料图标） | ✅ DONE | `evidence/seed-c01.sql`、`evidence/api-business-objects-list.json` |
| T4 | 改前 1440×900 实拍基线（正常/列表/缺字段/空态/技术/长名/英文/详情） | ✅ DONE | `evidence/shots/*_before_d3d6731a.png`、`evidence/run-c01-before.json` |
| T5 | 先写失败用例（新契约/独立责任/图标/分组/分页/详情） | ✅ DONE（import 缺失级 RED，随后实现转 GREEN） | `frontend/src/tests/c01BusinessObjectCards.test.tsx` |
| T6 | 实现字段契约收口：`readBusinessObjectCardMeta` 拆部门/责任人、只读 B01 字段 | ✅ DONE | `businessObjectCardMeta.ts` |
| T7 | 卡片：责任部门/责任人独立两行；缺项各自「待维护」；不把部门当人 | ✅ DONE | `BusinessObjectCardGrid.tsx` + 测试 |
| T8 | 卡片业务视角隐藏对象码/域码（技术视角保留）；图标签保留 | ✅ DONE | `businessObjectFieldVisibility.ts` 复用 + 测试 + 实拍 |
| T9 | 对象类型图标（供应商/物料/订单/到货/未知兜底） | ✅ DONE | `businessObjectKind.ts` + 实拍 `C01_card_normal` |
| T10 | 列表与卡片一致：状态列 + 责任归属两行；列宽/省略；业务隐藏代码列、技术保留 | ✅ DONE | `businessObjectColumns.tsx` + 实拍 `C01_list_normal` / `C01_technical_list` |
| T11 | 分组切换：对象类型 / 责任部门 / 责任人 + 未维护组（卡片与列表） | ✅ DONE | `businessObjectGrouping.ts`、`BusinessObjectGroupSections.*`、`BusinessObjectToolbar.tsx`、`BusinessObjectPage.tsx`、实拍 `C01_group_*` |
| T12 | 卡片分页与分组分页（URL `page`） | ✅ DONE | `BusinessObjectPage.tsx` + 测试"卡片分页/分组分页" |
| T13 | 详情页头展示同一套状态/责任部门/责任人 | ✅ DONE | `ObjectWorkbenchIntro.tsx` / `ObjectWorkbenchPage.tsx` + 测试 + 实拍 `C01_detail_both` |
| T14 | 权限/错误态/重复 toast/长文本/自定义英文 回归 | ✅ DONE | `evidence/authz-check.log`、`evidence/run-c01-retry.json`（toastCount=1）、测试 + 实拍 |
| T15 | 运行相关单测 + tsc + `git diff --check` + 全量前端单测 | ✅ DONE | `verification.md` §3；`evidence/vitest-*.log`、`tsc.log` |
| T16 | 改后 1440×900 实拍（含分组/详情/失败重试）并写并排差异表 | ✅ DONE | `evidence/shots/*_after_892ce586.png`、`run-c01-after.json`、`run-c01-retry.json` |
| T17 | 六项交付物 + UI-V08 evidence + 待控制器 i18n key 清单 | ✅ DONE | 本目录 6 文件 + `docs/nav/evidence/UI-V08.md` |
| T18 | 提交并推送分支（不自动合并、不开 PR）；通知下游 C02 | ⏳ 本文件提交后执行 | `summary.md` §提交 |

## 未做 / 后续（明确边界）

| 项 | 原因 | 责任 |
|---|---|---|
| 控制器补 9 个 i18n key | i18n 文件控制器独占（硬约束） | 控制器 / A 线 |
| DEV-10 页标题文案 | 用户裁定未下 | 控制器/用户 |
| 域/全局发布交叠 D-B01-01 | 需新增迁移（B01 边界外），UI 不做二次推断 | 控制器 / B 线 |
| 存量对象发布指针回填 B03-6 | 需业务授权，B01 登记为数据治理项 | D 线 / 业务负责人 |
| `/object-workbench` 建模入口只读残留（UI-V10） | 非本页（#380 已登记后续） | 后续包 |
| 146 行以外新增场景（1440 之外五档全量重拍） | 本包验收只要求 1440×900 前后实图；五档已在 UI-V15 既有证据 | D 线 / C02 |
