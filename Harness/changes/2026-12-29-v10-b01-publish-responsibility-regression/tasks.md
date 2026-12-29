# B01 · 任务清单（tasks）

| # | 任务 | 状态 | 证据 |
|---|---|---|---|
| T1 | 读取总控 / 任务书 / 代码核查清单 / 交接表 / 验收总表 / 仓库 `CLAUDE.md` 与 `Harness/rules/` | ✅ 完成 | `baseline.md` §1 |
| T2 | 确认基线：`origin/main` SHA、#370 已合并、0234 与两个 service 在 main | ✅ 完成 | `baseline.md` §1、§3 |
| T3 | 建独立 worktree + 分支（不动主检出目录） | ✅ 完成 | `.worktrees/b01` / `feat/b01-publish-responsibility-regression` |
| T4 | 建**隔离**真实 PG 库 `qa_metadata_test_b01`（5434），`alembic upgrade head` ⇒ head=0234 | ✅ 完成 | `evidence/migration-evidence.log` |
| T5 | 既有 #370 测试基线（40 passed） | ✅ 完成 | `evidence/baseline-existing-tests.log` |
| T6 | 迁移路径回归：head/列/FK(RESTRICT)/索引、0233↔0234 可逆、**无未授权写入** | ✅ 完成 | `evidence/verification-tests.log`、`verification.md` |
| T7 | 发布状态矩阵：无指针 / ACTIVE / ARCHIVED / VALIDATED / DRAFT | ✅ 完成 | 同上 |
| T8 | **回滚（副本式）**写指针回归 | ✅ 完成 | 同上 |
| T9 | **先后归档**（新版不覆盖 ⇒ 保留旧指针 ⇒ ARCHIVED）回归 | ✅ 完成 | 同上 |
| T10 | **域/全局交叠**回归 + **确认错误投影** | ✅ 完成 | 同上 + `design.md` §4 |
| T11 | **存量行（B03-6）**：真实迁移往返复现「指针恒 NULL + 在 ACTIVE manifest 里」⇒ 读模型**不得**推断「已发布」 | ✅ 完成 | 同上 |
| T12 | 责任字段矩阵：部门/人各自独立、名称映射、缺失标记、只维护部门不误显示责任人 | ✅ 完成 | 同上 |
| T13 | 发布指针**专用批查询数**实测（≤ 1 次，与对象数无关） | ✅ 完成 | 同上（stdout 打印） |
| T14 | 权限负例：不可见对象不泄露发布 / 责任元数据 | ✅ 完成 | 同上 |
| T15 | 缺陷最小修复设计（域/全局交叠）+ B03-6 数据治理登记 | ✅ 完成 | `design.md` §4、`blockers.md` |
| T16 | 给 C01 的稳定契约（字段 / 缺失语义 / 权限口径 / 已知限制） | ✅ 完成 | `design.md` §5 |
| T17 | 交付物（baseline/design/tasks/verification/rollback/blockers + evidence；summary 见交付报告）齐备 | ✅ 完成 | 本目录 |
| T18 | 独立 commit + 推送分支（**不开 PR、不合并**） | ✅ 完成 | `summary.md` §8 |
| T19 | 真实目标环境（5433 `qa_metadata`）迁移状态确认 | ⛔ **BLOCKED** | `blockers.md` B1 |
| T20 | 存量对象指针补录（数据治理） | ⛔ **BLOCKED** | `blockers.md` B2 |
| T21 | 域/全局交叠的**代码修复**（B2 方案） | ⛔ **BLOCKED**（需新增迁移 ⇒ 超出本包边界） | `design.md` §4.2、`blockers.md` B3 |

## 本包新增/改动的文件

| 文件 | 类型 | 说明 |
|---|---|---|
| `backend/app/tests/integration/test_b01_publish_responsibility_regression.py` | **新增** | 回归用例（迁移 / 状态矩阵 / 责任矩阵 / 批读 / 权限负例） |
| `backend/run_b01_tests.sh` | **新增** | 隔离跑测入口（5434 + `qa_metadata_test_b01` + Neo4j 7688 + Milvus 独立库名） |
| `Harness/changes/2026-12-29-v10-b01-publish-responsibility-regression/*` | **新增** | 六项交付物 + 证据 |

**未改动**（刻意）：`backend/alembic/versions/*`、`backend/app/services/business_object_publish.py`、
`backend/app/services/business_object_responsibility.py`、`backend/app/services/semantic_release_*.py`、
`backend/app/domain/schemas.py`、`backend/app/api/v1/*`、`frontend/**`、任何 i18n 文件。
