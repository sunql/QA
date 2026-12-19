# 验证记录

环境：独占 PG `127.0.0.1:5436/qa_metadata_test`、独占 Milvus v2.4.6 `127.0.0.1:19531`（`MILVUS_TEST_DB_NAME=qa_test_b03_mv`，5 QPS flush 配额）、Neo4j `bolt://127.0.0.1:17689`。

- **RED**：`test_milvus_wiki_batch.py` / `test_b03_wiki_vector_delete.py` 在缺少开关与批量入口时失败（`3435ea6b`）。
- **GREEN / 回归**：
  - `flag=false`：94 passed + 1 failed（`test_mv07` 未显式开启子开关且单命中按契约走原路径导致前提错误；修正为 2 页/请求并显式 `_setFlags(batch=True)` 后，false/true 双模式单跑均 1 passed）。套件耗时 383.40s，其中 200 页既有用例 163.71s。
  - `flag=true`（修正 MV07 后完整重跑）：**95 passed in 219.88s，exit 0**；200 页既有用例降至 2.97s 以内，10 页真实 Milvus 样本 15.62s → 7.86s。
  - 新增大批量 flush 超时分块核验单测：401 ID 按 `[200, 200, 1]` 分块查询，单条表达式 ≤16KB，且只重查未清块（`test_flush_timeout_large_batch_verifies_in_bounded_chunks`）。
  - 只读孤儿对账脚本真实库联调：`scripts/audit_wiki_vector_orphans.py --json` 在真实 PG/Milvus 测试环境跑通（修正 `audit_log.created_at` 列名引用），输出分类且不执行任何删除。
  - 关联单测：`test_milvus_client.py`、`test_milvus_db_isolation.py`、`test_wiki_vector_service.py` 全部通过。
  - `ruff check`：全部通过（exit 0）。
  - 覆盖率：`milvus_wiki_batch.py` 98%，`wiki_vector_service.py` 80%，改动模块合计 81%（≥80% 门槛）。

## 2026-12-19 rebase 与 C02/B01 兼容复验

- rebase 到 `origin/main` `12077da8`（零冲突；C02 实际改 `wiki_import_service.py`，未改 `wiki_page_service.py`/`milvus_*`）。
- rebase 后本地回归：`ruff` 通过；103 passed / 7 skipped（skipped 为 B01 真实 embedding 外部待验），覆盖 C02 新增的两个测试与 B01 publish recovery。
