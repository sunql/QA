# ONT-04 · Verification

## 1. 环境（全部隔离）

| 项 | 值 |
|---|---|
| PG 元数据库 / 业务源替身 | `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14ont04`（专用库；`alembic upgrade head`） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（未连接 7687） |
| Milvus | 本包不触达：`MILVUS_URI=http://127.0.0.1:19531`（死端口）；`MILVUS_TEST_DB_NAME=qa_v14ont04` |
| 串行锁 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...` |
| 固定时钟 | 测试注入 `object_instance_service._today` / `object_knowledge_service._today` = `2026-12-14`（不改生产时钟） |
| 前端依赖 | worktree 内 `node_modules` 指向主仓同锁文件安装（`package-lock.json` 未变；未提交）；构建/测试使用现有锁文件 |

## 2. 后端测试

### 2.1 起始回归 + 新增（最终一次）

```bash
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v14ont04" \
TEST_NEO4J_URI="bolt://localhost:7688" \
MILVUS_URI="http://127.0.0.1:19531" MILVUS_TEST_DB_NAME="qa_v14ont04" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/integration/test_p103_v13_a03_claim_map.py \
  app/tests/unit/test_p103_v13_a03_locator.py \
  app/tests/unit/test_knowledge_document_search.py \
  app/tests/unit/test_v14_ont04_query_contract.py \
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py
```

结果：**86 passed in 61.06s，退出码 0**（18 新增集成 + 16 新增纯函数单测 + 52 起始回归）。

### 2.2 受影响旧套件

| 命令（同环境变量/锁） | 结果 | 退出码 |
|---|---|---|
| `pytest -q -p no:randomly app/tests/unit/test_pending_delivery_contract.py test_pending_delivery_summary_wiring.py test_pending_delivery_ontology_migration.py test_agent_tools_procurement.py test_delivery_tracking_query.py test_delivery_tracking_handler.py test_ontology_binding_resolver.py test_object_workbench_service.py` | **181 passed, 14 warnings in 67.91s**（warning 为既有 PytestWarning） | 0 |
| `pytest ... integration/test_ontology_binding_resolver_api.py unit/test_v14_d09_route_dedup.py` | **21 passed in 6.71s** | 0 |
| `pytest ... integration/test_app_wiring.py` | **7 passed in 9.64s** | 0 |
| `pytest ... integration/test_route_auth_guard.py integration/test_governance_write_route_auth.py` | **59 passed in 25.94s** | 0 |
| `pytest ... unit/test_v13_d04_route_authorization.py production_auth_guard.py feature_flags_two_state.py v14_d09_startup_validation.py v13_a01_route_diff.py` | 首轮：66 passed, 1 failed（`test_feature_flags_two_state::test_开关清单与config一致`：新开关未登记）→ 已在两态表补 `ENABLE_OBJECT_KNOWLEDGE`；复跑 `test_feature_flags_two_state.py` **15 passed in 17.03s** | 修复后 0 |

### 2.3 新增测试文件 / 节点

- `backend/app/tests/unit/test_v14_ont04_query_contract.py`（16 例）：绑定能力拒绝、SQL 构形
  （组织分组/关闭排除/异常单列/PG 方言/日期校验）、共享收货聚合加性、定位符脱敏、缓存键隔离、C4 契约。
- `backend/app/tests/integration/test_v14_ont04_instances.py`（9 例）：C01/C02/C05/C08/C09/T02/T04。
- `backend/app/tests/integration/test_v14_ont04_knowledge_evidence.py`（9 例）：C03/C04/C06/C07/C10/C11/C12/T05。
- 所有集成用例均为真实 PostgreSQL + 完整 HTTP（ASGI）链路 + 真实数据库对象；
  业务源为同实例真实 PG `thbi` schema 替身（真实 asyncpg + 只读事务 + 真实执行守卫），
  **无 sqlite**、**无 mock service 替代**。

## 3. 前端测试

```bash
cd frontend
npm run test -- src/tests/ont04Knowledge.test.tsx src/i18n/i18n.test.ts \
  src/tests/ont03Governance.test.tsx src/tests/objectWorkbenchApi.test.ts
npm run build
npx playwright test e2e/ont_04.spec.ts   # 本机 5173 被共享容器占用 ⇒ 临时配置改用 5174
```

- Vitest：**4 files / 54 passed，退出码 0**（ONT-04 自身 16 例；其余 38 为受影响/守卫套件）。
- `npm run build`（`tsc -b && vite build`）：**成功，退出码 0**（仅有既有 chunk size 告警）。
- Playwright：**1 passed**（`e2e/ont_04.spec.ts`，自包含 mock，隔离端口 5174；未触碰 5173 共享服务）。
  - 证据截图：`Harness/changes/2026-12-20-v14-ont04/deliverables/object-knowledge-panel.png`（脱敏演示数据）。
- 说明：`e2e/ont_04.spec.ts` 使用浏览器层 mock 验证 UI/交互；不把 mock 结果计入 G3 或真实联调。

## 4. 静态检查 / 清理

- 新增/改动后端文件 `ruff check`：**All checks passed**。
- `git diff --check`：退出码 0（见最终归档提交前校验）。
- 无迁移 ⇒ 不涉及 `alembic upgrade` 新版本 / 单 head 变更（测试库仍由 conftest 跑 `upgrade head`）。

## 5. 产物路径（相对本归档）

- `deliverables/instance-evidence.csv`
- `deliverables/C4-C5-map.md`
- `deliverables/source-query-reconciliation.md` / `.csv`
- `deliverables/locator-evidence.md`
- `deliverables/object-knowledge-panel.png`

## 6. 未执行 / 环境限制

- 生产 THBI Oracle 实例不可达（DMZ）⇒ Oracle 实机未验；仅 Oracle 方言 SQL 构形单测。
- P1-04 C4 未交付 ⇒ T04 无真实 C4 结果/语义版本；T07 联合验收未执行。
- G1/G2 未签署 ⇒ 不做正式联调/放行；未执行 ONT-05/ONT-06 现场联调。
- 未部署生产、未 push/合并、未操作共享库、未发对外消息/ERP 写回。
