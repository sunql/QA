# Q4-C04 · verification（验证与证据）

> 候选：基点 `b8305d86` + 代码提交 `2193b1f5` + `4374ff62`（`feat/q4-c04-data-center-apps`）
> 环境：隔离栈 前端 `127.0.0.1:5211` / 后端 `127.0.0.1:8061` → 专用库 `5434/qa_metadata_test_q4c04`（alembic **0235** / **193 表**）
> 共享栈 `5433 / 8000 / 5173`：只读 SELECT、**零写入**、未重启/重建
> 证据：`evidence/`（00–08）、截图 `docs/nav/ui/shots/q4-c04/`（52 张）、`docs/nav/ui/run-q4-c04.json`、`docs/nav/evidence/UI-V14.md`
> 口令只经环境变量 / 本机临时文件（`/tmp/q4c04_pw`，不入库、不进产物）；证据已扫描无凭据

---

## 1　静态检查与定向回归

| 检查 | 命令（cwd = `frontend`） | 退出码 | 结果 |
|---|---|---:|---|
| 类型检查 | `npx tsc -b` | 0 | 零错误 |
| 定向单测（20 文件） | `npx vitest run src/tests/navSampleScope.test.tsx src/tests/navSampleScopeApply.test.tsx src/tests/navigationWorkspaceSlot.test.tsx src/tests/AppLayoutCenters.test.tsx src/tests/AppLayoutCentersExtra.test.tsx src/tests/navigationRouteIntegration.test.tsx src/tests/applicationDirectory.test.tsx src/tests/applicationDirectoryNavigation.test.tsx src/tests/applicationDirectoryWorkspace.test.tsx src/tests/applicationDirectoryModel.test.tsx src/tests/applicationDirectoryChase.test.tsx src/pages/__tests__/p1_08.test.tsx src/pages/__tests__/ProcurementCopilotPage.test.tsx src/tests/ProcurementPendingDeliveryPage.test.tsx src/tests/procurementAgentCatalogPage.test.tsx src/tests/navigationAdapterCenters.test.ts src/tests/navigationLeaves.test.ts src/tests/chasePageDirtyMarker.test.tsx src/tests/ProcurementChaseExport.test.tsx src/tests/FeatureAccessGating.test.tsx` | 0 | **20 files / 244 tests passed** |
| 导航族回归（14 文件） | `npx vitest run src/tests/AppLayoutCenters.test.tsx src/tests/AppLayoutCentersExtra.test.tsx src/tests/navigationAdapterCenters.test.ts src/tests/navigationAdapterI18n.test.ts src/tests/navigationLeaves.test.ts src/tests/navigationRouteIntegration.test.tsx src/tests/navigationWorkspaceSlot.test.tsx src/tests/navSampleScope.test.tsx src/tests/navSampleScopeApply.test.tsx src/tests/routeMatcherCenters.test.ts src/tests/HomeDashboardPage.test.tsx src/tests/applicationDirectory.test.tsx src/tests/applicationDirectoryNavigation.test.tsx src/pages/__tests__/v152_app02_entry.test.tsx` | 0 | **14 files / 230 tests passed** |
| 空白检查 | `git diff --check` | 0 | 干净 |
| 凭据扫描 | `grep -rn "<本地PG口令>|<合成身份口令>" Harness/changes/2027-01-01-q4-c04-data-center-apps docs/nav/evidence/UI-V14.md docs/nav/ui/run-q4-c04.json` | — | 0 命中（合成身份口令只存本机 `/tmp`，不进产物） |

> 说明：`ProcurementPendingDeliveryPage.test.tsx` 新增用例后暴露出该文件 `beforeEach` 未清 mock 调用计数（用例间 `toHaveBeenCalled` 串扰）⇒ 已补 `vi.clearAllMocks()`（测试卫生修复，非产品行为）。

## 2　真实页面取证（非 mock；命令与退出码）

| 步骤 | 命令 / 输入 | 退出码 / 结果 |
|---|---|---|
| 专用库准备 | `backend/.venv/bin/python tools/q4c04_setup.py`（`Q4C04_PASSWORD` 环境变量） | 0：8 身份 + 8 行全数据源资产授权 + 2 合成对象 |
| 环境快照 | `backend/.venv/bin/python tools/q4c04_snapshot.py` | 0：专用库 0235/193 表/menu 125/users 31；5433 只读对照 0235/193/125/23 |
| API 探针 | `backend/.venv/bin/python tools/q4c04_probe.py` | 0：8 身份导航快照 + 14 API 状态矩阵；admin 唯一叶 50（+home=51），20 隐藏 item 码不出现 |
| 采集 | `node tools/q4c04_capture.mjs`（cwd=`frontend`，加载 playwright-core；Chromium headless；`Q4C04_PASSWORD_FILE=/tmp/q4c04_pw`） | 0：`captured shots=51 measurements=50 consoleErrors=43`（console 逐类归因见 §6；0 pageerror） |
| 补采 | 390 卡片就绪后复拍（`06-recapture-v31-390.json`：cards=10）；本体画布子视图（`07-ontology-canvas.json`）；V07 复拍（`08-v07-chase-recheck.json`：h1=催货管理、rawKeys=[]） | 0 |
| 截图总数 | `docs/nav/ui/shots/q4-c04/` | **52 张**（与 `evidence/04-shot-manifest.csv`、`docs/nav/ui/run-q4-c04.json` 逐文件对账） |

**进程**：后端 `tools/q4c04_run_stack.sh backend`（8061）与前端 `... frontend`（5211）后台运行，取证后停止（见 `rollback.md`）；日志裁剪为 `logs/backend-8061-excerpt.log`（脱敏 200 行）、`logs/frontend-5211.log`、`logs/capture.log`。

## 3　核心判据实测摘要

| 判据 | 实测 | 结论 |
|---|---|---|
| V03 标题/模板 | h1「AI 应用管理」20px/600 `rgb(22,27,34)`；`h1Count=1`、`pageHeader=1`；`wsSlot=0`；侧栏仅 `item.aiApplications`；无横滚 | PASS |
| V04 标题/模板 | h1「采购 Copilot」20px/600；`pageHeader=1`；`wsSlot=0`、`wsNav=1`（admin 5 叶 / po_run 3 叶）；无横滚 | PASS |
| V05 标题/模板 | h1「采购 Agent 场景目录」20px/600；内容 x=348（原 372）；`CardSurface` 7 张；`wsSlot=0`、`wsNav=1`；无横滚 | PASS |
| V06 标题/模板 | h1「待到货明细」20px/600；内容 x=348；`wsSlot=0`、`wsNav=1`；422 fail-closed 提示保留；无横滚 | PASS |
| 局部导航不重复 | V03–V06 `wsSlot=0`；V04–V06 `wsNav=1`（唯一来源 = 页面内工作区局部导航）；改前侧栏可见 4 个采购 workspace 叶（before 图） | PASS |
| 应用入口唯一 | `/applications` 采购卡 `1` 张（admin）/ `0` 张（po_design）；`item.aiApplications` 导航叶唯一；V70 重定向唯一 | PASS |
| 返回保留状态 | V03 设计器关闭：`detailOpen=true`、`selectedTags=1`、`designerOpen=false`；V73：`/business-objects?q=Q4C04LONG` 搜索值保留、1 卡；V04：进入场景 h1「采购 Copilot · 待到货 / 逾期未到」→ 返回「场景」→ h1「采购 Copilot」 | PASS |
| V76 设计器 | wizard 打开；Steps `1042/1042`（1440）、`1522/1522`（1920）；`scrollWidth==clientWidth` | PASS |
| 运行者不可进入设计面 | po_run 直达 V03：`authDenied=true`、无新建/设计器/弹窗；API 403 ×3（list/detail/designer catalog） | PASS |
| 隐藏项 | V08/V10 不在导航（visible=false）；直达 `outOfScope=true`（中文越范围提示、无高亮）；V09 按存量口径可见 | PASS（按存量口径） |
| 开关隔离 | 批次内路由顶栏 64/标题 var 20/分隔线 transparent；批次外（/chat、/documents、/datasource、/admin/audit、/admin/menus）仍 72/22/空 | PASS |
| 暗色 / 英文 / 390 | 暗色：作用域不生效（顶栏 72、标题 22px `rgb(241,245,249)`）且页面正常；英文：标题/操作英文、无溢出（DEV-17 叶标签中文）；390：V04 菜单可展开、无横滚 | PASS |
| 回归：本体画布 | 技术视角 → 多视图画布 → 画布子视图：控件「局部展开/重置布局」渲染、`scrollWidth=clientWidth` | PASS |
| 回归：规则草稿 | `/ontology?tab=drafts&perspective=technical`：活动 Tab「草稿管理」；`GET /knowledge-drafts` **200**（`[]`）；见 §7 C3 观察 | PASS（附观察） |
| 回归：指标 | `/kpi-catalog` 表格 12 行；既有横向溢出 1564/1116（登记 §7 C1） | PASS（功能） |
| 回归：血缘 | `/lineage` 109 边、SVG+canvas、7/7 层 | PASS |
| 回归：V31 8 项复拍 | 8/8（1280、1024+full、883+full、长名、多域、空态、暗色、390 默认） | PASS |
| 回归：V73 返回 | 见上 | PASS |

## 4　8 项 C01 待复拍映射（→ 新候选 `2193b1f5`）

| C01 待复拍项 | 新证据（`docs/nav/ui/shots/q4-c04/`） | 结论 |
|---|---|---|
| 1280×800 | `V31_business_1280x800.png` | PASS（3 卡/行，无横滚） |
| 1024×768 (+full) | `V31_business_1024x768[_full].png` | PASS（3 卡/行，内容宽 936） |
| 883×912 (+full) | `V31_business_883x912[_full].png` | PASS（2 卡/行，内容宽 795） |
| 长名 | `V31_business_longname_1440x900.png`（`Q4C04LONG`） | PASS（标题省略，无溢出） |
| 多域 | `V31_business_multidomain_1440x900.png`（`Q4C04MULTI`） | PASS（物流域/质量域标签） |
| 空态 | `V31_business_empty_1440x900.png`（无匹配查询） | PASS |
| 暗色 | `V31_business_dark_1440x900.png` | PASS（作用域关，顶栏 72/标题 22px） |
| 390 默认态 | `V31_business_390x844.png` | PASS（10 卡，无 rail/二级栏；`06-recapture-v31-390.json`） |

## 5　按 05「每包提交记录」表

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| Q4-C04 代码（UI-V14 第一轮 / V03–V06 检查点） | `2193b1f5`（无镜像重建）+ `4374ff62` | 8 合成身份（admin/user）+ 专用库 `q4c04`（0235 / 193 表 / 存量 125 菜单行 / 可见叶 51 / 隐藏 20）/ 无规则版本变更 | `tsc -b` 0；定向 vitest 20 文件 244 过；真实栈采集 52 张 + 50 组读数 + API 探针 | 全部 exit 0；1 次 390 复拍（卡片就绪）；0 pageerror | `verification.md` §1–§4；`evidence/`；`docs/nav/ui/shots/q4-c04/`；`docs/nav/evidence/UI-V14.md` | **PASS（DONE_WITH_CONCERNS）**；复验条件：同 `qa_metadata_test*` 副本重跑 `tools/q4c04_*`；concerns C1–C7 见 §7 |
| V03/V04/V05/V06 检查点：应用入口唯一 / 局部导航不重复 / 返回保留状态 | 同 `2193b1f5` | 同上（admin / `po_run`） | 逐项实测（§3） | PASS（入口唯一：procurementCards 1/0；wsSlot 0；wsNav 1；返回保留见 §3） | `03-capture.json` → measurements/flows；`UI-V14.md` §3.1 | **PASS**；D 线复拍签收（D04） |
| 回归：V31 + 8 项复拍 + 本体画布/草稿/指标/血缘/工作台/设计器/运行者拒绝 | 同 `2193b1f5`+`4374ff62` | `q4c04_data` / `q4c04_tech` / `q4c04_admin` | 逐项实测（§3/§4） | PASS（C1/C2/C3 既有问题登记） | `03-capture.json`、`05/06/07/08-*.json`、截图 | **PASS**；D 线复拍签收（D04） |
| 权限（B 线复核） | 同 `2193b1f5` | 8 身份 | 导航快照 + API 403/422 矩阵 | admin 51 可见叶；po_run 3；po_chase 1；po_design 1（AI 403）；noauth 0；pending 422 fail-closed | `01-nav-snapshot.json`、`02-probes.json` | **PASS（按存量口径）**；B 线复核签名另办 |

## 6　console error 归因（采集期 43 条，0 pageerror）

| 组 | 次数 | 归因 | 定性 |
|---|---:|---|---|
| `GET /procurement/pending-delivery/lines` 422 `BINDING_MISSING_STATUS`（admin/po_run） | 7 组（浏览器 + api 日志） | 源表无行状态 ⇒ fail-closed 正确拒绝（C07 G1；用户决定先不处理） | 非缺陷 |
| `GET /ai-applications` 403（po_run / po_design / noauth） | 10 组 | 设计面 admin-only；fail-closed | 非缺陷（设计面收口已按预期渲染拒绝） |
| `GET /procurement/chase/drafts` 403（po_chase） | 2 组 | 催货写面 `requireAdmin`（C07 既有身份闸门） | 既有缺口（登记） |
| `GET /ontology-actions/capabilities?objectCode=Q4C04LONG` 404 | 2 组 | `ENABLE_ONTOLOGY_ACTIONS=false`（与共享栈一致）；预期 404 静默 | 非缺陷 |
| `GET /knowledge-drafts` status=0 网络异常（tech 草稿页） | 2 组 | 开发模式 StrictMode 中止首轮请求（后端实测 200 `[]`） | 既有观察（§7 C3） |
| antd `destroyOnClose` deprecated 警告 | 1 组 | 库弃用提示 | 非缺陷 |

## 7　待验 / 观察 / concerns

| # | 事项 | 状态 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | V32 `/kpi-catalog`（1564/1116）、`/features`（1326）、`/data-quality`（1331）既有横向溢出 | 既有，未改 | D04/后续 UI 包；复验：1440 无横滚 |
| C2 | 数据中心多页双留白 / 无 PageHeader（`/object-workbench`、`/data-domains`、`/semantic-release`、`/ontology-properties`、`/discovery-review`、`/admin/feature-rules` 等 48 页既有遗留） | 既有，未改 | D04/D09 登记 |
| C3 | 草稿页开发模式 StrictMode 中止首轮请求 ⇒「网络异常，请稍后重试 ×2」提示噪音（接口 200） | 既有，未改 | 建议 C05/U2 或控制器评估 |
| C4 | 跨路由返回时组件本地筛选状态不持久（V06 等）；页内返回/URL 返回已保留 | 既有行为 | D09 裁定 |
| C5 | `po_design` 仅设计叶仍 403（服务端 `requireAdmin`）；`po_chase` 列表 403 | C07 既有缺口，未改 | B 线/D09 |
| C6 | V03/V06 部分卡片仍 antd Card（V05 已改 CardSurface） | 最小修改留档 | D04/用户裁定是否统一 |
| C7 | 存量菜单叶标签 `item.aiApplications`=「应用设计器」与页标题「AI 应用管理」不一致 | 存量数据/未改 | 菜单数据流程（D 线） |
| — | 首次自动采集 390 卡片未就绪 ⇒ 已等待复拍；8 项待复拍 8/8 补齐 | 已闭环 | `06-recapture-v31-390.json` |
