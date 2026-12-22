# INT-08 · B03-QA 性能归因与发布恢复 · baseline

- **包号**：V1.5.1 · INT-08（B 线 · 数据与语义 · 第 1 批）
- **工作区**：`.worktrees/v15-b`，分支 `feat/v15-int08`
- **基线 SHA**：`c3acbdc1`（`origin/main`，2026-12-22）
- **日期**：2026-12-22
- **零迁移**：本包不新增迁移；当前 `alembic heads` = `0225 (head)`（单头）
- **未触碰**：生产环境、`pending_delivery_query/sql`、`object_instance_query`、其他线契约、`baseline.csv`、CI 分片算法与超时

## 1. 已有实现与同版证据（复用）

| 能力 | 主提交 / PR | 现状（已在 main） | 既有归档证据 |
|---|---|---|---|
| B03-PG 公共夹具按实际状态清理 | `69b36a5b`（#248 已合并） | `backend/app/tests/_pg_reset.py` + `_pg_support._truncateAll`；`QA_TEST_PG_RESET` 默认 `full`，`shadow`/`selective` 试验；未知值告警回退 `full`；保留 `RESTART IDENTITY CASCADE` | `Harness/changes/2026-12-18-v14-b03-pg/`（本地 49 passed；151 表稀疏写入 371.0ms → 119.1ms；PG01–PG08 全 PASS；**仅局部样本，缺 B03-QA 四组对照**） |
| B03-MV Wiki 批量删除合并 flush | `178f33e0`（#249 已合并） | `backend/app/infrastructure/milvus_wiki_batch.py` + `WikiVectorService.deletePagesVectors`；`WIKI_BATCH_VECTOR_DELETE_ENABLED` 默认 `false`；总开关 `WIKI_VECTOR_SYNC_ENABLED` 默认 `true`；M3.3 检索孤儿保护独立于批量开关 | `Harness/changes/2026-12-18-v14-b03-mv/`（flag=true 95 passed / 219.88s；200 页 163.71s → <2.97s；10 页真实 Milvus 15.62s → 7.86s；MV01–MV08 PASS；**缺 INT-08 跨域同名与四组对照**） |
| Milvus 客户端 minor 对齐与对账 | `77962359`（#279） | `pymilvus` 3.0.1 → **2.4.15**（服务端仍 `milvusdb/milvus:v2.4.6`）+ `setuptools<81`；新增 `scripts/sync_ontology_vectors.py`；孤儿对账脚本修正表列名 | 当前 main 已含；`pymilvus 2.4.15` 实测可连 `qa-milvus-b03:19531` |
| B03 方案与模板 | `00fd8735`（#282） | `docs/1211/1214/B03_CI_Performance_V1.0.md`、`docs/1211/1214/QA_B03_Performance_Harness_V1.4/`（含 `runs_template.csv`） | 本包按该模板归档 `runs.csv` |
| V1.5.1 总控与任务书 | `c3acbdc1`（#283） | `docs/1220/QA_Harness_V1.5.1/`（未跟踪于主工作区，已只读核对） | 本包范围依据 |

## 2. 开关与优先级（以代码为准）

| 开关 | 实际变量名 | 默认值 | 解析位置 | 说明 |
|---|---|---|---|---|
| PG 清理策略 | `QA_TEST_PG_RESET` | `full` | `backend/app/tests/_pg_reset.py:resolveResetMode` | `full` / `shadow` / `selective`；未知值 WARNING 后回退 `full`；仅测试进程，不进生产配置 |
| PG 锁等待 | `QA_TEST_PG_RESET_LOCK_TIMEOUT_MS` | `3000`（上限 `60000`） | 同上 | 局部有限锁等待，超时回滚并抛出 |
| Wiki 批量删除子开关 | `WIKI_BATCH_VECTOR_DELETE_ENABLED` | `false` | `backend/app/config.py:98` / `wiki_page_service._batchVectorDeleteEnabled` | 仅 `deletePages` PG 提交成功后、命中 >1 时走单次合并删除与 flush |
| Wiki 向量同步总开关 | `WIKI_VECTOR_SYNC_ENABLED` | `true` | `backend/app/config.py:94` | 总开关优先；关闭时零向量操作；四组实验必须保持 `true` |

> 备注：#282 方案建议名与真实代码一致（`QA_TEST_PG_RESET`、`WIKI_BATCH_VECTOR_DELETE_ENABLED`）；
> `QA_TEST_PG_RESET` 额外有 `QA_TEST_PG_RESET_LOCK_TIMEOUT_MS`（本包仅登记，不改默认）。

## 3. 本机隔离环境基线

| 依赖 | 实例 / 版本 | 说明 |
|---|---|---|
| PostgreSQL | `qa-pg-a1`，`127.0.0.1:5434`，库 `qa_metadata_test_v151b` | 本线专用库；`_pg_support.assertTestDatabase` 双白名单（库名 `qa_metadata_test*` + 回环主机） |
| Neo4j | `qa-neo4j-test`，`bolt://localhost:7688`（5.23-community） | 禁用 `7687`（生产/共享） |
| Milvus | `qa-milvus-b03`（`milvusdb/milvus:v2.4.6`），`http://127.0.0.1:19531`，逻辑库 `qa_v151b` | 启动前为 Exited 状态；本包 `docker start qa-milvus-b03` 后健康（`19091/healthz`=OK） |
| Python / 依赖 | Python 3.12.14；`pymilvus 2.4.15`；SQLAlchemy 2.0.51；asyncpg 0.31.0 | `backend/.venv`（`uv sync --frozen --extra dev` 后状态） |
| 迁移头 | `0225`（单 head） | `.venv/bin/python -m alembic heads` ⇒ `0225 (head)` |

## 4. 既有结果边界（不得当作本轮实测）

- `Harness/changes/2026-12-17-v13-three-round-g1/` 是**旧 SHA `29e189eb`** 三轮 attempt 归档（run 50034312600）：
  轮 1/2/3 偏斜 +16.1% / +59.1% / +48.1%，**不是冻结候选 SHA，禁止拼入本轮三轮**。
- `2026-12-16-v13-b03-ci-performance/` 只交付采集插件与汇总器（本地/Synthetic 证据），不含优化开关。
- `2026-12-16-v13-b03-p0-06/` 备份恢复对账 57/57 是 `0216` 时代证据，不能替代 `0225` 的迁移恢复演练。
- 生产侧数字本轮全部 `unknown`（未触碰生产）。

## 5. 初始缺口（T01 盘点结论）

| 缺口 | 对应 | 处理 |
|---|---|---|
| 四组 A/B/C/D 环境指纹与隔离守卫（共用库/集合拒绝、独立环境标识） | Δ / T02 / C01 / C09 | **本包新增** `scripts/ci/b03_experiment_guard.py` + 单测（RED→GREEN） |
| 跨域同名用例（同标题跨维度/近似 ID 不误删） | T04 / C03 | **本包补入** `test_b03_wiki_vector_delete.py::test_int08_cross_domain_same_name_only_target_removed` |
| 200 页真实向量残留断言 | T04 / C03 | **本包补强** MV02[200]（真实 refresh 后断言目标 page_id 零残留） |
| 四组全分片交错三轮（ABCD/DCBA/BADC） | T05 / C04 | **阻塞**（无四组隔离服务与 CI 权限）→ 运行手册 + 守卫 + 记录表 |
| 冻结候选同 SHA 连续三轮完整 CI | T06 / C05 | **阻塞**（无远程 CI 触发权限/runner 控制）→ 手册 + 记录模板 |
| 迁移 0225 恢复后对账（元数据/索引/授权） | T07 / C06 | **阻塞**（需独立恢复实例/授权窗口与 D 线配合）→ 阻塞登记 |
