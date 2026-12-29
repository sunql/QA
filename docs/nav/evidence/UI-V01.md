# UI-V01 · 原型与设计参数冻结（V1.3 样板作用域）

> 状态：**REUSE（标准值对齐部分）** ｜ 日期：2026-12-29 ｜ 基线：`origin/main` = `dc014617`
> 任务书：`docs/1227/QA_NAV_UI_Harness_V1.3/任务/UI-V01_原型与设计参数冻结.md`
> 标准：`docs/1227/QA_NAV_UI_Harness_V1.3/视觉验收标准.md`「桌面样板判定」表
> 设计依据：`docs/1227/QA_NAV_UI_Harness_V1.3/参考/最早确认UI原型.png`（883×912）

## 1. 原型实测（量自原型 PNG，CSS 像素）

| 区域 | 实测 | 标准 | 结论 |
|---|---|---|---|
| 通栏白色区 | y 0..61 → 62px | 64±2px | ✓ 一致 |
| 一级轨 | x 0..89 → 90px | 88±2px | ✓ 一致 |
| 二级栏 | x 90..323 → 234px | 236±2px | ✓ 一致 |
| 工作区 | x 324 起（88+236） | — | ✓ 一致 |
| 一级选中底 / 轨底 | #3267A2 / #172C48 | 同 | ✓ 一致 |
| 二级底 / 选中底 | #F4F8FC / #DCE9FA | 同 | ✓ 一致 |
| 卡片边框 | #DFE6EF | 同 | ✓ 一致 |

原型画布边框与底部说明**不进产品**（任务书明示）。

## 2. 改前缺口 → 改后

| 标准项 | 标准值 | 改前 | 改后 |
|---|---|---|---|
| 通栏高度 | 64±2px | 72px | **64px**（样板作用域内） |
| 一级普通文字 | #B8CBE0 | #b9c9dd | **#b8cbe0**（样板作用域内） |
| 二级中心标题 | 18px | 16px | **18px** |
| 二级分组 | 16px | 14px | **16px** |
| 二级叶子选中文字 | #2563C5 | #215ba4 | **#2563c5** |
| 工作区标题 | 20px/600 | 22px | **20px** |
| 标题色 | #161B22 | 随主题正文色 #0f172a | **#161b22**（样板作用域内） |
| 卡片名称 | 16px 突出 | 14px | **16px** |
| 真实已发布绿 | #21966A | antd 预设 success | **#21966a** |
| 卡片边框/圆角/间距 | #DFE6EF / 8–10px / 14–16px | 已达标 | 保持 |
| 一级 88px / 二级 236px / 选中底 #3267A2 / #DCE9FA / 叶 14px | — | 已达标 | 保持 |
| 辅助文字 | #64748B | 已达标（全局 token） | 保持 |

## 3. 实现方式：样板作用域（UI-V01「样板启用和关闭方法」）

- 新增 `frontend/src/theme/navSampleScope.ts`：
  - `isNavSamplePath()`：样板路由 = `/business-objects` 及其详情（**唯一判定入口**）；
  - `NAV_SAMPLE_SCOPE_VARS`：标准值 → CSS 变量映射（逐条对应上表）；
  - `useNavSampleScope()`：**样板路由 + 浅色主题** 才启用（暗色模式与普通路由零影响）；
  - `navSampleScopeStyle()`：未启用 ⇒ `undefined` ⇒ 组件走全局默认值 ⇒ **关闭样板即还原**。
- 挂载点：两个外壳根节点（`CentersShell` 的 `.centersShell`、`LegacyShell` 的 `AppShell`），
  变量向下级联到通栏 / 一级轨 / 二级栏 / 工作区标题 / 卡片。
- 消费点全部写成 `var(--xxx, <改标准前的全局默认值>)`：
  `centers.module.css`（二级中心标题）、`layout.module.css`（二级分组）、
  `pageHeader.module.css`（标题色）、`BusinessObjectCardGrid.module.css`（卡片名称 16px、已发布绿）。
- **全局 token 一律未改**（`--header-height` 仍 72px、`--page-title-font-size` 仍 22px）⇒
  非样板路由的既有版式零变化（回归由既有断言守住）。

## 4. 验证

- 新增 `frontend/src/tests/navSampleScope.test.tsx`（10 例）：路由判定 / 开关 / 标准值逐条 / 全局 token 未改。
- 新增 `frontend/src/tests/navSampleScopeApply.test.tsx`（3 例）：**渲染层**验证外壳根节点真的挂上
  样板变量（样板路由+浅色 ⇒ 挂；普通路由 ⇒ 不挂；样板路由+暗色 ⇒ 不挂）。
- 既有相关套件：`AppLayoutCenters` / `PageHeader` / `ui03BusinessObjectCards` /
  `cssVariables` / `tokens` 全绿（7 files / 81 tests）。
- `npx tsc -b` exit 0；全量 `vitest run --coverage` 见下方记录。

## 5. 未覆盖（属其它包，不在本包范围）

- UI-V07 搜索与操作栏（宽搜索占剩余宽度、主操作合并下拉、域改可搜索单选、状态/视图/数量靠右）——
  属 C 线独立包，本包只冻结视觉参数，未改工具栏结构。
- UI-V08 卡片技术字段下移（对象码/域码/DWD/SQL 移入详情技术区）。
- UI-B03 后端发布状态与责任契约（`BusinessObjectRead` 仍无 status/responsibility 字段，
  故卡片状态恒为「待维护」，已发布绿在契约补齐前无法实测）。
- 样板启用方法目前为**路由 + 主题**判定（G1 用户确认后再决定是否推广为全站）。
