# ONT-01 — verification.md

## 环境

| 项 | 值 |
|---|---|
| 专用测试库 | `postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_ont01`（`alembic upgrade head` → `0212`） |
| Neo4j 测试实例 | `bolt://localhost:7688` |

## 已跑命令

```bash
cd backend
TEST_DATABASE_URL=.../qa_metadata_test_ont01 TEST_NEO4J_URI=bolt://localhost:7688 \
  uv run pytest app/tests/integration/test_ont_01_acceptance.py -q -s -p no:randomly
# → 1 passed
# [ONT-01 T01] 10 objects: returned=10 sql=11 attachedSelects=10
# [ONT-01 T01] 30 objects: returned=30 sql=31 attachedSelects=30
```

## 验收矩阵状态

- ONT-01.C01–C08：未执行（T02–T07 待做）
