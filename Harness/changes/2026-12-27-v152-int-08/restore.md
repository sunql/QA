# B5 · INT-08 · C06/C08 恢复与授权对账记录（restore）

- **SHA**：`31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`
- **环境**：隔离 PostgreSQL `qa-pg-a1` → `127.0.0.1:5434`；源库 `qa_metadata_test_v152_b5`；恢复库 `qa_metadata_test_v152_b5_restore`；独立 Milvus 逻辑库 `qa_v152_b5`（`http://127.0.0.1:19530`）
- **角色**：DB `qa_user`；夹具业务身份 `qa_b03_restore_owner` / 组织 `ORG-B03` / 角色 `B5_RESTORE_ROLE`
- **开关**：默认 `QA_TEST_PG_RESET=full`、`WIKI_BATCH_VECTOR_DELETE_ENABLED=false`、`WIKI_VECTOR_SYNC_ENABLED=true`（`restore-check` exit 0）
- **迁移头**：源 `0232 (head)` = 恢复 `0232 (head)`
- **未触碰**：生产；5433 的 `qa_metadata`；`default` Milvus 库

## 1. 夹具（执行前）

| 来源 | 内容 |
|---|---|
| `Harness/changes/2026-12-16-v13-b03-p0-06/tools/seed_restore_fixture.py` | 会话归属 / 证据链 / 文档发布指针 / `document_embeddings` 2 chunks |
| 本包 `tools/seed_auth_revocation_fixture.sql` | 活动授权：`user_roles`、`permission_grant(ROLE, b5_restore_menu)`、`data_permission_grant(ROLE, b5_restore_table_active)`、`data_permission_asset_grant(ROLE, b5.asset.active)`；**两次撤权**：删除 `data_permission_asset_grant(b5.asset.revoked)` 与 `permission_grant(ORGANIZATION, b5_restore_menu)`，并各保留一条不可变 `audit_log` DELETE（`outbox_id=990501/990502`） |

**执行前快照** `evidence/restore/before-source.txt`：
- 行数：`permission_grant=1`、`data_permission_grant=1`、`data_permission_asset_grant=1`、`user_roles=1`、`revoke_audit=2`；
- 撤权审计：`990501 data_permission_asset_grant DELETE qa_b03_restore_owner b5.asset.revoked`、`990502 permission_grant DELETE qa_b03_restore_owner b5_restore_menu`。

## 2. 恢复后（首次）

命令（exit 0）：

```bash
MILVUS_URI='http://127.0.0.1:19530' MILVUS_DB_NAME='qa_v152_b5' \
./scripts/verify_backup_restore.sh \
  'postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v152_b5' \
  qa_metadata_test_v152_b5_restore \
  Harness/changes/2026-12-27-v152-int-08/evidence/restore/verify-backup-restore-0232.csv
```

结果（`evidence/restore/verify-backup-restore-0232.log/.csv`）：
- **57/57 PASS**（迁移头、业务表计数、12 项内容校验和、发布指针逐行、会话归属、证据链、**向量可检索性 PASS**：`B03-DOC-001` `writtenCount=2` `retrieved=2`）；
- 授权/元数据/索引对账：`tools/restore_auth_reconcile.sh qa_metadata_test_v152_b5 qa_metadata_test_v152_b5_restore`
  ⇒ `AUTH_RECONCILE_OK`（`auth-reconcile-after.log/.csv`）：活动授权逐行一致、撤权审计逐行一致、**撤销授权在两库行数均为 00（未被重新授予）**、10 张关键表索引存在（缺失 0）。

## 3. 拒绝时（负例注入：防「对账恒绿」）

- 在**恢复库**重新插入被撤销的 `data_permission_asset_grant(b5.asset.revoked)`（模拟旧权限被恢复重新授予），重跑授权对账：
  ⇒ **exit 1** `AUTH_RECONCILE_FAIL fails=2`（`R-01 FAIL src=00 tgt=10` + `A-05` 行不一致）；记录 `evidence/restore/auth-reconcile-negative-regrant.log/.csv`。
- 随后**重建恢复库**（重跑 `verify_backup_restore.sh`，exit 0）并对账：`AUTH_RECONCILE_OK`（`auth-reconcile-restored-again.*`；`verify-backup-restore-0232-recheck.*`）。
- 确认：错误注入被对账检出；恢复后旧权限不被重新授予；撤权审计记录保留；无新增业务副作用。

## 4. 迁移恢复后复查项（C06）

| 面 | 检查 | 结果 |
|---|---|---|
| 元数据 | `alembic_version`=0232 两侧一致；业务表行数/内容校验和（57 项） | PASS |
| 索引/发布指针 | `document_catalog → document_index_run` 逐行一致；10 张关键表 `pg_indexes` 存在 | PASS |
| 授权/撤权 | 活动授权逐行一致；撤权行两库均不存在；`audit_log` 撤权记录保留 | PASS（隔离演练） |
| 向量 | 恢复库发布指针指向活的 Milvus 向量（retrieved 2 / allOk） | PASS |

**限制**：本演练在独立可销毁恢复库 + 合成夹具完成，未触碰生产；真实生产备份窗口/真实授权样本由 D1/发布负责人另行签署；不代签 G1/G5。
临时恢复库已 `DROP DATABASE ... WITH (FORCE)`（不残留共享实例）。

## 5. 回退/恢复默认复核（C08）

- `restore-check --json`（干净 env）：`ok=true`，`{QA_TEST_PG_RESET: full, WIKI_BATCH_VECTOR_DELETE_ENABLED: false, WIKI_VECTOR_SYNC_ENABLED: true}`，exit 0；
- `QA_TEST_PG_RESET=selective`：exit 2，错误「必须恢复 full」；
- 默认恢复后关键正反例复跑结果见 `verification.md` §7（PG 清理 + Wiki 真实向量 + 旧行负例）；
- 历史向量残留只读对账入口见 `rollback.md` §4（不自动重删、不回放原批删请求）。
