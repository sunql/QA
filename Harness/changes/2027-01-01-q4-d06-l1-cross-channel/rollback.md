# Q4-D06 · rollback ｜ 回退与清理

## 1　回退对象

| 对象 | 位置 | 回退方式 |
|---|---|---|
| 隔离测试库 | `localhost:5434/qa_metadata_test_q4d06` | `DROP SCHEMA public CASCADE; CREATE SCHEMA public;` → `pg_restore` `/tmp/q4d06/qa_metadata_5433_clone.dump`（或 `DROP DATABASE` 后重建） |
| 隔离库内 THBI 替身 schema | 同一隔离库 `thbi.*` + `data_source#1` 改指本机 5434 + 类 v2 绑定/授权 | 随隔离库重置一并消失（`DROP SCHEMA public CASCADE` 不含 `thbi`，需额外 `DROP SCHEMA IF EXISTS thbi CASCADE`） |
| 测试应用与凭据 | 5434 `ai_application`（`procurement-readonly` / `production-plan-attainment`）+ 用户 `d06-*` + 角色 `D06_*` + 随机测试口令（`/tmp/q4d06/test-users.json`） | 隔离库重置即清除；`/tmp` 口令文件可删除 |
| 共享 5433 | **零写入** | 无需回退；前后关键表读数一致（见 `deliverables/audit-evidence.json`） |
| 仓库 | 仅新增 `Harness/changes/2027-01-01-q4-d06-l1-cross-channel/` | `git rm -r <本目录>` 或 revert 本地提交（未 push） |
| 产品 | 未改 | 无 |

## 2　隔离库重建步骤（可复跑）

```bash
export PGPASSWORD=<from backend/.env>
psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4d06 \
  -c "DROP SCHEMA public CASCADE; DROP SCHEMA IF EXISTS thbi CASCADE; CREATE SCHEMA public; GRANT ALL ON SCHEMA public TO qa_user;"
pg_restore -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4d06 \
  --no-owner --no-privileges --exit-on-error /tmp/q4d06/qa_metadata_5433_clone.dump
cd tools
../../../../backend/.venv/bin/python setup_world.py
../../../../backend/.venv/bin/python provision_apps.py
../../../../backend/.venv/bin/python run_rows_admin.py
../../../../backend/.venv/bin/python run_rows_proc.py
../../../../backend/.venv/bin/python run_rows_receipts.py
../../../../backend/.venv/bin/python run_rows_close.py
../../../../backend/.venv/bin/python row_23_handoff.py
../../../../backend/.venv/bin/python build_report.py
```

## 3　残留与影响

- 共享 5433：只做过 `pg_dump` / `SELECT count`，无 INSERT/UPDATE/DELETE；
- 共享 Neo4j/Milvus/MinIO/Oracle/MySQL：未连接；
- 本机 `/tmp/q4d06/`：`qa_metadata_5433_clone.dump`（19MB）+ `test-users.json`（隔离测试口令，非生产凭据），可删除；
- 本分支未 push / 未开 PR / 未合并 main。
