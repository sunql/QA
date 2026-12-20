# D03 · 基线与环境（V1.4）

- **分支**：`feat/v14-d03`（worktree：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-d03`）
- **基线提交**：`8b443fae`（`test(p0-06): 第三次重算 CI 基线`）
- **建分支时的 `origin/main`**：`8b443fae`
- **归档时刻的 `origin/main`**：`40adbc3d`（`docs(d10): V1.4 FIX-07 —— V27–V35 知识文档与守卫对齐`）+ `1d311b49`（`docs(p1-03): A03.01 绑定链地图固化`）
  ⇒ 分支比 `origin/main` **少 2 个提交**；两者都**不碰**本包改动的 4 个文件
  （`ontology_service.py` / `messages_zh.py` / `procurement_bindings.py` / `ClassCardGrid.tsx`）
  ⇒ **无冲突风险**，合入时按顺序即可。
  ⚠️ 其中 `40adbc3d` 已把 **V27 的 docstring 漂移**（`seed_menu_config.py` 的「9/60/69」→「13/68/81」）
  与 **V35 的 MD5 → sha256 注释**修掉，并加了守卫
  （`backend/app/tests/unit/test_v14_d10_menu_seed_alignment.py` /
  `test_v14_d10_schema_version_and_metrics_bucket.py`）⇒ 本包**不重复**修，只做核对确认。

---

## 1. 隔离环境（本包所有实测都用这组）

| 项 | 取值 | 说明 |
|---|---|---|
| 测试 PG | `postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14d03` | 端口 **5434**（`qa-pg-a1`）⇒ **不是** 5433（开发栈） |
| 迁移 head | **0219**（ONT-03 的 `base_release_id`） | 本包**无新增迁移** ⇒ 无需 0220+ |
| Neo4j | `bolt://localhost:7688`（`qa-neo4j-test`） | **不是** 7687（开发图谱，测试会 DETACH DELETE 清它） |
| Milvus 库 | `MILVUS_TEST_DB_NAME=qa_v14d03` | 共享 Milvus ⇒ 用**库名**隔离；**不** drop `default` 库集合（flush 配额 0.1 qps） |
| pytest 串行 | `python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest ...` | 同机还有一条线在跑 ⇒ 必须加锁 |
| 前端 | `npm ci`（锁文件 `package-lock.json`）+ `npx vitest run <files>` | — |

⚠️ **测试库口令**：从主检出 `backend/.env` 抄（worktree 内无 `.env`）⇒ **不落盘**到本归档、不进 git。

## 2. ⚠️ 一个**必须记录**的测试环境坑（会让人误判「挂死」）

`OntologyService._syncClassEmbeddingBestEffort` 是 **fire-and-forget 后台任务**，任务体做
embedding 网络调用 + **Milvus flush（单次 10-25s，flush 配额 0.1 qps）**。

⇒ 建类/改类各触发一次 ⇒ 本包 20 余次写操作 ⇒ **整套跑 > 15 分钟不结束**，
且 pytest-asyncio 关闭事件循环时被 pending 任务拖住（实测进程 CPU 仅 6.99s，栈停在 `select`）。

**处置**：本包三份集成测试都加 `autouse` 夹具 `_skipVectorSync`，
把 `OntologyService._syncClassEmbeddingBestEffort` 与 Milvus 写入/删除**替换成 no-op**
（理由：向量同步是**独立**关注点，由既有的向量用例覆盖）。
⇒ 同一套用例从 > 15 min 降到 **12.9s**。

⚠️ 这是**测试侧**的隔离措施，**不改生产行为**；若将来要在集成测试里断言向量，
必须显式等待后台任务（既有范式见 `backend/app/tests/integration/test_ontology_api.py::_drainVectorSyncTasks`）。

## 3. 本包**未**使用的环境

| 项 | 说明 |
|---|---|
| 生产环境 | **未部署**、未连生产、未发版 |
| 真实业务源 | 只读；本包未触碰任何业务库连接（采购绑定用的是**元数据库**里的绑定表） |
| LLM / Embedding provider | 未调用（向量同步被测试夹具关闭） |

## 4. 复跑命令（一条龙）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-d03/backend
uv sync --frozen --extra dev

PW=$(cat /tmp/d03_db_pw)   # ⚠️ 从主检出 backend/.env 抄；不要写进仓库
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:${PW}@localhost:5434/qa_metadata_test_v14d03"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v14d03"

uv run alembic upgrade head          # head = 0219

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/integration/test_ontology_class_grouping.py \
  app/tests/integration/test_ontology_class_grouping_acceptance.py \
  app/tests/integration/test_ontology_class_property_write_gate.py \
  app/tests/integration/test_ontology_class_versioning.py \
  app/tests/integration/test_v14_d03_cards.py \
  app/tests/integration/test_v14_d03_inheritance.py \
  app/tests/integration/test_v14_d03_effective_bindings.py

cd ../frontend && npm ci && npx vitest run \
  src/tests/ClassTabAuthorizedView.test.tsx \
  src/tests/OntologyClassCard.test.tsx \
  src/tests/OntologyPage.test.tsx \
  src/tests/V14D03OntologyCards.test.tsx
```
