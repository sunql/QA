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


## T04 补完（2026-12-15）

- 详情深链 `/business-objects/:code`（App.tsx 新路由）+ 占位详情页（code/主域/附域/头表类/图标签/说明，「返回列表」）
- 滚动与焦点恢复：进入详情前 sessionStorage 记 scrollY + focusCode；返回后恢复并聚焦
- 测试：`ont_01.test.tsx` +1（detail link encodes code and back returns to the same filtered list）
- 全量：`ont_01.test.tsx` + `BusinessObjectPage.test.tsx` → 18 passed；`tsc -b` exit 0

## T07 C 矩阵（可复验节点）

| 编号 | 节点 / 状态 |
|---|---|
| C01 全量看主附域和全部（总数 6、供应商跨两域） | `test_ont_01_acceptance.py::TestT02Samples::test_six_object_samples_and_scope_expectation` ✅ |
| C02 仅授权订单、明细后搜索供应商（目录 2） | ⛔ 阻塞：对象授权依赖 P0-01 `scope-fixtures.json` 未提供 |
| C03 孤立类、空主类（待完善） | `TestT02Samples`（NCR headerClassId None；孤立类存在但无 BO 绑定）✅ |
| C04 无权直达 | ⛔ 阻塞于 P0-01 |
| C05 列表第 2 页进入详情再返回 | `ont_01.test.tsx::detail link encodes code and back returns to the same filtered list` ✅（筛选+URL 返回） |
| C06 首请求晚到 | 前端请求序号（过期响应丢弃）已实现；无自动化节点（可补） |
| C07 10/30 对象摘要 HTTP/SQL 无逐卡递增 | `TestT05BatchLoad` ✅（SQL 恒 2 条，附域 1 条） |
| C08 摘要超时后重试 | ⏳ 未做（无摘要接口；当前只有 list 接口的错误重试） |
