# Q4-C04 · summary ｜ 第一轮：数据中心与应用中心（UI-V14 U1）

**状态：DONE_WITH_CONCERNS**
**候选**：基点 `b8305d86`（= main）+ **`2193b1f5`** + **`4374ff62`** ｜ 分支 `feat/q4-c04-data-center-apps` ｜ worktree `.worktrees/q4-c04`
**日期**：2027-01-01 ｜ **性质**：按差异开发（UI-V14 第一轮）｜ 不代签、不发布、不合并、不推 main、不开 PR

---

## 1　一句话

在**专用库 5434/qa_metadata_test_q4c04（0235 / 193 表 / 存量口径 125 菜单行、可见叶 51 / 隐藏叶 20、`item.procurementBindings` 反向可见）**上完成 UI-V14 第一轮：
- 新增并启用样式批次 **`v34-data-center-app-center`**（数据中心 13 + 应用中心 6 前缀，回退=移除 id）；
- 修复 **局部导航重复**（二级侧栏不再渲染 workspace 叶；局部导航唯一 = `ProcurementWorkspace`）；
- V03–V06 模板对齐（`PageHeader` 20px/600/#161B22、去双留白、`CardSurface`）+ V03 **403 设计面收口**（运行者不可进入设计面）+ V07 补页头 / 修 raw key；
- 真实页面取证 **52 张**（新目录 `docs/nav/ui/shots/q4-c04/`）+ **50 组读数** + API 探针；
- **8 项 C01 待复拍 8/8 补齐**；V31/工作台/本体画布/规则草稿/指标/血缘/V73/V76 回归通过；
- 交付 D04：`docs/nav/evidence/UI-V14.md` 分表、路由变更、截图索引、冒烟结论、回退点。

## 2　逐项验收登记（按 05 模板）

| 项 | 期望 | 实际 | 状态 | 证据 |
|---|---|---|---|---|
| 样式批次 | 可分批启用，未迁零影响，前批可用 | `v34-data-center-app-center` 命中 19 前缀；命中路由 64/20/transparent；未纳入仍 72/22 | PASS | `05-scope-isolation.json`、`navSampleScope.test` |
| 局部导航不重复（V03–V06） | 工作区局部导航只渲染一次；V03 侧栏无采购叶 | `wsSlot=0`（V03–V06）；`wsNav=1`（V04–V06）；V03 侧栏仅 `item.aiApplications` | PASS | `03-capture.json`、`UI-V14.md` §3.1 |
| 应用入口唯一 | 目录单采购卡、设计/运行互不推导、导航叶唯一 | `procurementCards=1`（admin）/`0`（po_design）；`item.aiApplications` ×1；V70 重定向唯一 | PASS | `V69_applications_*` |
| 返回保留状态 | 设计器关闭保留详情/选中；详情返回保留筛选 | V03 `detailOpen=true/selectedTags=1`；V73 返回 `?q=Q4C04LONG` 保留 1 卡；V04 场景返回 | PASS（跨路由筛选=既有 C4） | `03-capture.json` → flows |
| V03/V04/V05/V06 模板 | 唯一 h1 20px/600 `rgb(22,27,34)`；无技术字段 | 实测全部满足；无横滚；V05 CardSurface 7 张 | PASS | 截图 1440/1920/dark/en |
| 运行者不可进入设计面 | 导航无叶；直达不渲染设计面 | po_run 直达 V03：`authDenied=true`、无按钮/弹窗；API 403 ×3 | PASS | `V03_run_designer_denied_1440x900.png` |
| V76 设计器 | 画布无裁切 | Steps 1042/1042（1440）、1522/1522（1920） | PASS | `V76_designer_open_*` |
| V31 8 项复拍 | 8/8 | 8/8 完成（1280/1024+full/883+full/长名/多域/空态/暗色/390 默认） | PASS | `06-recapture-v31-390.json` + 截图 |
| 回归：画布/草稿/指标/血缘/工作台 | 可操作、无回归 | 画布子视图、草稿管理 Tab（GET 200）、指标 12 行、血缘 109 边、工作台 10 对象 | PASS（C1/C3 既有登记） | `03-capture.json`、`07-ontology-canvas.json` |
| 隐藏项 | 不可见 + 直达拒绝 | V08/V10 不在导航；直达 out-of-scope 提示；V09 按存量可见 | PASS（存量口径） | `02-probes.json`、`V08/V10_*` |
| 窄屏 / 英文 / 暗色 | 无回退 | 390 菜单展开、英文标题/操作正常、暗色正常且作用域不生效 | PASS | 截图 + `03-capture.json` |
| 类型 / 定向回归 | 0 错 | `tsc -b` 0；定向 20 文件 244 过；导航族 14 文件 230 过 | PASS | `verification.md` §1 |
| 缺证/待验 | 如实 | concerns C1–C7（既有问题/既有缺口/跨路由持久化） | 登记不阻断 | `verification.md` §7 |

## 3　六件套与提交

| 文件 | 内容 |
|---|---|
| `baseline.md` | 上游输入、改前基线、差异清单 C04-D-01…D-12、环境纪律 |
| `design.md` | 批次方案、局部导航去重、V03–V07 模板/收口设计、不做边界 |
| `tasks.md` | 已完成 T1–T17 / 待验 T18–T22 / 明确不做 |
| `verification.md` | 命令/退出码、真实取证、判据实测、8 项复拍映射、05 提交记录表、console 归因、concerns |
| `rollback.md` | 最小回退（移除 v34 批次 id）+ 代码 revert（两提交独立）+ 复核 |
| `summary.md` | 本文件 |
| `tools/` | `q4c04_setup.py` / `q4c04_run_stack.sh` / `q4c04_snapshot.py` / `q4c04_probe.py` / `q4c04_capture.mjs` |
| `evidence/` | `00-env-snapshot.json`、`01-nav-snapshot.json`、`02-probes.json`、`03-capture.json`、`04-shot-manifest.csv`、`05-scope-isolation.json`、`06-recapture-v31-390.json`、`07-ontology-canvas.json`、`08-v07-chase-recheck.json` |
| `logs/` | `backend-8061-excerpt.log`（脱敏 200 行）、`frontend-5211.log`、`capture.log` |
| D04 交付 | `docs/nav/evidence/UI-V14.md`；`docs/nav/ui/run-q4-c04.json`；`docs/nav/ui/shots/q4-c04/`（52 张） |

| 提交 | 内容 |
|---|---|
| **`2193b1f5`** | `feat(q4-c04): 第一轮 数据中心与应用中心` —— v34 批次 + 侧栏局部导航去重 + V03–V06 模板/收口 + 测试（15 文件） |
| **`4374ff62`** | `fix(q4-c04): 催货页补 PageHeader 并修正列表操作列 raw i18n key`（V07 补齐 + 测试） |
| 本目录提交 | 六件套 + tools + evidence + logs + UI-V14.md + 52 张截图 + run manifest |

## 4　需下游知道的事

1. **批次与回退**：`v34-data-center-app-center` 已启用；回退 = 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除该 id（前批 v31/v32/v33 不受影响）。未纳入路由（`/chat`、`/documents`、`/datasource`、`/admin/*` 等）留待 C05/C06。
2. **共享组件改动**：`CenterSecondaryNav` 不再渲染 workspace 叶/占位；`navigationSlots.tsx` 不再有 `applicationWorkspace` 默认槽（`ApplicationWorkspaceSlot.tsx` 已删除）；后续若需在侧栏展示 workspace 叶，按契约需另议（当前契约禁止）。
3. **口径**：按存量口径核验（可见叶 51 / 隐藏 20 / `item.procurementBindings` 可见）；V06 422 `BINDING_MISSING_STATUS` 与 V03 非 admin 403 为 fail-closed 正确拒绝，**不是缺陷**。
4. **C05 建议关注**：草稿页（`/ontology?tab=drafts`）在开发模式 StrictMode 下出现「网络异常」假提示（接口 200，`DraftManagementTab` 中止首轮请求）；V32 指标页等既有横向溢出（`UI-V14.md` §7 C1/C3）。
5. **证据**：52 张新图落新目录 `docs/nav/ui/shots/q4-c04/`；旧图/旧 SSOT 零改写；共享 5433 零写入；产物无凭据。

## 5　concerns（不阻断放行，如实登记）

| # | concern | 性质 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | V32 `/kpi-catalog` 等页面既有横向溢出（1564/1116） | 既有布局 | D04/后续 UI 包 |
| C2 | 数据中心多页既有双留白 / 无 PageHeader（48 页遗留） | 既有遗留 | D04/D09 |
| C3 | 草稿页 dev StrictMode 中止首轮请求的假错误 toast（接口 200） | 既有行为 | C05/U2 或控制器 |
| C4 | 跨路由返回不保留组件本地筛选（页内返回/URL 返回已保留） | 既有行为 | D09 裁定 |
| C5 | `po_design` 仅设计叶仍 403；`po_chase` 列表 403 | C07 既有缺口 | B 线/D09 |
| C6 | V03/V06 部分卡片仍 antd Card（V05 已 CardSurface） | 最小修改留档 | D04/用户裁定 |
| C7 | 存量为 `item.aiApplications` 标签「应用设计器」 vs 页标题「AI 应用管理」 | 存量数据/未改 i18n | 菜单数据流程（D 线） |
