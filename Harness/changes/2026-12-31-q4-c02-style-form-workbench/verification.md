# Q4-C02 · verification

> 环境：worktree `.worktrees/q4-c02`，基点 `7d521874`；前端 `frontend/node_modules` 软链到主仓库。
> 共享栈（只读、禁写）：5433 `qa_metadata` / 8000 backend / 5173 frontend。
> 日期 2026-12-31 ｜ **本包不代签、不发布、不合并、不推 main、不开 PR**

## 1　类型与测试（主控实跑，非代理自报）

| 检查 | 命令 | 结果 |
|---|---|---|
| 类型 | `cd frontend && npx tsc -b` | **零错误** ✓ |
| 前端全量 | `cd frontend && npx vitest run` | **410/410 文件、4267/4267 用例全绿** ✓（79s） |

> ⚠️ 记一个**易踩的坑**：`npx tsc -b --noEmit` 会报 **TS6310**
> （「Referenced project may not disable emit」）—— **构建模式不能配 `--noEmit`**。
> 正确用法是 `npx tsc -b`。这是**命令用法问题，不是代码缺陷**。

## 2　既有测试回归的定位与处置（**主控独立实证**）

### 2.1 现象
`npx vitest run` 首轮：**409/410 文件通过**，2 个失败在 `src/pages/__tests__/ont_02.test.tsx`：
- 「未绑定的对象：查实例 / 发布按钮禁用并解释原因」→ `Unable to find ... name "版本与运行"`
- 「权限治理段展示服务端判定的能力位与受限原因」→ `Unable to find ... name "权限治理"`

### 2.2 定位（**可复现的因果判定**）
把组件改动临时回退到基点（`git checkout -- frontend/src/pages/ frontend/src/theme/navSampleScope.ts`）后
重跑该文件 ⇒ **24 passed** ⇒ **失败由本次改动引起**，不是既有 flake、不是环境问题。

### 2.3 根因
本次按任务书 §2.3 引入 `SECTIONS_BY_PERSPECTIVE`（业务 = 定义/指标/知识；技术 = 类映射血缘/版本），
⇒ **业务视角不再显示「权限治理」「版本与运行」**；
而那 2 个用例**编码的是旧行为**（所有分区在业务视角都可见）。

### 2.4 处置（按任务书口径修正，**不是掩盖**）
`ont_02.test.tsx` 的 `renderPage(code)` 扩为 `renderPage(code, perspective)`，
技术视角用例包 `DataPerspectiveProvider`（与 `c01BusinessObjectCards.test.tsx` 既有写法一致）⇒
这 2 个用例改为**技术视角**渲染。改后该文件 **24 passed**。

⚠️ **同时修掉一个测试自身缺陷**：`objectWorkbenchLabels.test.tsx` 的身份切换用例在**同一用例内
两次 render** ⇒ testing-library 只在用例之间自动清理 ⇒ `getByRole("button", {name:"建模向导"})`
命中**多个元素** ⇒ 加 `cleanup()` 后修正。

## 3　新增测试

`src/tests/objectWorkbenchLabels.test.tsx`：
- 技术视角用例：类 / 映射 / 血缘三个入口存在；技术分区（定义/数据与知识/权限治理/版本与运行）可见
- 身份切换用例：普通账号**看不到**建模向导；`["user","admin"]` ⇒ 入口出现且可打开向导

`src/pages/__tests__/ont_02.test.tsx`：2 个用例改为技术视角（见 §2.4）。

## 4　未验证项（**如实登记，不掩盖**）

- ❌ **`/business-objects`（V31 样板）实机截图对照** —— 本包只做了单测与类型回归，
  **未做 Playwright 实拍**。⇒ 待 C04 第一轮现场复拍时一并取证（`tasks.md` T10）
- ❌ **暗色模式下的共用样式回归**（任务书历史边界 UI-V05 要求）⇒ T11
- ❌ **移动端（≤390px）表单实拍** ⇒ T12
- ❌ **`v32-object-workbench` 启用的样式变更前后对照** ⇒ T13（行为变更已记录）
- ❌ **共享栈现场（5173/8000）未做任何改动** ⇒ 本包改动全部在源码层，**未重建前端镜像**
  ⇒ 共享栈仍是旧 bundle

## 5　越界核查

| 项 | 结论 |
|---|---|
| 产品代码 | 仅 `frontend/src/pages/**` + `frontend/src/theme/navSampleScope.ts` + 两个测试文件 |
| `frontend/src/i18n/*.ts` | **未改** ✓（新文案复用既有键） |
| CI 定义 / 判据文件 / CI 基线 | **未改** ✓ |
| 共用 SSOT（`UI-V15.md` 等 5 个） | **未改** ✓ |
| 5433 | **零写入** ✓（本包无需连库） |
