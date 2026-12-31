# Q4-C06 · rollback（回退办法）

> 任务书 §5：仅关闭当前批次范围，验证前批仍可用，不批量回退其他页面。

## 1　最小回退（关闭本轮样式批次，前批不受影响）

编辑 `frontend/src/theme/navSampleScope.ts`：

1. 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `"v36-config-ops-security"`。
2. （可选）删除 `NAV_CONFIG_OPS_SECURITY_PATH_PREFIXES` 与 `NAV_SAMPLE_SCOPE_BATCHES["v36-config-ops-security"]` 登记行。

效果：C06 路由立即回到旧壳变量（`--header-height:72px`、`--page-title-font-size:22px`、`--topbar-divider-color` 默认色）；
`v31`–`v35` 前批不受影响；`PageHeader` 仍是共享组件，只是不再吃样板作用域变量（回到 22px 全局默认）。
验证：`cd frontend && npx tsc -b` 0；`npx vitest run src/tests/navSampleScope.test.tsx`（移除 v36 后需同步回退该测试的 v36 用例）。

## 2　代码回退（按提交逐笔 revert，互不耦合）

| 提交 | 内容 | 回退命令 |
|---|---|---|
| `feat(q4-c06)` | v36 批次 + 17 页 PageHeader/去双留白 + V64/V66 溢出 + 组织树/菜单树滚动 + 测试 | `git revert <feat(q4-c06) SHA>` |
| `fix(q4-c06)` | V62 审计 500（后端 `AuditLogRead.entity_id` 可空 + 前端 null→`—`） | `git revert <fix(q4-c06) SHA>`（独立，可单独回退：仅影响 V62 500 修复） |
| 证据目录 | 六件套 + tools + evidence + logs + UI-V14 §11 + 截图 + run manifest | 删除本目录与 `docs/nav/ui/shots/q4-c06/`、还原 `docs/nav/evidence/UI-V14.md` 追加节 |

> 说明：`feat` 与 `fix` 若在同一次提交，按其文件清单逐文件回退即可（`git checkout ca2fcfe2 -- <file>`）。
> 回退后勿动 `v31–v35`、`App.tsx`、`i18n`、菜单数据。

## 3　数据 / 环境回退

| 对象 | 回退方式 |
|---|---|
| 专用库 `5434/qa_metadata_test_q4c06` | 本包独占，可整库丢弃重建（`DROP DATABASE` + 由 5433 只读克隆重灌）；不涉共享 5433 |
| 合成身份/角色（`q4c06_*`、`q4c06_grantdemo`） | 随专用库丢弃；不写 5433 |
| 隔离栈（后端 8063 / 前端 5213） | 取证后已停止（`kill $(cat /tmp/q4c06_backend.pid /tmp/q4c06_frontend.pid)`）；不影响共享 8000/5173 |
| 本机 `backend/.env`（gitignore，不入库） | 若需恢复：`NEO4J_URI` 重新写回原内嵌凭据形态（仅本机；不推荐——原形态令 Neo4j driver 报错）；该文件名不在 git 跟踪 |
| 临时口令 `/tmp/q4c06_pw` | 已删除 |
| 共享 5433 `qa_metadata` | **零写入**（仅 `pg_dump` + SELECT），无需回退 |

## 4　回退后复核

```bash
cd frontend && npx tsc -b                       # 0 错
npx vitest run src/tests/navSampleScope.test.tsx \
  src/tests/WorkflowDefinitionsPage.test.tsx src/tests/WorkflowInstancesPage.test.tsx \
  src/tests/WorkflowApprovalsPage.test.tsx src/tests/DictionaryConfigPage.test.tsx \
  src/tests/AdminSystemConfigPage.test.tsx src/tests/AdminToolsPage.test.tsx \
  src/tests/ModelConfigPage.test.tsx src/tests/EmbeddingProvidersPage.test.tsx \
  src/tests/Neo4jGraphPage.test.tsx src/tests/MilvusVectorsPage.test.tsx \
  src/tests/ServiceStatusPage.test.tsx src/tests/UsagePage.test.tsx \
  src/tests/OpsDashboard.test.tsx src/tests/ProfilePage.test.tsx \
  src/tests/ChangePasswordPage.test.tsx src/tests/AdminAuditPage.test.tsx \
  src/tests/AdminMenusPage.test.tsx src/tests/AdminRolesPage.test.tsx \
  src/tests/AdminUsersPage.password.test.tsx src/tests/MenuGrantModal.component.test.tsx \
  src/tests/listPaginationTemplate.test.ts
```

前批可用性：`v31–v35` 路由命中与作用域变量测试（`navSampleScope.test.tsx` 中 C03/C04/C05 段）在仅移除 `v36` 启用 id 后仍应通过（v36 段用例需随回退同步移除或改断言）。

## 5　回退面外的「不可回退」项（提示）

- 隔离库 `q4c06_grantdemo` 的授权在 V72 保存反馈实测中被真实改写（仅隔离库合成角色；随库丢弃，无业务影响）。
- 未做任何生产/共享写操作、未 push/合并/发版 ⇒ 无生产回退面。
