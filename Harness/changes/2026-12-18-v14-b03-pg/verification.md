# 验证记录

环境：独占容器 `qa-pg-b03-pg`（`127.0.0.1:5435/qa_metadata_test`，postgres:16-alpine），Neo4j `bolt://127.0.0.1:17688`。

| 模式 | 命令 | 结果 | 套件耗时 |
|---|---|---|---|
| full | `QA_TEST_PG_RESET=full pytest -q -p no:randomly app/tests/integration/test_b03_pg_reset.py app/tests/integration/test_wiki_batch_delete_api.py` | 45 passed (exit 0) | 65.75s |
| shadow | `QA_TEST_PG_RESET=shadow ...` | 45 passed (exit 0) | 66.61s |
| selective | `QA_TEST_PG_RESET=selective ...` | 45 passed (exit 0) | 53.66s |
| ruff | `ruff check app/tests/_pg_support.py app/tests/_pg_reset.py app/tests/integration/test_b03_pg_reset.py` | All checks passed (exit 0) | - |

实测清理成本（151 张表）：
- full：151 张表，总耗时 371.0ms。
- selective（1 行写入）：direct=1，FK closure=18，planned=19，probe=47.1ms，lock=3.7ms，truncate=38.8ms，total=119.1ms。
- selective（全空）：planned=0，probe=9.3ms，lock=1.4ms，total=20.9ms。

说明：本套件为局部验证，不能替代 B03-QA 的集成四分片 A/B 对照。

## 2026-12-19 rebase 与风险加固

- rebase 到 `origin/main` `12077da8`（含 C02/B01/C03，无冲突）。
- 新增：跨 schema 入向 FK 终止检测；`RESTART IDENTITY CASCADE` 显式断言；实际行数 vs `reltuples` 守卫；活动写者锁阻断与后台只读不误伤回归测试。
- CI shard 0 修正：移除误伤 ontology 后台 `create_task` 的 `pg_stat_activity` 活动会话预检，默认 `full` 恢复原锁语义；`full` / `shadow` / `selective` 各 **49 passed**；`ruff check` 通过。
