# NAV-F02 · V07 催货管理 390px 横向溢出修复与五档真实回归

> 状态：**DONE（待 D 线复测 / F07 候选冻结复跑）**
> 责任：**C 线**（NAV-F02 主）｜ 复测 / 原失败行更新：**D 线**（NAV-F03 / NAV-F07）
> 日期：2027-01-02 ｜ 分支：`fix/nav-f02-v07-mobile-overflow` ｜ worktree：`.worktrees/nav-f02`
> 基线：`origin/main` = **`96dbb8e6`**
> 提交：`0cca80bf`（改前复现骨架 + 证据脚本）· `49e3c53f`（页面修复 + 布局守卫测试）· 其余证据/测试适配见本分支 HEAD
> 产品改动 SHA：**`49e3c53f`**（`frontend/src/pages/ProcurementChasePage.tsx`）
> 任务书：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/任务/NAV-F02_V07催货移动端溢出.md`
> 总控：`docs/1230/QA_NAV_F01-F08_Harness_V1.3/00_总控与派单顺序.md`
> 纪律：未写 5433 `qa_metadata`（只读核对）；未改共享栈 8000/5173；未改生产；未发送催货；未合并 PR；证据不含账号口令。

---

## 1. 四类清单（复用 / 仅补证 / 确需代码修改 / 阻塞）

| 类别 | 项 | 说明 / 依据 |
|---|---|---|
| **复用** | V07 路由与菜单叶 | `/procurement/chase`，菜单码 `item.procurementChase`（应用中心 → 采购协同 → 催货管理）；沿用 D04 菜单路径与授权身份口径 |
| **复用** | 隔离栈配方 | 复用 D04 `Harness/changes/2027-01-01-q4-d04-full-site-regression/tools/`（5434 `qa-pg-a1` 测试库克隆、uvicorn+vite 隔离端口、合成 admin、无 mock 真栈采集） |
| **复用** | 既有失败证据 | `docs/nav/ui/shots/q4-d04/V07_procurement_chase_390x844.png`（只引用，不覆盖）；`UI-V14-FULLSITE.md` §3.2/§7（`scrollWidth 823 / clientWidth 390`） |
| **复用** | 既有前端测试 | `ProcurementChaseExport.test.tsx`、`chasePageDirtyMarker.test.tsx`、`applicationDirectoryChase.test.tsx`（保持通过；其中 `chasePageDirtyMarker` 1 处选择器因 scroll.x 的隐藏 measure row 做必要适配，见 §4.5） |
| **仅补证** | 其余四档（1440/1920/1280/1024） | D04 已判通过；本包同账号同视口补改前/改后截图与宽度读数，验证无回归 |
| **仅补证** | 菜单打开/关闭、详情弹层、无明细、长供应商、决策弹层、空态、分页/导出/按钮触达 | 真实浏览器交互补证（不 mock、不改 DOM、不发送催货） |
| **确需代码修改** | `frontend/src/pages/ProcurementChasePage.tsx` | 三张表（列表 **ChaseDraft**、详情弹层 **ChaseLine** / **ChaseDecision**）未设局部 `scroll.x` ⇒ 390 下表格按最小内容宽 799px 撑开工作区（823 > 390），弹层 body 564/326 横向溢出。已加显式 `scroll.x`（1220/890/600）、列宽、`Space wrap`、`Descriptions` 响应式 `xs:1`；未用根级 `overflow:hidden`，未删列/按钮 |
| **确需代码修改** | 测试 | TDD 先写 390 失败断言（真实浏览器断言 script + vitest 守卫），修复后转绿 |
| **阻塞** | 无 | 隔离环境自建；正式候选 SHA 冻结后由 D/F07 同版本复跑（本包交 V07 页面、读数与脚本） |

---

## 2. 隔离环境与配置（脱敏）

- **改前/改后五档基线库**：5434 `qa_metadata_test_navf02`（由 `qa_metadata_test_q4d04` 模板克隆，alembic **0235**，10 张催货单，未改数据；只新增合成 admin）。**未写 5433 `qa_metadata`**。
- **场景库**：5434 `qa_metadata_test_navf02_scn`（同模板克隆 + `seed_scenarios.py` 合成 19 张：无明细/长供应商/READY_TO_SEND+2 决策/16 张分页行；合计 29 张 > pageSize 20；空态用例在专用库内 TRUNCATE 后采集）。
- **后端**：`127.0.0.1:8073`（本 worktree 代码，uvicorn），`DATABASE_URL=...5434/qa_metadata_test_navf02(_scn)`；`ENABLE_NAV_CENTERS=true`、`AUTH_MODE=real`、`RATE_LIMIT_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=false`、`KNOWLEDGE_VECTOR_SYNC_ENABLED=false`、`DOCS_EMBEDDING_ENABLED=false`、CORS 仅 `127.0.0.1:5223 / localhost:5223`；随机 JWT_SECRET 仅进程内存。
- **前端**：`127.0.0.1:5223`（vite dev），`VITE_API_BASE_URL=http://127.0.0.1:8073/api/v1`。
- **身份（脱敏）**：`navf02_admin`（admin 角色，合成管理员，仅存在于专用测试库；随机临时口令经 `/tmp/navf02_pw` / 环境变量传入，不写入仓库/证据/日志，用毕删除）。
- **采集**：`docs/nav/evidence/NAV-F02/measure_navf02.mjs`（真实 Chromium，`locale=zh-CN`、浅色、DPR 1、100% 缩放；390 使用 `isMobile+hasTouch`；**禁 `page.route`/mock/静态 HTML/改 DOM**）；每次运行记录 `POST /auth/login` 之外无任何写请求；场景运行全程无 `/procurement/chase` 写接口。
- **时间**：2027-01-02 11:19–11:35 CST（改前 11:20–11:22；改后 11:25–11:31；验证 11:29–11:35）。

---

## 3. 改前复现（基线 `96dbb8e6`，退出码 1 = 预期红）

原始读数：`docs/nav/evidence/NAV-F02/baseline_before_96dbb8e6.json`；改前全屏 PNG：`docs/nav/evidence/NAV-F02/before/`；日志：`logs/before_baseline.log`。

| 视口 | 根 `doc.client/scroll` | 工作区 `client/scroll` | 页面根 `client/scroll` | 筛选栏 | ChaseDraft content `client/scroll`，overflow-x | 断言 |
|---|---|---|---|---|---|---|
| 1440×900 | 1440 / 1440 | 1116 / 1116 | 1068 / 1068 | 无 | 1068 / 1068，visible | PASS |
| 1920×1080 | 1920 / 1920 | 1596 / 1596 | 1548 / 1548 | 无 | 1548 / 1548，visible | PASS |
| 1280×800 | 1280 / 1280 | 956 / 956 | 908 / 908 | 无 | 908 / 908，visible | PASS |
| 1024×768 | 1024 / 1024 | 936 / 936 | 888 / 888 | 无 | 888 / 888，visible | PASS |
| **390×844** | 390 / 390 | **390 / 823** | 342 / 799 | 无 | **342 / 799，visible** | **FAIL（复现 823 > 390）** |

- 390 最宽子元素：`<table>` `clientWidth=799 / scrollWidth=799 / rectWidth=799`；父 `.ant-table-content` `clientWidth=342 / scrollWidth=799 / overflow-x: visible`（不局部滚动，直接撑开工作区 823）。
- 390 详情弹层（首行单 1 行明细 0 决策）：`.ant-modal` rect `x=8.2 width=373.8 right=382`；`modalContent 374 / 588`；`modalBody 326 / 564`；**ChaseLine content 326 / 564，overflow-x: visible**（末列不可达）；ChaseDecision 326 / 326（空态）。
- 390 菜单打开/关闭：菜单开关正常（打开可见、关闭不可见）；溢出在页面表格。
- 失败断言原文（脚本输出节选）：
  - `工作区横向溢出：center-workspace-scroll scrollWidth=823 > clientWidth=390`
  - `ChaseDraft: 表格内容溢出容器（content.scrollWidth=799 > clientWidth=342）但容器不可横向滚动（overflow-x=visible）`
  - `ChaseDraft: 横向滚至最右后末列表头/末列单元格不可见`
  - `详情弹层内容横向溢出：modalContent scrollWidth=588 > clientWidth=374`
  - `详情弹层 body 横向溢出：modalBody scrollWidth=564 > clientWidth=326`
  - `ChaseLine: 表格内容溢出容器（content.scrollWidth=564 > clientWidth=326）但容器不可横向滚动（overflow-x=visible）`
- **TDD vitest 红**：`npx vitest run procurementChaseMobileLayout` → 退出码 **1**，3 failed（新守卫在修复前全红；日志 `logs/vitest_red_new_test.log`）。

---

## 4. 修复与验证结果

### 4.1 修复要点（最小改动，仅催货页）

`frontend/src/pages/ProcurementChasePage.tsx`（commit `49e3c53f`）：
1. **三表局部 `scroll.x`**（显式列宽合计，不用 `max-content`）：
   - ChaseDraft：`DRAFT_TABLE_SCROLL_X = 1220`（300+140+200+80+160+120+220；批次列补 `width:160`）；
   - ChaseLine：`LINE_TABLE_SCROLL_X = 890`（140+70+200+90+110+90+190；物料列补 `width:200`）；
   - ChaseDecision：`DECISION_TABLE_SCROLL_X = 600`（90+120+220+170；意见列补 `width:220`）。
2. **按钮换行**：列表行操作区 `<Space size={4} wrap>`、详情弹层 footer `<Space wrap>`（保证 390 下按钮可触达/可换行）。
3. **弹层窄屏适配**：`Descriptions column={{ xs: 1, sm: 2, md: 2, lg: 2, xl: 2, xxl: 2 }}`（390 单列，`>=576` 恢复 2 列）。
4. **未使用根级 `overflow:hidden`**；未删任何列/按钮/功能；未改七中心外壳或其他页面。
5. **必要测试适配**：`chasePageDirtyMarker.test.tsx` 的 `getByText("操作")` 改为 `getByRole("columnheader", { name: "操作" })` —— AntD 开启 `scroll.x` 后 rc-table 会渲染 `aria-hidden` 的 `.ant-table-measure-row`（复制列标题文本），原选择器会误匹配隐藏测量行；断言语义不变（列头走既有 key，不泄漏 `common.action`）。

### 4.2 改后五档宽度读数（`49e3c53f`，退出码 0）

原始读数：`docs/nav/evidence/NAV-F02/baseline_after_49e3c53f.json`；改后全屏 PNG：`docs/nav/evidence/NAV-F02/after/`；日志：`logs/after_baseline.log`。

| 视口 | 根 `doc.client/scroll` | 工作区 `client/scroll` | 页面根 `client/scroll` | ChaseDraft content `client/scroll`，overflow-x | ChaseDraft 内部横滚 max / 末列可达 | 断言 |
|---|---|---|---|---|---|---|
| 1440×900 | 1440 / 1440 | 1116 / 1116 | 1068 / 1068 | 1068 / 1220，auto | 152px；表头「操作」+ 末列单元格可达 | PASS |
| 1920×1080 | 1920 / 1920 | 1596 / 1596 | 1548 / 1548 | 1548 / 1548，auto | 0（铺满容器，无需滚） | PASS |
| 1280×800 | 1280 / 1280 | 956 / 956 | 908 / 908 | 908 / 1220，auto | 312px；末列可达 | PASS |
| 1024×768 | 1024 / 1024 | 936 / 936 | 888 / 888 | 888 / 1220，auto | 332px；末列可达 | PASS |
| **390×844** | **390 / 390** | **390 / 390** | 342 / 342 | **342 / 1220，auto** | **878px；表头「操作」+ 末列单元格可达** | **PASS** |

改后 390 详情弹层（ChaseLine / ChaseDecision）：

| 元素 | clientWidth | scrollWidth | overflow-x | 末列可达 | 说明 |
|---|---:|---:|---|---|---|
| `.ant-modal` | rect `x=8 width=374 right=382` | — | — | — | 视口宽 390 内（弹层高度 818 > 844 时由弹层 wrap 纵向滚动；无横向溢出） |
| `.ant-modal-content` | 374 | 374 | — | — | 无横向溢出（改前 588） |
| `.ant-modal-body` | 326 | 326 | — | — | 无横向溢出（改前 564） |
| Descriptions | 326 | 326 | — | — | 390 下 `xs:1` 单列自适应 |
| ChaseLine（1 行明细） | 326 | 890 | auto | 是（max 564，末列「核对」可达） | 表格内局部横滚 |
| ChaseDecision（空态 / 2 决策） | 326 | 600 | auto | 是（max 274，末列「时间」可达） | 表格内局部横滚，空态 likewise |

- 390 菜单打开/关闭：打开后 `center-mobile-nav` 可见、关闭后不可见；打开/关闭两态根与工作区均 `390 / 390`；断言 PASS。
- 验收对照：**五档根 `scrollWidth ≤ innerWidth` 全部满足**；**工作区无额外横滚（五档 `390/1116/1596/956/936` 全部 client=scroll）**；**仅表内可横移至末列（列表表 + 弹层两表均 overflow-x:auto 且滚到最右末列表头/末格可见）**。

### 4.3 场景与交互断言（真实浏览器，390×844，退出码 0）

原始读数：`docs/nav/evidence/NAV-F02/scenarios_after_49e3c53f.json`、`empty_after_49e3c53f.json`；日志：`logs/after_scenarios.log`、`logs/after_empty.log`；截图：`after/s01…s11*.png`。

| 场景 | 预期 | 实际 | 证据 |
|---|---|---|---|
| 有明细 + 决策时间线（合成 202701020003，2 行 + 2 决策） | 弹层两表有行、无横溢出、局部滚至末列 | ChaseLine 2 行 / ChaseDecision 2 行；body 326/326；两表 overflow-x auto，末列可达 | `after/s05_detail_lines_decisions_390x844_after_49e3c53f.png`、`s05b_detail_tables_right_...png` |
| 无明细（合成 202701020001，0 行 0 决策） | 两表空态、无横溢出 | ChaseLine/ChaseDecision `empty=true`、0 行；body 326/326 | `after/s06_detail_no_lines_390x844_after_49e3c53f.png` |
| 长供应商（合成 202701020002，MDM 合成长名） | 列表列可见、详情显示全名、不撑开 | 列表行可见（横滚 400px 后可见供应商列）；详情文本含「浙江台州超长名称…」；body 326/326 | `after/s07_long_supplier_list_...png`、`s07b_long_supplier_detail_...png` |
| 决策弹层（READY_TO_SEND → 点「取 消」打开意见弹层，不提交） | 意见弹层在视口内、有「意见」输入；不发送催货 | 弹层标题「取消」、rect `x=8 width=374 right=382`、body 326/326、含「意见」；「发送催货」按钮存在但**未点击**；关闭未提交 | `after/s08_ready_detail_...png`、`s09_note_modal_...png` |
| 空态（专用库 TRUNCATE 后列表 0 行） | 显示空态、无横溢出 | 0 行；空态「暂无数据」；根/工作区均 390/390 | `after/s11_empty_list_390x844_after_49e3c53f.png` |
| 菜单打开 / 关闭 | 打开可见、关闭消失；两态无溢出 | `mobileNavOpen` 开=true 关=false；两态 ws 390/390 | `after/s10_menu_open_...png`、`s10b_menu_closed_...png` |
| 分页（合成 29 行 > 20/页） | 出现 2 页、可翻页且不溢出 | 分页 2 项；点第 2 页 active=true；截图无溢出 | `after/s02_pagination_page2_...png` |
| 按钮触达（列表横滚至 max=878） | Excel/Word/详情命中自身且在容器内 | 3 个控件 `hitSelf=true`、`visibleInContent=true` | `after/s03_list_table_right_buttons_...png` |
| 导出（点 202701020003 的 Excel） | 触发下载、不写催货 | 下载成功 `催货单_f0200003.xlsx`；全程无 `/procurement/chase` POST | `after/s04_export_...png`、JSON `mutations` 仅 `POST /auth/login` |
| 筛选 | 该页无筛选栏 | `filterBar.present=false`（无 toolbar 插槽、无输入/下拉筛选控件） | `baseline_*.json` 的 `filterBar` |
| 不实际发送催货 | 全程无催货写接口 | `mutations` 仅登录 POST；无 `/procurement/chase/*` 写请求 | `scenarios_after_49e3c53f.json` |
| 页面错误 | 无未捕获错误 | `pageErrors: []`；`consoleErrors` 仅 1 条既有 antd message 静态上下文告警（非本页新增） | 同上 |

### 4.4 改前/改后同账号同视口全屏 PNG

同账号 `navf02_admin`、同隔离库 `qa_metadata_test_navf02`（10 行）、同视口同参数（浅色/中文/100%缩放/DPR1）：

| 视口 | 改前 PNG（`96dbb8e6`） | 改后 PNG（`49e3c53f`） |
|---|---|---|
| 1440×900 | `docs/nav/evidence/NAV-F02/before/V07_procurement_chase_1440x900_before_96dbb8e6.png` | `docs/nav/evidence/NAV-F02/after/V07_procurement_chase_1440x900_after_49e3c53f.png` |
| 1920×1080 | `docs/nav/evidence/NAV-F02/before/V07_procurement_chase_1920x1080_before_96dbb8e6.png` | `docs/nav/evidence/NAV-F02/after/V07_procurement_chase_1920x1080_after_49e3c53f.png` |
| 1280×800 | `docs/nav/evidence/NAV-F02/before/V07_procurement_chase_1280x800_before_96dbb8e6.png` | `docs/nav/evidence/NAV-F02/after/V07_procurement_chase_1280x800_after_49e3c53f.png` |
| 1024×768 | `docs/nav/evidence/NAV-F02/before/V07_procurement_chase_1024x768_before_96dbb8e6.png` | `docs/nav/evidence/NAV-F02/after/V07_procurement_chase_1024x768_after_49e3c53f.png` |
| 390×844 | `docs/nav/evidence/NAV-F02/before/V07_procurement_chase_390x844_before_96dbb8e6.png`（历史失败图引用：`docs/nav/ui/shots/q4-d04/V07_procurement_chase_390x844.png`，未覆盖） | `docs/nav/evidence/NAV-F02/after/V07_procurement_chase_390x844_after_49e3c53f.png` |

另：五档详情弹层改前/改后 `V07_detail_<vp>_<phase>_<sha>.png`；390 菜单开/关 `..._390x844_menu_open/closed_...png`（before/after 均有）；390 表右滚 `..._390x844_table_right_...png`。

### 4.5 验证命令与退出码

日志：`docs/nav/evidence/NAV-F02/logs/verification_commands.log`（均在 worktree 内执行；HEAD=`49e3c53f` + 测试适配/证据未提交状态下运行，订单提交后同代码）：

| # | 命令 | 退出码 | 结果 |
|---|---|---:|---|
| 1 | `git grep -nE 'ChaseDraft\|ChaseLine\|ChaseDecision' -- frontend/src/pages/ProcurementChasePage.tsx` | 0 | 命中 20 行（类型/列定义/三表所在；见日志） |
| 2 | `cd frontend && npx vitest run ProcurementChase chasePageDirtyMarker applicationDirectoryChase` | **0** | **5 files / 30 tests passed** |
| 3 | `cd frontend && npx vitest run procurementChaseMobileLayout`（新增 TDD 守卫） | **0** | **1 file / 3 tests passed**（改前为 3 failed，见 `logs/vitest_red_new_test.log`） |
| 4 | `cd frontend && npx vitest run deliveryTrackingChaseSelection procurementChaseApi` | 0 | 2 files / 7 tests passed |
| 5 | `cd frontend && npx tsc -b` | **0** | 通过 |
| 6 | `cd frontend && npm run build` | **0** | built in 6.18s（仅既有 chunk 提示） |
| 7 | `git diff --check` | **0** | 无空白错误 |
| 8 | `measure_navf02.mjs baseline`（before，`96dbb8e6`） | **1（预期红）** | 390 复现 823>390 等 11 项失败 |
| 9 | `measure_navf02.mjs baseline`（after，`49e3c53f`） | **0** | 五档+弹层+菜单全通过 |
| 10 | `measure_navf02.mjs scenarios`（after） | **0** | 12 类交互断言全通过 |
| 11 | `measure_navf02.mjs empty`（after） | **0** | 空态通过 |

---

## 5. 复测、回退与剩余风险

- **复测口径**：本包已在隔离栈 `96dbb8e6`（改前）与 `49e3c53f`（改后）同库同账号完成五档 + 交互断言；正式候选冻结后由 **D 线（F07）** 在候选 SHA 上按同一脚本复跑并更新 D04 原 V07 390 失败行（改后读数见 §4.2，可直接替换原 `823/390` 行为 `390/390` + 列表表内横滚至末列）。
- **回退（失败只撤销本页差异）**：仅回退 `frontend/src/pages/ProcurementChasePage.tsx`（`git revert 49e3c53f` 或恢复该单文件）及本页测试/证据更新；不改七中心外壳、共享组件、其他页面；V07 页面由 F02 独占，无跨线代码依赖。
- **剩余风险 / 说明**：
  1. 采用显式列宽合计 `scroll.x=1220`，1440/1280/1024 下表格出现**表内**横向滚动（152/312/332px，符合验收「仅表内可横移至末列」，根/工作区无横滚）；1920 无表内横滚（铺满 1548）。如后续希望 1440 也零表内横滚，可另行评审压缩列宽（本包未改，保留桌面列宽可读性）。
  2. 390 详情弹层高度可能超过视口（如 818/906px），由弹层容器**纵向**滚动承载；横向已无溢出。属既有弹层纵向行为，不在本包横向验收范围。
  3. 该页无筛选栏（`filterBar.present=false`），「筛选」项按实际记为无该控件；分页/导出/按钮触达已实测。
  4. 合成场景数据（`seed_scenarios.py`）仅写入专用测试库 `qa_metadata_test_navf02_scn`，不进主仓库数据、不写 5433；用毕已停前后端进程并清理临时口令/测试库（见 §6）。
- **给 D 线 / F05 的交接**：
  - D 线（F03/F07）：V07 390 原失败行可更新为通过，改后读数见 §4.2 与 `baseline_after_49e3c53f.json`；改前失败断言/读数见 §3 与 `baseline_before_96dbb8e6.json`；脚本 `measure_navf02.mjs` 可直接对候选 SHA 复跑（需按 §2 起同构隔离栈与合成 admin，口令只经环境变量）。
  - F05：催货页（含 `ProcurementChasePage.tsx` 与相关测试）由 F02 独占，本包已收口；C 线可转入 F05 已确认的页面清单，不在 F05 内重复改 V07。改动文件：`frontend/src/pages/ProcurementChasePage.tsx`、`frontend/src/tests/procurementChaseMobileLayout.test.tsx`、`frontend/src/tests/chasePageDirtyMarker.test.tsx`（仅列头选择器适配）；其余 `docs/nav/evidence/NAV-F02*` 为证据。

---

## 6. 证据文件清单与清理

| 路径 | 说明 |
|---|---|
| `docs/nav/evidence/NAV-F02.md` | 本报告 |
| `docs/nav/evidence/NAV-F02/measure_navf02.mjs` | 真实浏览器测量/断言脚本（baseline / scenarios / empty；禁 mock） |
| `docs/nav/evidence/NAV-F02/seed_scenarios.py` | 场景合成数据脚本（仅写 `qa_metadata_test_navf02_scn`；口令从环境变量读） |
| `docs/nav/evidence/NAV-F02/baseline_before_96dbb8e6.json` | 改前五档 + 弹层宽度/最宽子元素/断言（退出 1） |
| `docs/nav/evidence/NAV-F02/baseline_after_49e3c53f.json` | 改后五档 + 弹层宽度/断言（退出 0） |
| `docs/nav/evidence/NAV-F02/scenarios_after_49e3c53f.json` | 390 交互/场景断言与读数（退出 0） |
| `docs/nav/evidence/NAV-F02/empty_after_49e3c53f.json` | 空态读数与断言（退出 0） |
| `docs/nav/evidence/NAV-F02/before/*.png` | 改前全屏 PNG（五档 + 弹层 + 表格右滚 + 菜单开/关） |
| `docs/nav/evidence/NAV-F02/after/*.png` | 改后全屏 PNG（五档 + 详情 + 场景 s01–s11） |
| `docs/nav/evidence/NAV-F02/logs/*.log` | 原始命令日志（before/after baseline、scenarios、empty、vitest 红、验证命令与退出码） |

**清理记录**：用毕停止本包启动的后端 8073（`/tmp/navf02_backend.pid`）与前端 5223（`/tmp/navf02_frontend.pid`）；删除 `/tmp/navf02_pw` 与临时日志；DROP 专用库 `qa_metadata_test_navf02` / `qa_metadata_test_navf02_scn`；未触碰 5433 与共享栈。证据内无口令/凭据/客户数据（合成 admin 与合成场景数据）。
