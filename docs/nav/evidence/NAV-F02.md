# NAV-F02 · V07 催货管理 390px 横向溢出修复与五档真实回归

> 状态：**IN_PROGRESS（启动骨架 + 改前复现已完成；修复/改后五档与交互断言进行中）**
> 责任人：**C 线**（NAV-F02 主）｜ 复测：D 线（F03/F07 负责更新原失败行）
> 日期：2027-01-02 ｜ 分支：`fix/nav-f02-v07-mobile-overflow` ｜ worktree：`.worktrees/nav-f02`
> 基线：`origin/main` = **`96dbb8e6`**（分支起点；改前采集时 HEAD = `96dbb8e6`）
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F02_V07催货移动端溢出.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 纪律：未写 5433 `qa_metadata`（只读核对）；未改共享栈 8000/5173；未改生产；未发送催货；未合并 PR；证据不含账号口令。

---

## 1. 四类清单（复用 / 仅补证 / 确需代码修改 / 阻塞）

| 类别 | 项 | 说明 / 依据 |
|---|---|---|
| **复用** | V07 路由与菜单叶 | `/procurement/chase`，菜单码 `item.procurementChase`（应用中心 → 采购协同 → 催货管理）；沿用 D04 菜单路径与授权身份口径 |
| **复用** | 隔离栈配方 | 复用 D04 `Harness/changes/2027-01-01-q4-d04-full-site-regression/tools/`（5434 `qa-pg-a1` 测试库克隆、uvicorn+vite 隔离端口、合成 admin、无 mock 真栈采集；`q4d04_run_stack.sh` / `q4d04_setup.py`） |
| **复用** | 既有失败证据 | `docs/nav/ui/shots/q4-d04/V07_procurement_chase_390x844.png`（只引用，不覆盖）；`UI-V14-FULLSITE.md` §3.2/§7（`scrollWidth 823 / clientWidth 390`） |
| **复用** | 既有前端测试 | `ProcurementChaseExport.test.tsx`、`chasePageDirtyMarker.test.tsx`、`applicationDirectoryChase.test.tsx`（既有用例保持通过） |
| **仅补证** | 其余四档（1440/1920/1280/1024） | D04 已判通过；本包用同账号同视口补改前/改后截图与宽度读数，验证无回归 |
| **仅补证** | 菜单打开/关闭、详情弹层、无明细、长供应商、决策弹层、空态、分页/导出/按钮触达 | 真实浏览器交互补证（不 mock、不改 DOM、不发送催货） |
| **确需代码修改** | `frontend/src/pages/ProcurementChasePage.tsx` | 三张表（列表 **ChaseDraft**、详情弹层 **ChaseLine** / **ChaseDecision**）均未设局部 `scroll.x` ⇒ 390 下表格按最小内容宽 799px 撑开工作区（823 > 390），弹层内容/正文也横向溢出（588/374、564/326）。需局部 `scroll.x`、必要时 `min-width:0`/按钮换行/长文本处理；**禁用根级 `overflow:hidden` 掩盖** |
| **确需代码修改** | 测试 | TDD 先补 390 失败断言（vitest 结构/渲染守卫 + 真实浏览器宽度断言），修复后转绿 |
| **阻塞** | 无（当前） | 隔离环境自建；如需正式候选 SHA 复测由 D/F07 统一冻结后复跑（本包只交 V07 页面与读数） |

---

## 2. 改前复现（2026-01-02，隔离栈，基线 `96dbb8e6`）

- 隔离栈：后端 `127.0.0.1:8073`（本 worktree 代码）→ 5434 专用库 `qa_metadata_test_navf02`（由 `qa_metadata_test_q4d04` 模板克隆，alembic **0235**，10 张催货单）；前端 `127.0.0.1:5223`（`VITE_API_BASE_URL=http://127.0.0.1:8073/api/v1`）。
- 合成身份：`navf02_admin`（admin 角色，仅存在于专用测试库；随机临时口令不落盘入库）。
- 采集脚本：`docs/nav/evidence/NAV-F02/measure_navf02.mjs`（真实 Chromium，`locale=zh-CN`、浅色、DPR 1、100% 缩放；390 用 `isMobile+hasTouch`；禁 `page.route`/mock/静态 HTML/改 DOM）。
- 原始读数：`docs/nav/evidence/NAV-F02/baseline_before_96dbb8e6.json`；改前全屏 PNG：`docs/nav/evidence/NAV-F02/before/`。

### 2.1 改前五档宽度读数（根 / 工作区 / 筛选栏 / 三张表）

> 口径：`根` = `document.documentElement`；`工作区` = `[data-testid="center-workspace-scroll"]`；`页面根` = 工作区第一层页面 `div`；`ChaseDraft` = 列表表；`ChaseLine` / `ChaseDecision` = 详情弹层内两表（弹层打开时测）。**该页无筛选栏**（无 `toolbar` 插槽、无输入/下拉筛选控件，`filterBar.present=false`）。

| 视口 | 根 client/scroll | 工作区 client/scroll | 页面根 client/scroll | 筛选栏 | ChaseDraft（content client/scroll，overflow-x） | 断言 |
|---|---|---|---|---|---|---:|
| 1440×900 | 1440 / 1440 | 1116 / 1116 | 1068 / 1068 | 无 | 1068 / 1068，visible | PASS |
| 1920×1080 | 1920 / 1920 | 1596 / 1596 | 1548 / 1548 | 无 | 1548 / 1548，visible | PASS |
| 1280×800 | 1280 / 1280 | 956 / 956 | 908 / 908 | 无 | 908 / 908，visible | PASS |
| 1024×768 | 1024 / 1024 | 936 / 936 | 888 / 888 | 无 | 888 / 888，visible | PASS |
| **390×844** | 390 / 390 | **390 / 823** | 342 / 799 | 无 | **342 / 799，visible** | **FAIL（复现 823 > 390）** |

390×844 最宽子元素定位：**`<table>`** `clientWidth=799 / scrollWidth=799 / rectWidth=799`；其父 `.ant-table-content` `clientWidth=342 / scrollWidth=799` 且 `overflow-x: visible`（不可局部滚动，直接撑开工作区至 **823**）。

### 2.2 改前 390 详情弹层（三张表之 ChaseLine / ChaseDecision）

| 元素 | clientWidth | scrollWidth | overflow-x | 说明 |
|---|---:|---:|---|---|
| `.ant-modal` | 374 / rect x=8.2 right=382 | — | — | 弹层本身在视口内（`max-width: calc(100vw - 32px)`） |
| `.ant-modal-content` | 374 | **588** | — | 内容横向溢出（+214） |
| `.ant-modal-body` | 326 | **564** | — | 正文横向溢出（+238） |
| ChaseLine（首行单 1 行明细） | 326 | **564** | visible | 不可横向滚动，右侧列被裁切 |
| ChaseDecision（首行单 0 条决策） | 326 | 326 | visible | 空态；有决策行时列宽合计需同样局部滚动 |

### 2.3 改前失败断言（TDD 红）

命令：`node docs/nav/evidence/NAV-F02/measure_navf02.mjs baseline`（`NAVF02_PHASE=before NAVF02_SHA=96dbb8e6`）→ 退出码 **1**。
失败项（节选）：
- `工作区横向溢出：center-workspace-scroll scrollWidth=823 > clientWidth=390`
- `ChaseDraft: 表格内容溢出容器（content.scrollWidth=799 > clientWidth=342）但容器不可横向滚动（overflow-x=visible）`
- `ChaseDraft: 横向滚至最右后末列表头/末列单元格不可见`
- `详情弹层内容横向溢出：modalContent scrollWidth=588 > clientWidth=374`
- `详情弹层 body 横向溢出：modalBody scrollWidth=564 > clientWidth=326`
- `ChaseLine: 表格内容溢出容器（content.scrollWidth=564 > clientWidth=326）但容器不可横向滚动（overflow-x=visible）`

390 菜单打开/关闭截图：`docs/nav/evidence/NAV-F02/before/V07_procurement_chase_390x844_menu_open_before_96dbb8e6.png` / `..._menu_closed_...png`（菜单开关本身正常；溢出在页面表格）。

---

## 3. 修复方案（待实施）

仅改 `frontend/src/pages/ProcurementChasePage.tsx` 与必要测试：
1. 列表 **ChaseDraft** 表：显式 `scroll={{ x: <列宽合计> }}`，列宽合计常量注释；长供应商/批次文本按列宽换行（或在必要时省略，不裁功能）。
2. 详情 **ChaseLine / ChaseDecision** 表：各加显式 `scroll={{ x: <列宽合计> }}`，弹层内表格局部横滚至末列。
3. 弹层在 390 的适配：`Descriptions` 响应式列数（`xs:1, sm:2`）；弹层 footer `Space` 允许换行（`wrap`）；列表操作区 `Space` 允许换行（`wrap`），保证按钮可触达。
4. **不使用**根级 `overflow: hidden` 掩盖溢出；不删除任何列/按钮；不改其他页面。
5. 回退口径：仅撤销本页（及本页测试）差异；`git revert` / 单文件恢复即可，不影响七中心外壳与其他线。

---

## 4. 待补：改后五档回归与交互断言

（修复完成后填写：改后五档宽度读数表、改前/改后同视口 PNG 清单、场景断言结果、vitest/tsc/build 退出码、剩余风险、给 D 线/F05 交接说明）

---

## 5. 证据文件清单（持续更新）

| 文件 | 说明 |
|---|---|
| `docs/nav/evidence/NAV-F02.md` | 本报告 |
| `docs/nav/evidence/NAV-F02/measure_navf02.mjs` | 真实浏览器测量/断言脚本（baseline / scenarios / empty） |
| `docs/nav/evidence/NAV-F02/baseline_before_96dbb8e6.json` | 改前五档 + 弹层宽度读数与断言（退出码 1） |
| `docs/nav/evidence/NAV-F02/before/*.png` | 改前全屏 PNG（五档 + 390 菜单开/关 + 弹层 + 表格右滚；历史 `q4-d04` 图仅引用） |
