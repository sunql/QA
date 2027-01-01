# Q4-C01 · verification ｜ 样板集成补验与 0235 回归（实测）

> 全部证据来自**真实执行**：真实浏览器（Playwright，无 mock）+ 真实后端（uvicorn 8041）+ 真实 PostgreSQL（5434 `qa_metadata_test_q4c01`，alembic **0235**）。
> 共享库 5433 **仅 SELECT**（只读快照）。旧截图零改写。

## 0. 汇总（判据 → 结论）

| 判据 | 结论 | 证据 |
|---|---|---|
| C01 0235 实际版本 | **PASS**：`alembic_version=0235`、`alembic current` = `0235 (head)`、193 表 | `evidence/00-env-snapshot.json`、`logs/alembic-current.log` |
| C02 旧图核对 25 张 / 22 场景 + 候选差异 | **PASS**（14/22 已按新候选重拍；8 项需 C04 复拍） | `evidence/10-old-shots-mapping.csv`、`UI-V06.md` §4 |
| C03 0235 写路径真实触发（隔离库） | **PASS**（关系表 10 行、指针 2） | `05-publish-lifecycle.json`、`00-env-snapshot.json` |
| C04 三作用域交叠派生 | **PASS**（最后归档才 ARCHIVED） | `05-publish-lifecycle.json` → `archiveSteps` |
| C05 「未知」不回落 | **PASS**（B02OBJ03 = `null` / 待维护） | `02-admin-main.json` |
| C06 回滚（副本式） | **PASS**（副本 29 ACTIVE，global-v2 归档） | `05-publish-lifecycle.json` |
| C07 卡片/列表/详情一致 | **PASS** | `02-admin-main.json` → `b02Cards/b02List/detail01/detail03` |
| C08 刷新一致 | **PASS**（sameCards/sameStatus = true） | `02-admin-main.json` → `findings.refresh` |
| C09 普通用户 | **PASS**（只读、无写入口、详情可读） | `04-user-noauth-revoke.json` → `userList/userDetail/userWorkbench` |
| C10 真实登录 / 导航 | **PASS**（7/1/0 中心；当前叶唯一） | `09-http-trace.json`、`01-nav-snapshot.json` |
| C11 过滤 / 分页 / 返回 | **PASS**（QUALITY 2 行；10/页→2 页；后退保留 q=B02） | `02-admin-main.json` |
| C12 撤权 403 | **PASS**（详情 403 + 页面拒绝；菜单清空空树；可恢复） | `04-user-noauth-revoke.json` |
| C13 失败重试 | **PASS**（真实断开 → 错误态 → 重启 → 点击重试恢复） | `06-failure-retry.json` |
| C14–C18 UI-V00/02/03/04/06 | **PASS** | `docs/nav/evidence/UI-V0*.md` |
| C19 九嵌套翻译键中英文 | **PASS**（9/9） | `02-admin-main.json` → `findings.i18nZh/i18nEn` |
| C20 纪律/脱敏 | **PASS**（见 §7） | — |

## 1. 执行命令与退出码

| 命令 | 退出码 | 说明 |
|---|---:|---|
| `psql … DROP/CREATE DATABASE qa_metadata_test_q4c01; pg_dump qa_metadata_test_q4c07 \| psql …` | 0 | 专用库重建（0235 存量克隆；`bo=10 sr=9 mc=125 mcvis=22 pub=0`） |
| `Q4C01_PASSWORD=*** backend/.venv/bin/python tools/q4c01_setup.py` | 0 | 三身份 + 资产授权 + B02 对象种子（幂等） |
| `bash tools/q4c01_run_stack.sh backend`（8041） | — | `Application startup complete.`；warmup 13 codes；`/api/v1/health` 200 |
| `bash tools/q4c01_run_stack.sh frontend`（5191） | — | `VITE v5.4.21 ready`；HTTP 200 |
| `python tools/q4c01_publish.py setup-scopes` | 0 | global-v1(25) → proc-v1(26) → qual-v1(27) → global-v2(28) |
| `npx playwright test -c tools/playwright.q4c01.config.ts` | **0** | **4 passed**（T1 41.3s / T2 28.5s / T3 15.6s / T4 10.1s，1.6m） |
| `python tools/q4c01_snapshot.py` | 0 | 专用库 + 5433 只读快照 |
| `python tools/q4c01_http_trace.py` | 0 | 脱敏 HTTP 轨迹 |
| `cd backend && .venv/bin/python -m alembic current` | 0 | `0235 (head)` |
| `git diff --check` | 0 | 提交前检查（见 §6） |

> 说明：`backend/.venv` / `frontend/node_modules` 为软链 ⇒ 用 `backend/.venv/bin/python`，不用 `uv run`。
> 隔离栈端口独占 8041/5191；未触碰共享栈 8000/5173/5433。

## 2. UI-V00 快照（关键读数）

- 专用库 `qa_metadata_test_q4c01`：alembic **0235** / 193 表 / `menu_config` 125（visible=false 22） /
  `business_object` 13 / `semantic_release` 15 / 关系表 **10 行** / 指针非空 **2**。
- 5433 只读：alembic **0235** / 193 表 / `business_object` 10 / `semantic_release` 9 / 关系表 **0** / 指针非空 **0**（10 对象全「未知」）。
- 导航接口（`01-nav-snapshot.json`）：admin 7 中心 / 去重 50 叶 + `item.home`；user 1 中心 / 10 叶 + home；noauth 0 中心 0 叶；
  warnings 13。与 `menu-map.json` 68 码对照：admin 未出现 18 = 17 个存量隐藏叶 + `item.home`(utility)。

## 3. 0235 发布链（`evidence/05-publish-lifecycle.json`）

| 步骤 | B02OBJ01（status / id / version） | B02OBJ02 | B02OBJ03 | UI 卡片 |
|---|---|---|---|---|
| 初始（27+26+28 ACTIVE） | PUBLISHED / 27 / `q4c01-qual-v1` | PUBLISHED / 28 / `q4c01-global-v2` | None | 已发布 / 已发布 / 待维护 |
| 回滚 `{25}/rollback`（→副本 29） | PUBLISHED / 27 / `q4c01-qual-v1` | PUBLISHED / **29 / `q4c01-global-rollback`** | None | 已发布 / 已发布 / 待维护 |
| 归档 qual-v1（27） | PUBLISHED / **26 / `q4c01-proc-v1`** | PUBLISHED / 29 | None | 已发布 / 已发布 / 待维护 |
| 归档 proc-v1（26） | PUBLISHED / **29 / `q4c01-global-rollback`** | PUBLISHED / 29 | None | 已发布 / 已发布 / 待维护 |
| 归档 global-rollback（29） | **ARCHIVED** / 27 / `q4c01-qual-v1` | **ARCHIVED** / 29 | None | 已归档 / 已归档 / 待维护 |
| 恢复 global-restored（30） | PUBLISHED / 30 | PUBLISHED / 30 | None | 已发布 / 已发布 / 待维护 |

- 关系行（最终）：`B02OBJ01 → {25,26,27,28,29,30}`、`B02OBJ02 → {25,28,29,30}`、`B02OBJ03 → ∅`。
- 所有归档/校验/激活/回滚均为 **真实 HTTP 200**；草稿由 `semanticReleaseService.createDraftFromManifest` 落库（与 B02 补验脚本同路径，`tools/q4c01_publish.py`）。
- ⚠️ 归档后 `publishedReleaseId` 仍可指已归档发布（读侧域优先/大 id 口径，与 B02 一致）——如实记录，不作缺陷。

## 4. 样板集成实测（`evidence/02-admin-main.json`）

### 4.1 外壳（UI-V02）

| 项 | 1440×900 | 1920×1080 |
|---|---|---|
| topbar | 64px 高；`borderBottom: 1px solid rgba(0,0,0,0)`；padding 20px | 64px / 同 |
| rail | 88px 宽（y=64） | 88px |
| secondary | 236px 宽（x=88） | 236px |
| workspace | x=324，宽 1116 | x=324，宽 1596 |
| page-header | x=348（24px 边距），宽 1068，y=139，高 84 | x=348，宽 1548 |
| 标题 | 二级「数据中心」/ 页「业务对象管理」 | 同 |

- 390×844：收起态顶栏 64px（padding 12px）；无 rail；展开态 `center-mobile-nav` 七中心 chips + 二级抽屉 324px。
- 截图：`q4c01_admin_shell_1440x900.png`、`…_1920x1080.png`、`…_mobile_menu_390x844.png`（+full）。

### 4.2 七中心 / 授权 / 视角（UI-V03 / UI-V04）

- rail 次序 = `center.qa → app → knowledge → data → ops → security → system`（sortOrder 10…70）；active=`center.data`。
- 视角：壳内 `perspective-switch` **1**、页内 `nav05-perspective-switcher` **0**；恰 1 个 `data-active=true` & `aria-pressed=true`；
  业务视角 active leaf = `item.businessObjects`；切技术视角后 URL `/local-import?perspective=technical`、active leaf = `item.localImport`。
- 详情保留视角：`/business-objects/B02OBJ01?perspective=business`。

### 4.3 工具栏 / 列表 / 发布状态（UI-V06）

- 标题「业务对象管理」；帮助抽屉可见（四步工作流 + 副作用边界）；
- 工具栏：搜索/域/状态/分组/视图切换/总数「共 13 个」全部存在；
- 列表表头（业务视角）：名称 / 主数据域 / 附加数据域 / 状态 / **责任归属** / 图标签 / 描述 / 操作（无「代码」）；
- 责任归属两行独立：
  - 卡片：B02OBJ01「责任部门：采购部门」「责任人：采购CG004」；B02OBJ02 两行「待维护」；B02OBJ03「责任部门：采购部门」「责任人：待维护」；
  - 列表：同值一致；分组（department）三组：采购部门 / 技术部门 / 未维护。
- 过滤：`domain=QUALITY` → 2 行（B02OBJ01 已发布、B02OBJ03 待维护）；`q=B02` → 3 卡片。
- 分页：`view=list` 切 10 条/页 → 第 1 页 10 行、第 2 页 3 行（`QUOT/SUPPLIER/ZZ_DEMO_OBJ`），URL `?view=list&page=2`。
- 返回：卡片 B02OBJ01 → 详情 → `goBack` → `/business-objects?q=B02` 且 3 卡片保留。
- 刷新：reload 后卡片集合/状态不变（`sameCards=true, sameStatus=true`）。
- 详情：B02OBJ01 `workbench-publish-status`「状态：已发布」，责任部门/责任人正确；B02OBJ03「状态：待维护」。

### 4.4 九嵌套键运行回归

- zh：`责任归属`、`发布状态来自权威发布指针…`、`责任部门与责任人各自独立展示…`、`分组`、`不分组/按对象类型/按责任部门/按责任人`、`未维护` ⇒ 9/9。
- en：`Responsibility`、`Publish status comes from the authoritative release pointer…`、`Responsible department and owner are shown independently…`、`Group`、`No grouping/By object type/By department/By owner`、`Unassigned` ⇒ 9/9。
- 截图：`q4c01_admin_list_1440x900.png` / `…_group_department_1440x900.png`（zh）；`q4c01_admin_en_list_1440x900.png` / `…_en_group_1440x900.png`（en）。

## 5. 普通用户 / 无权 / 撤权 / 失败重试

### 5.1 普通用户与无权（`04-user-noauth-revoke.json`）

- `q4c01_user`：列表 11 对象（含 3 B02）；只读提示条 `nav05-business-object-readonly` 出现；
  写入口 `newMenu=false`、`modelingButton=false`、`editButtons=0`；`/object-workbench` 无「新建…建模」按钮；详情可读（已发布）。
- `q4c01_noauth`：`center-empty=true`（「暂无授权菜单」），列表 0，导航 0 中心；`GET /business-objects/B02OBJ01` 403。

### 5.2 撤权 403

| 步骤 | 结果 |
|---|---|
| 撤资产授权（`q4c01_asset_grant.py revoke q4c01_user`） | 删除 8 行；`GET /business-objects` 200 但 0 行；`GET /business-objects/SUPPLIER` **403** `{"error":"无权访问该业务对象"}`；`/B02OBJ01` 403；页面显示「无法访问该业务对象」拒绝页（`q4c01_user_revoked_403_1440x900.png`） |
| 清空菜单直授（`PUT /users/{id}/permissions {menuCodes:[]}`） | 204；`GET /menu-config/navigation` centers=[]；页面空壳「暂无授权菜单」（`q4c01_user_revoked_menu_1440x900.png`） |
| 恢复（重跑 setup） | 列表 11 / 详情 200 / 导航恢复 |

### 5.3 失败重试（`06-failure-retry.json`）

- T4：`SIGTERM` 8041 → health 不可达 → `reload()` → `.ant-alert-error` 出现
  「**菜单加载失败 网络异常，请稍后重试 + 重试按钮**」→ 重启后端（health 200）→ 真实点击「重 试」→ 页面恢复 13 个对象（B02OBJ01/02 已发布）。
- 截图：`q4c01_retry_failure_1440x900.png`、`q4c01_retry_recovered_1440x900.png`。

### 5.4 网络 / 请求 trace

| 文件 | 内容 |
|---|---|
| `evidence/09-http-trace.json` | 脱敏 HTTP 轨迹：三身份 `/auth/login` 200（token=`<redacted:JWT>`）、`/menu-config/navigation` 200、`/business-objects` 200、`/business-objects/B02OBJ01` 200/403（noauth） |
| `evidence/03-network-log-admin.json` | 浏览器真实网络日志（method/path/status，无 token/body），362 条；`/business-objects` 200 ×65 等 |
| `evidence/07-network-log.json` | T2–T4 网络日志，728 条；含 `GET /business-objects/SUPPLIER` **403 ×5** |

## 6. 采集器缺陷与修正（如实记录）

| # | 现象 | 根因 | 处置 |
|---|---|---|---|
| N1 | 首轮 T1「壳」截图工作区为空（卡片未渲染） | 采集器 `waitShell` 只等 loading 消失，未等业务数据到达 | 增 `waitBusinessData()`（等 total/cards/rows/groups/empty 之一）⇒ 重跑 T1，`businessObjects1440` 现为「共 13 个」+ 13 卡片 |
| N2 | 首轮 T3 三个归档截图全显示「已归档」 | `archive-probe` 一次性归档三个作用域后才逐张 reload | 改为**逐个** HTTP 归档并在每步 reload 取证 ⇒ tier1/tier2 仍「已发布」、tier3「已归档」 |
| N3 | 英文分组页显示中文 | 整页 `goto` 重置内存 i18n | 分组页 goto 后重新点 EN 切换 ⇒ `Unassigned` 实测通过 |
| N4 | T2 单跑时报 `measurements.shots` undefined | `shots` 只在 T1 初始化 | 模块级初始化为 `{ shots: {} }` |

以上均为**采集脚本问题**，非产品缺陷；修正后全量 4 passed。旧截图未受影响（写新目录）。

## 7. 纪律自查

| 项 | 核对 |
|---|---|
| 产品代码零改动 | `git status` 仅本包交付目录 + `docs/nav/evidence/UI-V0*.md` + `docs/nav/ui/shots/q4-c01-0235/` + `docs/nav/ui/run-q4-c01-0235.json`（新增） |
| 未改 `frontend/src/i18n/*.ts` / `.github/workflows/` / CI 基线 / `ci-core-test-set.json` | ✅ |
| 未改 `UI-V15.md` / `UI-V15-G1-签认单.md` / `NAV-R07.md` / `02_四线派单与交付台账.csv` / `docs/nav/tools/verify_nav_baseline.py` | ✅ |
| 未写 5433（仅 SELECT） | ✅ `00-env-snapshot.json` 前后一致（bo10/sr9/pub0/指针0） |
| 旧截图零改写 | ✅ 新目录 `docs/nav/ui/shots/q4-c01-0235/`（32 张） |
| 无 mock | ✅ Playwright 无 `page.route` / 无 mockApi；网络日志均为真实 200/403 |
| 脱敏 | ✅ 无口令/token/bcrypt hash 入库；原始 17MB 后端 SQL 日志已删，仅留脱敏摘录 `logs/backend-8041-excerpt.log` |
| 不代签 / 不合并 / 不推 main / 不开 PR | ✅ |

## 8. 待验（U 列表）

| # | 待验项 | 原因 | 补验条件 / 责任 |
|---|---|---|---|
| U1 | 1280×800 / 1024×768(+full) / 883×912(+full) / 长名 / 多域 / 空态 / 暗色 / 390 默认态 | 旧 22 场景中 8 项未在本包重拍（长名/多域种子不在本库） | C04/U1 现场按新候选复拍；本包映射表已列 |
| U2 | 单视角用户的视角切换器隐藏 | 本包仅造双视角 `q4c01_user` | C04/C07 补单视角身份后实测 |
| U3 | 表单弹窗（C02 双列/取消保护）实拍 | 不在旧 22 场景；本包只做列表/工作台 | C04 现场复拍 |
| U4 | `/object-workbench` 列表新样式（v32 批次）前后对照 | C02 summary T13 已记待补 | C04/D04 |
| U5 | 5433 生产态 0235 写路径 | 5433 指针全空且本包无写授权 | 数据治理/发布负责人授权后（B03-6） |
