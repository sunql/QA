# Q4-C04 · tasks

> 任务书 §2 三步 ⇒ 本轮任务与完成状态。

## 1　已完成

- [x] **T1** 基线与环境：`git status/rev-parse/log` 核对（基点 `b8305d86` = origin/main）；专用库 `5434/qa_metadata_test_q4c04` 由 5433 存量 0235 只读克隆（125 菜单行 / 22 hidden / 193 表 / 7 roles / 23 存量用户）；合成身份 `q4c04_*` 与对象 `Q4C04LONG`/`Q4C04MULTI`；隔离栈 8061/5211
- [x] **T2** 差异登记（C04-D-01…D-12，见 `baseline.md` §3）
- [x] **T3** 样式批次 `v34-data-center-app-center` 登记并启用（数据中心 13 前缀 + 应用中心 6 前缀）；前批 v31/v32/v33 仍命中；未纳入路由零影响（`05-scope-isolation.json`）
- [x] **T4** 局部导航不重复：二级侧栏不再渲染 workspace 叶/占位；删除 `ApplicationWorkspaceSlot`；工作区页面内局部导航唯一；V03–V06 `wsSlot=0`
- [x] **T5** V03：`PageHeader` + 403 设计面收口（`authDenied`；无新建/设计器/弹窗）
- [x] **T6** V04：`PageHeader`（场景返回入 actions）
- [x] **T7** V05：去双留白 + `PageHeader` + `CardSurface`
- [x] **T8** V06：去双留白 + `PageHeader`
- [x] **T9** V07：补 `PageHeader` + raw key `common.action → common.actions`
- [x] **T10** 测试更新/新增：`navSampleScope.test`、`navigationWorkspaceSlot.test`（重写）、`AppLayoutCenters.test`、`p1_08.test`、`ProcurementCopilotPage.test`、`ProcurementPendingDeliveryPage.test`、`procurementAgentCatalogPage.test`（新）、`chasePageDirtyMarker.test`
- [x] **T11** 静态与回归：`npx tsc -b` 0；定向 20 文件 **244 passed**；导航族 14 文件 **230 passed**；`git diff --check` 0
- [x] **T12** 真实页面取证（隔离栈 8061/5211 → q4c04；Playwright Chromium，禁 mock）：**52 张**截图落 `docs/nav/ui/shots/q4-c04/`；50 组 measurements + flows + console 归因 ⇒ `evidence/03-capture.json`
- [x] **T13** API 探针：8 身份导航快照（`01-nav-snapshot.json`）+ 目标 API 200/403/422 矩阵与隐藏叶口径（`02-probes.json`）
- [x] **T14** 8 项 C01 待复拍补齐（1280×800、1024×768+full、883×912+full、长名、多域、空态、暗色、390 默认态）；390 首次自动采集卡片未就绪 ⇒ 等卡片出现后复拍（`06-recapture-v31-390.json`）
- [x] **T15** 回归：本体画布（技术视角「画布」子视图）、草稿管理 Tab、指标 12 行、血缘 109 边、对象工作台 10 对象、V73 详情返回保留 `q=`、V76 设计器无裁切、运行者设计面拒绝
- [x] **T16** 交付 D04：`docs/nav/evidence/UI-V14.md`（分表 / 路由变更 / 截图索引 / 冒烟结论 / 回退点）+ `docs/nav/ui/run-q4-c04.json`
- [x] **T17** 六件套归档（`baseline/design/tasks/verification/rollback/summary`）+ `tools/` + `evidence/` + `logs/`

## 2　未完成 / 待验（本包不代签）

- [ ] **T18** 跨路由返回时组件本地筛选状态持久化（V06 等）——既有行为，未改；登记 D09 裁定（`UI-V14.md` §7 C4）
- [ ] **T19** 草稿页开发模式 StrictMode 中止首轮请求的假错误 toast（既有 `DraftManagementTab`）——登记观察（§7 C3），未改
- [ ] **T20** V32/`/features`/`/data-quality` 既有横向溢出与数据页双留白/无 PageHeader 的批量清理——既有遗留，不在本轮核心范围（§7 C1/C2）
- [ ] **T21** 仅设计身份 `po_design` 仍被服务端 403 / `po_chase` 列表 403——C07 既有缺口，未改（§7 C5）
- [ ] **T22** 英文态 i18n 残留中文（DEV-17 用户决定保留）——不修（G1 决策）

## 3　明确不做

- ❌ 不改 `frontend/src/i18n/*.ts`
- ❌ 不改共用 SSOT：`docs/nav/evidence/UI-V15.md`、`UI-V15-G1-签认单.md`、`NAV-R07.md`、`02_四线派单与交付台账.csv`、`docs/nav/tools/verify_nav_baseline.py`
- ❌ 不改 `.github/workflows/`、CI 基线文件、`.github/ci-core-test-set.json`
- ❌ 不写 5433（只读 SELECT）；不重建共享栈镜像/容器
- ❌ 不新增路由、不改 `App.tsx`、不改菜单种子/菜单持久化数据、不改迁移
- ❌ 不改权限语义/不放宽/不收紧；不把 fail-closed 记成缺陷
- ❌ 不代签、不发布、不合并不推 main、不开 PR；不改写旧截图
