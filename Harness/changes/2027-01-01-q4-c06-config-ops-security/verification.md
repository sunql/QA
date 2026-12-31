# Q4-C06 · verification（验证与证据）

> 候选：基点 `ca2fcfe2` + 本包提交（`feat/q4-c06-config-ops-security`）
> 环境：隔离栈 前端 `127.0.0.1:5213` / 后端 `127.0.0.1:8063` → 专用库 `5434/qa_metadata_test_q4c06`（alembic **0235** / **187 表**）
> 共享栈 `5433 / 8000 / 5173`：只读 SELECT、**零写入**、未重启/重建
> 证据：`evidence/`（00/01/02/03/03-before/04/06/07）、截图 `docs/nav/ui/shots/q4-c06/`（改后 **90** 张 + 改前 **82** 张）、`docs/nav/ui/run-q4-c06.json`、`docs/nav/evidence/UI-V14.md` §11
> 口令只经环境变量 / 本机临时文件（`/tmp/q4c06_pw`，用完已删除，不入库、不进产物）；证据全量扫描无凭据

---

## 1　静态检查与定向回归

| 检查 | 命令（cwd = `frontend`） | 退出码 | 结果 |
|---|---|---:|---|
| 类型检查 | `npx tsc -b` | 0 | 零错误 |
| 定向单测（32 文件） | `npx vitest run src/tests/navSampleScope.test.tsx src/tests/navSampleScopeApply.test.tsx src/tests/WorkflowDefinitionsPage.test.tsx src/tests/WorkflowInstancesPage.test.tsx src/tests/WorkflowApprovalsPage.test.tsx src/tests/DictionaryConfigPage.test.tsx src/tests/AdminSystemConfigPage.test.tsx src/tests/AdminToolsPage.test.tsx src/tests/ModelConfigPage.test.tsx src/tests/EmbeddingProvidersPage.test.tsx src/tests/Neo4jGraphPage.test.tsx src/tests/MilvusVectorsPage.test.tsx src/tests/ServiceStatusPage.test.tsx src/tests/UsagePage.test.tsx src/tests/OpsDashboard.test.tsx src/tests/ProfilePage.test.tsx src/tests/ChangePasswordPage.test.tsx src/tests/AdminAuditPage.test.tsx src/tests/auditApi.test.ts src/tests/AdminMenusPage.test.tsx src/tests/menuTree.test.ts src/tests/AdminRolesPage.test.tsx src/tests/AdminUsersPage.password.test.tsx src/tests/MenuGrantModal.component.test.tsx src/tests/menuGrantModal.test.ts src/tests/organizationsApi.test.ts src/tests/organizationTree.test.ts src/tests/listPaginationTemplate.test.ts src/tests/rbac.password.test.ts src/tests/AppLayout.test.tsx src/tests/AppLayoutCenters.test.tsx src/tests/AppLayoutCentersExtra.test.tsx` | 0 | **32 files / 289 tests passed** |
| 空白检查 | `git diff --check` | 0 | 干净 |
| 凭据扫描 | 证据目录 + 截图 + `run-q4-c06.json` + logs 共 **197 文件**（扫 `backend/.env` 的密钥值、合成口令、`$2b$…` bcrypt、JWT 形态） | — | **0 命中**（详见 §5） |

> 变更的既有测试（`navSampleScope.test.tsx`）：4 处旧断言（`isNavSamplePath("/datasource")===false` 及 `/datasource`、`/admin/audit`、`/admin/menus` 的 `resolveNavSampleScopeBatch===null`）
> 按本轮启用 `v36-config-ops-security` 更新为新口径（改以 `/login` 与 `*-other` 相似前缀断言「不误命中」），**未删弱任何既有断言**；另新增 v36 段 3 组用例。

## 2　真实页面取证（非 mock；命令与退出码）

| 步骤 | 命令 / 输入 | 退出码 / 结果 |
|---|---|---|
| 专用库数据准备（克隆） | 由 5433 存量 0235 **只读** `pg_dump --data-only`（排除 6 张 `*_20260930` 备份表与 `alembic_version`）→ 5434 `qa_metadata_test_q4c06`（`session_replication_role=replica` 恢复；**只读 5433，零写入**） | 0：菜单 125 / hidden 22 / users 23 / roles 7 / data_source 8 / llm_config 7 / embedding_provider 3 / system_config 40 |
| 合成身份/角色 | `Q4C06_PASSWORD=*** Q4C06_PG_PASSWORD=*** backend/.venv/bin/python tools/q4c06_setup.py` | 0：`q4c06_admin`(admin) / `q4c06_ops`(user, 21 码) / `q4c06_noauth`(user, 0 码) / `q4c06_grantdemo`(合成角色, 2 部分授权) |
| 环境快照 | `backend/.venv/bin/python tools/q4c06_snapshot.py` | 0：专用库 0235/187 表/menu 125/hidden 22/users 26/roles 8；5433 只读 0235/193/125/22/23/7 |
| API 探针 | `backend/.venv/bin/python tools/q4c06_probe.py` | 0：3 身份导航（admin 50 / ops 19 / noauth 0）+ 33 API 状态矩阵 + 脱敏/越权负面用例（`02-probes.json`） |
| 改前采集 | `Q4C06_MODE=before node tools/q4c06_capture.mjs`（cwd=`frontend`，Chromium headless，真实 5213→8063） | 0：`captured shots=83 measurements=83 consoleErrors=168`（manifest 83 行 / 82 唯一文件：V60 usage 重名 1） |
| 改后采集 | `Q4C06_MODE=after node tools/q4c06_capture.mjs` | 0：`captured shots=90 measurements=87 consoleErrors=70`（manifest 90 行 + 补 1 行审计详情 = 91 行 / 90 唯一文件） |
| 图表缩放 | `node tools/q4c06_resize_check.mjs` | 0：`06-chart-resize.json`（V60 canvas 随视口缩放；V61 无 canvas） |
| 审计详情/旧收藏/重定向 | `node tools/q4c06_extra_checks.mjs` | 0：`07-audit-favorites-redirect.json`（展开行 pre=1；favorites 200；未知路由→`/home`） |
| 截图总数 | `docs/nav/ui/shots/q4-c06/` | **172 张**（改后 90 + 改前 `before_*` 82；与 `04-shot-manifest*.csv`/`run-q4-c06.json` 对账） |

**进程**：后端 `tools/q4c06_run_stack.sh backend`（8063）与前端 `... frontend`（5213）后台运行，取证后已停止（见 `rollback.md`）；日志裁剪为 `logs/backend-8063-excerpt.log`（脱敏 600 行）、`logs/frontend-5213.log`、`logs/capture.log`。

## 3　核心判据实测

### 3.1 改前缺陷复现（基线）

| 缺陷 | 改前实测 / 复现 | 改后 |
|---|---|---|
| 17 页缺 PageHeader | `03-capture-before.json`：V48/V49/V50/V52/V53/V54/V55/V56/V57/V58/V59/V60/V61/V63/V64/V67/V68 `pageHeaderCount=0`、`h1Count=0`（V48/V49/V50 为 `<h2>`） | 全部 `pageHeaderCount=1`、`h1Count=1`、`h2=[]`、h1 `20px/600 rgb(22,27,34)` |
| V64 1440 溢出 | `V64_admin_users_1440x900` `scrollWidth=1129 > clientWidth=1116` | `1116/1116`（`scroll.x=1210` 局部滚动） |
| V66 390 溢出 | `V66_admin_menus_390x844` `452 > 390`（+62px，中心预览 Radio 不换行） | `390/390`（`flex-wrap: wrap`） |
| V62 审计 500 | 复现：`GET /api/v1/audit?limit=20&offset=0` → 500；日志：`ValidationError: 1 validation error for AuditLogRead / entity_id / Input should be a valid integer [type=int_type, input_value=None, input_type=NoneType]`；`audit_log` 27138 行中 `entity_id IS NULL` **219** 行（如 `research_checkpoint`）；页面显示「加载失败 网络异常」 | `GET /audit?limit=5&offset=0` → **200**（`rows`/`total`）；页面 20 行；展开详情 `preCount=1` |
| V72 未取证 | 改前 `flows.V72_grant_modal_1440={error:"未找到授权按钮"}`（antd 中文两字按钮渲染为「授 权」；且存量 `permission_grant` 无 ROLE 行） | 半选/滚动/无真实账号/保存反馈均实测（见 §3.2） |
| 隐藏项 | `hidden_nav`: `changePasswordInNav=false`、`opsDashboardInNav=false` | 仍不可见；直达页均渲染 |

### 3.2 改后核心判据

| 判据 | 实测 | 结论 |
|---|---|---|
| 样式批次 v36 | 命中 `v36-config-ops-security` 的 19 前缀（21 路由）；作用域内 topbar 64、h1 20px/600 `rgb(22,27,34)`；暗色仍 22px `rgb(241,245,249)`；前批 v31–v35 仍命中 | **PASS** |
| PageHeader（模板） | 21 路由页 × 1440/1920：`h1Count=1`、`pageHeaderCount=1`、`h2=[]`、h1 `20px/600 rgb(22,27,34)` | **PASS** |
| 去双留白 | V48/V49/V50/V52/V53/V56/V63/V64 去 `padding:24`；`scrollWidth==clientWidth` | **PASS** |
| 连接信息脱敏 | ① `secretHits=[]`；② `sensitiveFieldScan` 全空（datasources/models/embedding-providers/system/status/system-config 无 `password`/`api_key`/`secret` 字段）；③ `/system/status` 端点：`postgresql+asyncpg://qa_user:***@localhost:5434/…`、`bolt://localhost:7688`、`http://localhost:19530`、`http://127.0.0.1:8888/v1`（无凭据）；④ 数据源测试连接失败（真实 `localhost:1`，200 返回 `success=false`）：`message="连接失败: [Errno 61] Connection refused"`、`passwordInResponse=false` | **PASS** |
| 长参数 / 图表不撑破布局 | 全部视口 `horizontalOverflow=false`；表格 `scroll.x` 显式；`06-chart-resize.json`：V60 同实例 resize `592→499→487→169` / `412→345→337→110`，无横滚 | **PASS** |
| 权限半选（V72） | `flows.V72_grant_modal_1440`：`checkboxCount=103`、`indeterminate=3`、`checked=2`；`treeScrollable{overflowY:"auto",maxHeight:"450px",scrollHeight:2884,clientHeight:450,canScroll:true}`；`containsRealAccount=false`；`bodyOverflow=false` | **PASS** |
| 保存反馈（V72） | `flows.V72_save_feedback`：toast `["授权已保存"]`、`modalStillOpen=false`（真实写入隔离库合成角色） | **PASS** |
| 审计过滤 / 详情 / 越权 | V62 筛选 8 输入（含 RangePicker）；1440/1280/1024/390 无横滚；`GET /audit` admin 200 / ops 403 / noauth 403；`GET /audit/1` admin 200；展开行 `preCount=1`（`变更后: { "jti": ... }`） | **PASS** |
| 个人资料 / 密码表单不溢出 | V67/V68 在 1440/1920/1024/390 `overflow=false`；V68 `passwordInputs=3`（`input[type=password]`） | **PASS** |
| 普通用户不可访问管理入口 | `q4c06_noauth` 导航 0 叶（「暂无授权菜单」）；直达 `/admin/users|audit|menus` 无行/无 PageHeader（空壳 + 403）；`q4c06_ops` 非 admin：`/audit`、`/users`、`/roles`、`/organizations`、`/organizations/tree`、`/menu-config/admin`、`/menu-config/tree`、`/ops-dashboard/summary` 均 **403**（页面显示「加载失败 无权限查看」/「需要管理员权限」） | **PASS** |
| 日志和错误不显示秘密 | 后端日志（232225 行）扫合成口令 **0**、`NEO4J_PASSWORD` **0**、`SECRET_KEY` **0**；前端日志 0；87 组页面 `bodyContainsSecret=false`；证据+截图全量扫描 197 文件 0 命中 | **PASS** |
| 隐藏 / 下线项不可见 | `changePasswordInNav=false`、`opsDashboardInNav=false`；直达页 `hidden_V68_change_password_direct`（h1 修改密码、3 密码框）、`hidden_V61_ops_dashboard_direct`（h1 运行看板、30 行） | **PASS** |
| 窄屏菜单 / 英文 / 暗色 | 390 菜单展开：V51/V62/V66 `mobileNav=true`、`390/390` 无横滚；英文：h1 `Data Source Management` / `Workflow Definitions` / `Audit Logs` / `Users` / `Roles` / `Profile` / `Change Password`；暗色：h1 22px `rgb(241,245,249)`（作用域不生效）、无横滚 | **PASS** |
| 旧收藏 / 重定向 | `GET /home/favorites` → 200 `["item.home","item.chat","item.documents"]`；未知路由 `/no-such-q4c06-route` → `/home` | **PASS** |

**关键实测数字（`03-capture.json`）**：87 组 measurements；`consoleErrors=70` 全为 `q4c06_ops`/`q4c06_noauth` 负面用例的 403（30 resource 403 + 各 API 403 日志 + 6 pageerror 403）与 4 条既有 antd 静态 `message` 警告；**admin 正常页 0 错误**。改前 `consoleErrors=168`（含 V62 审计 500 的网络异常/ERR_FAILED）。

## 4　按 05「每包提交记录」表

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| Q4-C06 代码（UI-V14 第三轮 / V48–V68、V72） | 分支 `feat/q4-c06-config-ops-security`（基点 `ca2fcfe2`，**提交 SHA 见 summary.md §3**；无镜像重建） | 3 合成身份 + 1 合成角色 + 专用库 `qa_metadata_test_q4c06`（0235 / 187 表 / 125 菜单行 / hidden 22 / 存量口径：admin 50 + home、ops 19、noauth 0）/ 无规则版本变更 | `tsc -b` 0；定向 vitest 32 文件 289 过；真实栈改前 83 张 + 改后 90 张 + 87 组读数 + API 探针 + 图表缩放 + 审计详情 + 旧收藏/重定向 | 全部 exit 0；admin 0 console error；证据扫描 0 命中 | `verification.md` §1–§3；`evidence/`；`docs/nav/ui/shots/q4-c06/`；`docs/nav/evidence/UI-V14.md` §11 | **PASS（DONE_WITH_CONCERNS）**；复验条件：同 `qa_metadata_test*` 副本重跑 `tools/q4c06_*`；concerns 见 summary §5 |
| 检查点：图表缩放 / 表头分页 / 权限半选 / 审计过滤 / 个人资料及密码表单不溢出 | 同上 | admin / ops / noauth / 合成角色 | 见 §3.2 | PASS | `06-chart-resize.json`、`03-capture.json`、`07-audit-favorites-redirect.json`、`V72_grant_modal_*` | **PASS**；D 线复拍签收（D04） |
| 检查点：连接信息脱敏；普通用户不可访问管理入口；日志和错误不显示秘密（负面用例） | 同上 | 3 身份 | 见 §3.2 | PASS | `02-probes.json`、`role_*`、`03-capture.json` bodyContainsSecret | **PASS**；B 线复核签名另办 |
| 隐藏 / 下线项（V68 / V61） | 同上 | admin | 导航缺席 + 直达页 | PASS（存量隐藏口径） | `hidden_V61/V68_*.png`、`07-audit-favorites-redirect.json` | **PASS**；D04 裁定 |
| V62 审计 500 缺陷修复 | 同上 | admin / ops / noauth | `GET /audit?limit=20&offset=0` | 200（原 500）；ops/noauth 403 | `02-probes.json`、`V62_admin_audit_*`、`07-…json` | **PASS**；B 线复核后端 schema 放宽 |

## 5　凭据扫描与产物纪律

| 检查 | 命令 / 范围 | 结果 |
|---|---|---|
| 合成口令 | `/tmp/q4c06_pw` 值 → 证据目录/截图/`run-q4-c06.json`/logs/`03-capture*.json` | 0 命中；`/tmp/q4c06_pw` 已删除 |
| `backend/.env` 密钥值（*PASSWORD*/*SECRET*/*API_KEY*/*TOKEN*） | 同上 197 文件 | 0 命中 |
| bcrypt / JWT 形态 | 同上 | 0 命中（后端日志摘录对 seed 默认 `admin` 的 bcrypt 哈希做了 `<bcrypt-hash-redacted>` 脱敏；见 concerns C3） |
| 共享 5433 | 仅 `pg_dump --data-only` + SELECT；未执行任何写语句 | 零写入（`00-env-snapshot.json` 对照：menu 125 / hidden 22 / users 23 / roles 7 与基线一致） |

## 6　console error 归因（改后 70 条）

| 计数 | 来源 | 归因 |
|---:|---|---|
| 30 | `Failed to load resource: 403` | `q4c06_ops` / `q4c06_noauth` 负面用例调 admin-only API（预期拒绝） |
| 30 | `[api] 请求失败 GET /audit|/users|/roles|/organizations|/menu-config/*|… status=403` | 同上（各 6/6/6/6/2/2/2） |
| 6 | `pageerror: Request failed with status code 403` | 同上（未处理 Promise rejection 属既有拦截器 reject 行为） |
| 4 | `Warning: [antd: message] Static function can not consume context…` | 既有（AdminUsersPage/AdminOrganizationsPage/AdminRolesPage 用静态 `message`） |

`admin` 正常路径 0 console error / 0 pageerror。

## 7　concerns（不阻断放行，如实登记）

见 `summary.md` §5（C1–C8）；与本文件相关：C1 存量隐藏口径差（V61）、C2 审计 500 最小后端口径放宽、C3 开发模式 SQLAlchemy echo 日志（seed 默认 admin 的 bcrypt 哈希；生产 echo 关闭）、C4 ops 有叶但 admin-only、C5 既有硬编码分页欠账、C6 本地 .env 修复、C7 console 归因、C8 隔离库数据口径。
