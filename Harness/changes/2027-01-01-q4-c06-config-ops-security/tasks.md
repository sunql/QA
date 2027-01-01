# Q4-C06 · tasks（任务拆分与完成度）

> 任务书：`docs/1230/QA_Harness_第四批开发工作包_V1.3/C线/C06_第三轮：配置运维、安全与系统管理.md`
> 状态图例：`[x]` 完成 ／ `[ ]` 待验 ／ `[-]` 明确不做

## A. 只读预检与环境

- [x] T1 读任务书/00/05/03/10/06、C04/C05 六件套、B09 记录、navSampleScope、权限安全/数据AI治理规则
- [x] T2 确认工作树/分支/基点 `ca2fcfe2`；`git status`/`git rev-parse HEAD`
- [x] T3 专用库 `5434/qa_metadata_test_q4c06` 由 5433 存量 0235 **只读** `pg_dump --data-only` 克隆（187 表 / menu 125 / visible=false 22 / users 23 / roles 7；5433 零写入）
- [x] T4 建 3 合成身份（`q4c06_admin` / `q4c06_ops` / `q4c06_noauth`）+ 合成角色 `q4c06_grantdemo`（部分授权，演示半选）；口令只存本机 `/tmp`，不进产物
- [x] T5 修复本机 `backend/.env` `NEO4J_URI` 内嵌凭据（gitignore，不入库）⇒ `/status` `/graph` 可用
- [x] T6 起隔离栈（后端 8063 / 前端 5213）；环境快照 `evidence/00-env-snapshot.json`

## B. 改前基线

- [x] T7 改前真实采集 `Q4C06_MODE=before` → `03-capture-before.json`（83 张 `before_*.png`）
- [x] T8 API 探针改前（导航/越权/脱敏/审计 500 复现）
- [x] T9 差异清单 C06-D-01…D-08（见 `baseline.md` §3.2）

## C. 实现（按差异开发，最小改动）

- [x] T10 样式批次 `v36-config-ops-security`（19 前缀，登记 + 启用；回退=移除 id）
- [x] T11 模板对齐 17 页（`PageHeader` + 复用既有 i18n 键；不改 i18n）
- [x] T12 去双留白（8 页 `padding:24` 去掉）
- [x] T13 修 V64 用户管理 1440 横向溢出（列宽显式化 + `scroll.x`）
- [x] T14 修 V66 菜单管理 390 横向溢出（中心预览 Radio 换行）
- [x] T15 修 V62 审计 500（后端 `AuditLogRead.entity_id` 可空；前端 null→`—`）
- [x] T16 组织树 / 菜单树补滚动容器（`maxHeight:60vh; overflow:auto`）
- [x] T17 测试：更新 `navSampleScope.test.tsx`（v36 + 旧断言口径更新），`tsc -b` 0 错，定向 vitest 全过

## D. 改后取证与交付

- [x] T18 改后真实采集 `Q4C06_MODE=after` → `03-capture.json`（含 V72 授权弹窗/保存反馈、390 表单、暗色/英文、窄屏菜单、角色/无授权）
- [x] T19 API 探针改后（`02-probes.json`：越权 403 / 脱敏 / 审计 200 / 隐藏项）
- [x] T20 核心检查点核对（半选 / 审计过滤 / 图表缩放 / 表单不溢出 / 普通用户不可访问管理入口 / 无秘密）
- [x] T21 六件套（baseline/design/tasks/verification/rollback/summary）
- [x] T22 D04 交付：`docs/nav/evidence/UI-V14.md` **§11 第三轮分表** + `docs/nav/ui/run-q4-c06.json` + `docs/nav/ui/shots/q4-c06/`
- [x] T23 `git diff --check`；本地提交（不 push / 不开 PR / 不合并 / 不改 main）
- [x] T24 停隔离栈；删除临时口令；凭据扫描

## E. 待验 / 明确不做

- [ ] T25 真实 LLM/真实业务库的生产侧语义证据（本包仅隔离库；D 线在获准环境复拍）
- [ ] T26 B 线复核签名（权限/授权写路径；本包提供 403/半选/保存反馈实测）
- [ ] T27 `q4c06_ops` 对管理页「有菜单叶但 API 403」属既有 admin-only 设计（登记 concern，不改）
- [-] T28 不迁移 ModelConfig/Embedding/AdminTools/AdminUsers/AdminOrganizations 的硬编码分页到模板（既有白名单欠账，登记 concern）
- [-] T29 不恢复隐藏菜单（V61 opsDashboard / V68 changePassword 保持 `visible=false`）
- [-] T30 不改 `frontend/src/i18n/*.ts`、不改 `App.tsx` 路由表、不改菜单种子、不跑迁移
