# Q4-C06 · summary ｜ 第三轮：配置运维、安全与系统管理（UI-V14 U3）

**状态：DONE_WITH_CONCERNS**
**候选**：基点 `ca2fcfe2`（= main）+ **`ac20e838`**（feat）+ **`54cb7511`**（fix）｜ 分支 `feat/q4-c06-config-ops-security` ｜ worktree `.worktrees/q4-c06`
**日期**：2027-01-01 ｜ **性质**：按差异开发（UI-V14 第三轮）｜ 不代签、不发布、不合并、不推 main、不开 PR

---

## 1　一句话

在**专用库 5434/qa_metadata_test_q4c06（0235 / 187 表 / 存量口径 125 菜单行、admin 可见叶 50 + home、hidden 22 = 20 item + 2 section）**上完成 UI-V14 第三轮：
- 新增并启用样式批次 **`v36-config-ops-security`**（19 前缀覆盖 21 路由；回退=移除该 id；前批 v31–v35 不受影响）；
- 模板对齐 **17 页**（V48/V49/V50/V52/V53/V54/V55/V56/V57/V58/V59/V60/V61/V63/V64/V67/V68）到共享 `PageHeader`（唯一 h1 20px/600 `#161B22`）+ 去双留白；复用既有 i18n 键（**不改 i18n**）；
- 修复 **V64 1440 横向溢出**（1129/1116 → 1116/1116）、**V66 390 溢出**（452/390 → 390/390）、**V62 审计接口 500**（`audit_log.entity_id` 可空 219 行 vs `AuditLogRead.entity_id` 必填 ⇒ `int | None = None`）；
- 补 **组织树/菜单树滚动容器**（`maxHeight:60vh; overflow:auto`；授权弹窗树原已可滚动）；
- 实测核心检查点：**图表缩放**（同实例 resize canvas 592→169）、**权限半选**（`indeterminate=3`）、**审计过滤/详情**（20 行 + 展开行）、**个人资料/密码表单不溢出**（390/1024）、**普通用户不可访问管理入口**（noauth 0 叶 + admin API 403）、**日志/错误/页面无秘密**（0 命中）；
- 真实页面取证 **改后 90 张**（新目录 `docs/nav/ui/shots/q4-c06/`）+ 改前 82 张 + **87 组读数** + API 探针 + 图表缩放 + 审计详情/旧收藏/重定向；
- 交付 D04：`docs/nav/evidence/UI-V14.md` **§11 第三轮分表**、路由变更、截图索引、冒烟结论、回退点。

## 2　逐项验收登记（按 05 模板）

| 项 | 期望 | 实际 | 状态 | 证据 |
|---|---|---|---|---|
| 样式批次 v36 | 分批启用，未迁零影响，前批可用 | `v36-config-ops-security` 登记 19 前缀 + 启用；命中 21 路由 h1 20px/600 `rgb(22,27,34)`；暗色 22px；前批仍命中 | PASS | `navSampleScope.test.tsx`、`03-capture.json`、`UI-V14.md` §11.4/§11.5 |
| PageHeader 模板对齐 | 唯一 h1 20px/600 #161B22、无 h2、无横滚 | 17 页对齐；21 路由页 1440/1920 全 `h1Count=1`、`pageHeaderCount=1`、`h2=[]` | PASS | 87 组 measurements、截图 90 张 |
| 去双留白 | 不再叠加 24px | V48/V49/V50/V52/V53/V56/V63/V64 去页面 padding | PASS | `03-capture.json` |
| V64 / V66 溢出修复 | 无横滚 | V64 1440 `1129/1116→1116/1116`；V66 390 `452/390→390/390` | PASS | 改前/改后 measurements + 截图 |
| 连接信息脱敏 | 不显示口令/密钥；端点脱敏 | 响应无 `password`/`api_key`/`secret`；`/system/status` `qa_user:***@`；测试连接失败无口令回显；密码框 `type=password` | PASS | `02-probes.json`、`03-capture.json` bodyContainsSecret |
| 长参数和图表不撑破布局 | 无整页横滚；图表缩放 | 全视口 `horizontalOverflow=false`；V60 canvas 随视口缩放（592→499→487→169） | PASS | `06-chart-resize.json`、measurements |
| V62 审计安全 | 筛选/时间清楚、详情完整且无越权 | 修复 500（200，20 行）；筛选+分页+展开详情（pre=1）；非 admin 403 | PASS | `02-probes.json`、`07-audit-favorites-redirect.json`、`V62_admin_audit_detail_1440x900.png` |
| V63–V68 授权半选/禁用/保存反馈/树可滚动 | 半选、禁用、保存反馈、树滚动 | `indeterminate=3/checked=2`；内置删除 disabled；保存 toast「授权已保存」；授权树 `canScroll=true` + 组织树/菜单树滚动容器 | PASS | `flows.V72_*`、截图、代码 |
| 普通用户不可访问管理入口 | 不可访问 | `q4c06_noauth` 0 叶「暂无授权菜单」；直达管理页无数据/被拒；ops/noauth 管理 API 全 403 | PASS | `01-nav-snapshot.json`、`02-probes.json`、`role_*` 截图 |
| 日志和错误不显示秘密 | 无秘密 | 后端/前端日志 0 命中口令/密钥；页面 `bodyContainsSecret=false`；证据 197 文件扫描 0 命中 | PASS | `logs/`、`03-capture.json`、§5 扫描 |
| 隐藏/下线项 | 不可见 + 直达证据 | `changePasswordInNav=false`、`opsDashboardInNav=false`；直达页渲染 | PASS（存量口径） | `07-…json`、`hidden_*` 截图 |
| 窄屏 / 英文 / 暗色 | 无回退 | 390 菜单可展开（V51/V62/V66）；英文标题本地化；暗色作用域不生效（22px `rgb(241,245,249)`） | PASS | 截图 + measurements |
| 类型 / 定向回归 | 0 错 | `tsc -b` 0；定向 32 文件 289 用例过；`git diff --check` 0 | PASS | `verification.md` §1 |
| 旧收藏 / 重定向 | 保留 | `/home/favorites` 200；未知路由 → `/home` | PASS | `07-audit-favorites-redirect.json` |
| 缺证/待验 | 如实 | concerns C1–C8（不阻断） | 登记不阻断 | `verification.md` §7 / `summary` §5 |

## 3　六件套与提交

| 文件 | 内容 |
|---|---|
| `baseline.md` | 上游输入、隔离环境、改前基线、差异清单 C06-D-01…D-08、环境纪律 |
| `design.md` | 批次方案、模板对齐 17 页、核心检查点、V62 后端最小修复、不做边界 |
| `tasks.md` | 已完成 T1–T24 / 待验 T25–T27 / 明确不做 T28–T30 |
| `verification.md` | 命令/退出码、真实取证、判据实测、改前缺陷复现、05 提交记录表、凭据扫描、console 归因 |
| `rollback.md` | 最小回退（移除 v36 id）+ 代码 revert（feat/fix 独立）+ 复核 |
| `summary.md` | 本文件 |
| `tools/` | `q4c06_setup.py` / `q4c06_run_stack.sh` / `q4c06_snapshot.py` / `q4c06_probe.py` / `q4c06_capture.mjs` / `q4c06_resize_check.mjs` / `q4c06_extra_checks.mjs` / `q4c06_manifest.py` |
| `evidence/` | `00-env-snapshot.json`、`01-nav-snapshot.json`、`02-probes.json`、`03-capture.json`、`03-capture-before.json`、`04-shot-manifest.csv`、`04-shot-manifest-before.csv`、`06-chart-resize.json`、`07-audit-favorites-redirect.json` |
| `logs/` | `backend-8063-excerpt.log`（脱敏 600 行）、`frontend-5213.log`、`capture.log` |
| D04 交付 | `docs/nav/evidence/UI-V14.md` **§11 第三轮分表**；`docs/nav/ui/run-q4-c06.json`；`docs/nav/ui/shots/q4-c06/`（改后 90 张 + 改前 82 张） |

| 提交 | 内容 |
|---|---|
| **`54cb7511`** | `fix(q4-c06): 审计日志接口允许空 entity_id（修 V62 500）` —— `backend/app/domain/schemas.py`、`frontend/src/types/audit.ts`、`frontend/src/pages/AdminAuditPage.tsx` |
| **`ac20e838`** | `feat(q4-c06): 第三轮 配置运维、安全与系统管理（v36 批次 + PageHeader 模板对齐 + 溢出/滚动修复）` —— 22 文件（navSampleScope + 17 页 + 2 树组件 + AdminMenusPage + 测试） |
| 本目录提交 | 六件套 + tools + evidence + logs + UI-V14.md §11 + run-q4-c06.json + 截图（172 张） |

## 4　需下游知道的事

1. **批次与回退**：`v36-config-ops-security` 已启用（19 前缀 / 21 路由）；回退 = 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除该 id（前批 v31–v35 不受影响）。至此 `App.tsx` 全部业务路由均已纳入某批次。
2. **后端契约小改**：`AuditLogRead.entity_id` 改为可空（`int | None`），前端 `AuditLog.entityId: number | null` 且空值显示 `—`。若有其它消费者依赖必填 int，需同步（B 线复核 C2）。
3. **本地 `.env` 修复（gitignore，不入库）**：`NEO4J_URI` 去内嵌凭据（`bolt://localhost:7688`，凭据走 `NEO4J_USER/NEO4J_PASSWORD`）；`ORACLE_ZJTH_PASSWORD` 与 `TEST_DATABASE_URL` 粘连行已拆分（同 C05 C7 先例）。
4. **共享组件/树**：`OrganizationTree`/`MenuTree` 外包滚动容器（`maxHeight:60vh`）；`AdminMenusPage` 中心预览 Radio 换行；`AdminUsersPage` 列宽显式化。授权弹窗 `MenuGrantModal` 未改语义。
5. **证据**：新图落新目录 `docs/nav/ui/shots/q4-c06/`（`before_*` 82 张为改前基线）；旧图/旧 SSOT 零改写；共享 5433 零写入；产物无凭据。

## 5　concerns（不阻断放行，如实登记）

| # | concern | 性质 | 责任 / 复验条件 |
|---|---|---|---|
| C1 | **存量隐藏与矩阵口径差**：`item.opsDashboard`(V61) 在 5433 存量 `visible=false`（03 矩阵标「授权测试角色」）；V68 `changePassword` 矩阵明确隐藏、存量一致 | 存量数据口径（非本轮引入） | D 线/D09 裁定；若放开则导航可见 |
| C2 | **V62 修复为后端口径放宽**：`audit_log.entity_id` 列可空（219 行 NULL，如 `research_checkpoint`），`AuditLogRead.entity_id` 由必填 `int` 改为 `int \| None = None`（前端 `—`）。若下游依赖必填 int 需同步 | 已修（最小） | B 线复核；如不接受契约放宽，可改为 DB 清洗/别名（不推荐） |
| C3 | **开发模式 SQLAlchemy `echo` 会记录绑定参数**（`database.py: echo=not settings.isProduction`）：启动 seed 时 `users.password_hash` 的 bcrypt 哈希曾进入开发日志；证据摘录已脱敏。**生产（APP_ENV=production）echo 关闭**；请求口令/密钥 0 命中 | 既有 dev-only 行为 | 如需 dev 也脱敏另开小包；本轮不动 |
| C4 | `q4c06_ops` 有 C06 菜单叶（含 `/admin/roles` 等）但后端 admin-only ⇒ 页面渲染空表/403 提示 | 既有权限模型（非本轮引入） | B 线复核；不改权限语义 |
| C5 | 5 页仍硬编码分页白名单欠账（V63/V64/V56/V54/V55：`pagination={{ pageSize: N }}`，未接 `useTablePagination`） | 既有欠账 | 后续 UI 包迁移（本轮不扩大改动面） |
| C6 | 本地 `backend/.env` 两处环境修复（NEO4J_URI 内嵌凭据 / ORACLE 粘连行） | 本地环境（gitignore） | — |
| C7 | console error 归因：改后 70 条全为 ops/noauth 负面 403 + 4 条既有 antd 静态 message 警告；admin 正常路径 0 | 负面用例预期 | 已归因 |
| C8 | 隔离库数据口径：V57 图库空（Neo4j 测试实例无节点）、V50 待办 0 行、V65 含合成角色 `q4c06_grantdemo`、V72 保存写入隔离库合成角色 | 隔离库证据方式 | 如需非空图/真实角色证据另环境复拍 |
