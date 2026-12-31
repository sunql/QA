# Q4-C04 · 第一轮：数据中心与应用中心 · baseline

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C04_第一轮：数据中心与应用中心.md`
> 历史号：**UI-V14（第一轮 U1）** ｜ 来源：UI-V14 ｜ 类型：按差异开发
> 分支 `feat/q4-c04-data-center-apps` ｜ 基点 **`b8305d86`**（= main）｜ 代码提交 `2193b1f5` + `4374ff62`
> 日期 **2027-01-01** ｜ 本包不代签、不发布、不合并、不推 main、不开 PR

---

## 0. 一句话

UI-V14 第一轮（**数据中心 + 应用中心**）：按 V31 样板与 C02 批次机制推广共用模板，
并落实四项核心路由 **V03 / V04 / V05 / V06** 的检查点「**应用入口唯一 / 局部导航不重复 / 返回保留状态**」；
补齐 C01 遗留的 **8 项待复拍**；回归本体画布 / 规则草稿 / 指标 / 血缘 / 工作台 / 设计器 / 运行者拒绝。

## 1. 上游输入（直接引用，不重复核销）

| 来源 | 结论 | 本包处置 |
|---|---|---|
| Q4-C02（`Harness/changes/2026-12-31-q4-c02-style-form-workbench/`；`navSampleScope.ts`） | 样板作用域已批次化：`NAV_SAMPLE_SCOPE_BATCHES` + `NAV_SAMPLE_SCOPE_ENABLED_BATCHES`（v31/v32）；回退=移除批次 id | **复用**，登记并启用 `v34-data-center-app-center` |
| Q4-C03（`.../2026-12-31-q4-c03-app-catalog-home-help/`） | 启用 `v33-applications-home`（`/applications`、`/home`）；应用目录单采购卡、设计/运行互不推导；`/procurement` 与 `/admin/ai-applications` 留给 C04 | **复用**；本轮处理 `/procurement`、`/admin/ai-applications` |
| Q4-C01（`.../2026-12-31-q4-c01-sample-integration-0235/`） | 0235 实拍 32 张；旧 22 场景中 **8 项待 C04 复拍**（1280/1024/883/长名/多域/空态/暗色/390 默认态）；样板回归 67 PASS | **补拍 8/8**（`docs/nav/ui/shots/q4-c04/`） |
| Q4-C07（`.../2026-12-31-q4-c07-dual-view-po/`） | 双视角 8 身份 620 字段一致；采购五场景；存量口径 **可见叶 51 / 隐藏 17 叶（20 隐藏 item 码）/ `item.procurementBindings` 反向可见**；待到货 422 为 fail-closed；`chase/drafts` 非 admin 403；仅设计身份 `GET /ai-applications` 403 | 引用；本轮按存量口径实测；**fail-closed 不记缺陷** |
| G1 签认（`docs/nav/evidence/UI-V15-G1-签认单.md`） | 2026-12-30 签认 ⇒ 样板锁定；UI-V14 开启；C01-g 274px 暂时保持；DEV-17 用户决定保留中文 | 遵守；不重开 G1 |
| 5433 存量（K 镜像，只读） | alembic 0235 / 193 表 / menu 125（visible=false 22）/ bo 10 / sr 9 / 关系表 0 / 指针 0；roles 7 / users 23 / data_permission_grant 60；`l2_reader` restricted_access=true | 只读对照；**零写入** |

## 2. 基线事实（b8305d86，改前）

| 项 | 事实（实测/代码核对） | 影响 |
|---|---|---|
| 样式批次 | 已启用 v31（`/business-objects`）、v32（`/object-workbench`）、v33（`/applications`、`/home`）；**数据中心与其余应用中心路由未覆盖** | 本轮登记并启用 v34 |
| 本地导航重复 | `CenterSecondaryNav` 通过 `DEFAULT_NAVIGATION_SLOTS.applicationWorkspace`（NAV-09 注册的 `ApplicationWorkspaceSlot`）把 `placement=workspace` 采购叶渲染进**二级侧栏**；同时工作区页面 `ProcurementWorkspace` 渲染同一组 `procurement-workspace-nav` | **V03–V06 局部导航重复**（改前截图 `docs/nav/ui/shots/before/V03/V04/V05_before_f15ac59c.png` 可见侧栏底部「采购 Copilot/采购智能体目录/待到货跟踪/催货管理」）；违反契约 §4.2 步骤 6（NAV-03 §9：「workspace 叶永不进入全局二级侧栏」） |
| V03 页头 | `Typography.Title level=3`（h3 24px，颜色 `rgb(15,23,42)`）、无 `PageHeader`；403 时仍渲染「新建应用/刷新/使用帮助」与新建弹窗 | 模板不一致；运行者直达可见设计面弹窗（点击提交仍 403） |
| V04/V05/V06 标题/留白 | V04 h2 21px/700；V05 h2 21px/700 + 双留白（内容 x=372）；V06 18px `Text strong` + 双留白；无 h1 | 模板不一致（视觉标准：页标题 20px/600、#161B22；内容边距 24 由外壳独占） |
| V07 催货页 | 无页面标题；列头 `t("common.action")` 为不存在键 ⇒ 渲染 raw key `common.action` | 中文界面泄漏技术 key（视觉标准禁止） |
| 待复拍 | C01 列出 8 项未重拍 | 本轮补拍 |
| CI / 基线文件 | 不在本包写面（不改 `.github/`、CI 基线、`verify_nav_baseline.py`） | — |

## 3. 差异清单（改什么 / 判据 / 谁受益 / 风险）

> M = 本包最小修改；V = 仅核验不改产品；R = 登记不属本包。

| # | 差异 | 判据 | 受益 | 风险 |
|---|---|---|---|---|
| **C04-D-01** M | 样式批次：登记+启用 `v34-data-center-app-center`（数据中心 13 前缀 + 应用中心 6 前缀） | `navSampleScope.test`：命中/不误命中/前批仍命中；实测 `--header-height=64/--page-title-font-size=20/divider=transparent`，未纳入路由仍 72/22 | 中心数据/应用全部路由套用模板 | 低：可单点回退（移除批次 id） |
| **C04-D-02** M | 二级侧栏移除 workspace 局部导航重复渲染（删 `ApplicationWorkspaceSlot` 默认插槽与侧栏渲染块） | V03–V06 `wsSlot=0`、V04–V06 `wsNav=1`；侧栏仅 global 叶；`navigationWorkspaceSlot.test`/`AppLayoutCenters.test` 契约断言 | 消除重复导航（检查点 2） | 中低：共享导航组件；无路由/授权变更；po_run/po_chase 侧栏无叶（局部导航在页面内） |
| **C04-D-03** M | V03 `PageHeader` + 403 设计面收口（`authDenied`） | h1 20/600 `rgb(22,27,34)`；`pageHeader=1`；403 仅标题+拒绝 Alert、无新建/设计器/弹窗（`p1_08` 新用例 + 实拍） | 模板一致 + 运行者不可进入设计面 | 低：只影响 403 分支展示 |
| **C04-D-04** M | V04 `PageHeader`（场景返回按钮入 actions） | h1 唯一、20/600；场景视图 h1「采购 Copilot · 待到货 / 逾期未到」；返回「场景」复原 | 模板一致 | 低 |
| **C04-D-05** M | V05 去双留白 + `PageHeader` + `CardSurface` 卡片 | 内容 x=348（原 372）；h1 20/600；`data-card-surface` 7 张；空/失败提示保留 | 模板一致 | 低 |
| **C04-D-06** M | V06 去双留白 + `PageHeader`（副标题入 toolbar） | 内容 x=348；h1 20/600；筛选/表格逻辑不变；422 fail-closed 保留 | 模板一致 | 低 |
| **C04-D-07** M | V07 补 `PageHeader` + `common.action→common.actions`（复用既有 i18n 键，不改 i18n） | h1「催货管理」；`rawKeys=[]`；测试新增断言 | 模板一致 + 无 raw key | 低 |
| **C04-D-08** V | 应用入口唯一：/applications 采购卡 ×1；设计/运行互不推导；V03 导航叶 ×1 | 实测 `procurementCards=1`（admin）、`=0`（po_design）；`V69_applications_*` | 检查点 1 | — |
| **C04-D-09** V | 返回保留状态：V03 设计器关闭保留详情/选中；V73 返回保留 `q=`；V04 场景返回；V70 重定向 | `flows.v03_designer_close_state` / `V73_back` / `v04_enter_scenario` / `v04_back_to_scenarios` / V70 实测 | 检查点 3 | 跨路由本地筛选不持久 = 既有（C4） |
| **C04-D-10** V | 回归：V31 原样板 + 工作台 + 本体画布 + 规则草稿 + 指标 + 血缘 + 8 项复拍 | 实测表（`verification.md` §3/§4）+ 截图 40+ 张 | 不回归 | — |
| **C04-D-11** V | 角色/开关/隐藏项/旧收藏/重定向逐行核对（按存量口径） | `01-nav-snapshot.json`、`02-probes.json`、`03-capture.json` | 权限与口径不变 | — |
| **C04-D-12** R | V32/`/features`/`/data-quality` 既有横向溢出；数据中心多页双留白/无 PageHeader；草稿页 dev StrictMode 中止提示噪音；跨路由筛选不持久；po_design/po_chase 既有 403 | 只登记，不改（非本轮核心/既有） | 审计可追溯 | — |

## 4. 环境与纪律

- worktree `.worktrees/q4-c04`；分支 `feat/q4-c04-data-center-apps`。
- 专用库 `5434/qa_metadata_test_q4c04`（由 5433 存量 0235 只读克隆重建）；合成身份 `q4c04_*`（口令仅环境变量，不落盘/不进产物）；合成对象 `Q4C04LONG`/`Q4C04MULTI`。
- 隔离栈：后端 8061、前端 5211（独占端口）；共享栈 5433/8000/5173 只读、零写入。
- 硬规则：不改 `frontend/src/i18n/*.ts`；不改共用 SSOT（`UI-V15.md`、`UI-V15-G1-签认单.md`、`NAV-R07.md`、`02_四线派单与交付台账.csv`、`verify_nav_baseline.py`）；不改 CI 文件；真实浏览器/接口取证（禁 mock）；证据去敏；不代签/不发布/不合并/不推 main/不开 PR。
