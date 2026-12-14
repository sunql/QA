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


## T02 / T05（2026-12-15 追加）

```bash
cd backend
DATABASE_URL=.../qa_metadata_test_ont01 uv run alembic upgrade head   # 0213 applied
TEST_DATABASE_URL=.../qa_metadata_test_ont01 uv run pytest app/tests/integration/test_ont_01_acceptance.py -q -s -p no:randomly
# → 3 passed
# [ONT-01 T01] 10 objects: returned=10 sql=2 attachedSelects=1   （T05 修复后）
# [ONT-01 T05] 10 objects: returned=10 sql=2 attachedSelects=1
# [ONT-01 T05] 30 objects: returned=30 sql=2 attachedSelects=1

uv run pytest app/tests/integration/test_business_object_api.py ...（10 个业务对象套件）
# → 60 passed, 1 skipped

alembic downgrade 0212 → exit 0；alembic upgrade head → exit 0（0213 往返）
```


## T03 / T04（2026-12-15 追加）

```bash
cd frontend
npx vitest run src/pages/__tests__/ont_01.test.tsx src/tests/BusinessObjectPage.test.tsx
# → 2 files passed, 17 tests passed（dom-nav / status filter / debounced search / card-list parity /
#    URL restore / empty state / error+retry）
npx tsc -b   # exit 0
```
未做：e2e/ont_01.spec.ts（e2e mockApi 未含 business-objects 路由）、滚动/焦点恢复、详情 code 编码。
