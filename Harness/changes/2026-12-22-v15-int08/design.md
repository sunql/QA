# INT-08 · B03-QA 性能归因与发布恢复 · design

## 1. T01 差异表（B03-PG / B03-MV / B05 分析器）

| 项 | B03-PG 清理 | B03-MV 批量向量删除 | B05 三轮分析器 |
|---|---|---|---|
| 入口 | `backend/app/tests/_pg_support.py::_truncateAll` → `_pg_reset.executeReset` | `POST /api/v1/wiki/pages/batch-delete` → `wiki_page_service.deletePages` → `_deleteVectorsBestEffort` → `WikiVectorService.deletePagesVectors` → `asyncio.to_thread(milvus.deleteWikiPagesChunks)` | `scripts/ci/analyze_three_rounds.py`（`ci_perf_rounds.py` / `ci_perf_report.py`） |
| 调用链 | `pgApiClient` / `integration.conftest::client` / `dbSession` 每测试清理 | PG `DELETE` + 逐实体审计 + 一次 `commit` 成功后 → 保序去重 `hit`；0 命中零调用，1 命中走原路径；总开关优先 | `--rounds <归档目录>` 读取 `round<N>_jobs.json` + 可选采集产物 → 偏斜/调用总量/分片模拟 |
| 数据读写 | 读 catalog/EXISTS/序列，写 `TRUNCATE … RESTART IDENTITY CASCADE`；保护 `alembic_version` | 写 Milvus `wiki_page_embeddings`：`page_id in [...]` 精确 delete，单请求最多一次 `flush(timeout)`；不写 PG 业务语义（审计语义不变） | 只读节点/产物，不连 DB/Milvus |
| 权限 | 测试进程；库名 `qa_metadata_test*` + 回环主机双白名单；无法证明安全回退 `full` | 保持现有 Wiki 路由鉴权/审计；向量删除 best-effort，失败不改 HTTP 成功/回滚已提交审计；M3.3 检索保护 fail-closed | 只读本地文件/可选 `gh`（本包不调用远程） |
| 开关 | `QA_TEST_PG_RESET`（默认 `full`）；`QA_TEST_PG_RESET_LOCK_TIMEOUT_MS` | `WIKI_BATCH_VECTOR_DELETE_ENABLED`（默认 `false`）；`WIKI_VECTOR_SYNC_ENABLED`（默认 `true`，总开关优先） | 仅 CLI 参数 |
| 测试 | `test_b03_pg_reset.py`（PG01–PG08，49 用例，真实 PG+HTTP） | `test_b03_wiki_vector_delete.py`（MV01–MV08 + M3.3 检索保护，真实 PG+HTTP+真实 Milvus） | `test_v14_b05_three_rounds.py`（合成产物，17 组行为守卫） |
| 既有证据 | `2026-12-18-v14-b03-pg/`（49 passed；371→119ms@151表） | `2026-12-18-v14-b03-mv/`（95 passed；200页 163.71s→<2.97s） | `2026-12-17-v13-three-round-g1/`（旧 SHA，仅诊断） |
| 本次处置 | 复用实现 + 补四组守卫/小样实测 | 复用实现 + 补跨域同名与 200 页残留断言 + 小样实测 | 复用（不改分析口径） |

**开关名核对结论**：#282 建议名与代码一致（`QA_TEST_PG_RESET`、`WIKI_BATCH_VECTOR_DELETE_ENABLED`）；实际优先级为
`WIKI_VECTOR_SYNC_ENABLED`（总开关）> `WIKI_BATCH_VECTOR_DELETE_ENABLED`（子开关）。`QA_TEST_PG_RESET` 未知值在运行时告警回退 `full`，
但**实验守卫对未知值严格拒绝**（避免组标签与真实模式不一致）。

**#279 兼容范围复核**：`pymilvus 3.0.1 → 2.4.15` 仅客户端依赖对齐；`milvus_client._connect` 仍按 `MILVUS_DB_NAME` 维度重连；
B03-MV 的 `Collection.delete/flush/query`（含 `consistency_level="Strong"`）在 2.4.15 下可用（本轮真实 Milvus 小样复验）；
`audit_wiki_vector_orphans.py` 的 `audit_log.created_at` 列名修正与只读分类逻辑保持；`scripts/sync_ontology_vectors.py` 与本包无调用关系。

## 2. 四组对照设计（INT-08.C01–C04 / C09）

### 2.1 分组与批准变量

| 组 | `QA_TEST_PG_RESET` | `WIKI_BATCH_VECTOR_DELETE_ENABLED` | `WIKI_VECTOR_SYNC_ENABLED` | 用途 |
|---|---|---|---|---|
| A | `full` | `false` | 必须 `true` | 原始对照 |
| B | `selective` | `false` | 必须 `true` | 单看 PG |
| C | `full` | `true` | 必须 `true` | 单看 Milvus/Wiki |
| D | `selective` | `true` | 必须 `true` | 组合与交互 |

### 2.2 新增环境守卫（`scripts/ci/b03_experiment_guard.py`）

- 纯标准库 CLI；`group --group <A|B|C|D> --json` 校验当前进程环境：
  - 开关必须匹配组矩阵；`WIKI_VECTOR_SYNC_ENABLED` 必须为 true；
  - PG：`TEST_DATABASE_URL` 必须是 `qa_metadata_test*` + 回环（除非 `QA_TEST_DB_ALLOW_REMOTE=1`）；
  - Milvus：必须有非 `default` 的 `MILVUS_TEST_DB_NAME`（若显式给了 `MILVUS_DB_NAME` 必须一致）；URI 回环 + 独占端口
    （本地默认仅 `19531`，CI `CI=true` 允许 `19530/19531`，可用 `B03_ALLOWED_MILVUS_PORTS` 显式覆盖）；
  - Neo4j：`TEST_NEO4J_URI` 必填且禁止默认 `7687`；
  - 输出**脱敏** `ResolvedEnv`：含 `pgIdentity`/`pgService`、`milvusIdentity`/`milvusService`、`neo4jIdentity`、
    `runtimeFingerprint`（Python/关键包版本 + 可选锁摘要）、`switchFingerprint`、`imageDigest`（可选 `B03_IMAGE_DIGEST`）、
    `environmentId`（组前缀 + sha256 前 12 位），**不含账号/口令/连接串**。
- `matrix --groups-dir DIR` / `--manifest FILE`：要求 A/B/C/D 齐全且不重复；拒绝任两组共用
  PG 库/服务、Milvus 逻辑库(含集合服务)/服务、Neo4j 服务；要求四组 `runtimeFingerprint` 一致、镜像 digest 若固定则一致；
  输出四组独立环境标识（C01/C09）。
- `rounds --manifest FILE`：冻结三轮必须恰好 1/2/3 各一轮、`complete=true`；`sha`、`runtimeFingerprint`、
  `manifestSha256`、`switchFingerprint` 三轮一致；`imageDigest` 若出现则三处一致；**缺轮/重复/混版/未完成一律拒绝**，
  不拼历史数据；失败/跳过/退出码原样保留在报告中（`failuresPreserved=true`）。
- `restore-check`：当前环境有效默认必须为 `full` / `false` / `true`，否则退出码 2（C08）。
- 单测：`backend/app/tests/unit/test_v15_int08_experiment_guard.py`（覆盖 C01/C09/C08 与 CLI 退出码）。

### 2.3 运行顺序

1. **小样三对**（先做）：A/B（PG 清理）、A/C（Wiki 200 页/空命中/跨域同名）、A/D（组合）。
   任一出现污染、误删、权限差异或未捕获异常 ⇒ 停该路径并留原因。
2. **四组全分片交错三轮**：顺序 `ABCD`、`DCBA`、`BADC`；每组独立库/集合/服务；保持原 4 分片算法、排序、
   超时、失败返回、完成标记、覆盖率与独立门禁。每组每轮落 `run_<group>_<round>/`：
   `env.json`（`group --json`）、`files.txt`/`files.nul`（SHA256）、`phases.jsonl`/`operations.jsonl`/`session.json`、
   `pytest.log`、`junit.xml`、`exit-code.txt`，并按 `runs_template.csv` 填写 `runs.csv`。
3. **冻结候选三轮完整 CI**：候选 SHA 冻结后，同 SHA 连续三轮完整 CI；每轮记录 `sha`、依赖/镜像指纹、
   清单 SHA256、失败/跳过/取消/独立门禁；用 `rounds --manifest` 校验同版后才交给 INT-07/D。
4. **计时开销对照**：同一候选开关 `QA_PHASE_LOG` 开/关对照，中位数开销 ≤3%；诊断子步骤不叠加到外层总计。
5. **恢复与对账**：恢复 `full` + 子开关 `false` + 向量同步 `true`，重启测试进程，`restore-check` + 关键正反例复跑；
   历史向量残留另跑只读 `audit_wiki_vector_orphans.py`，不自动重删。

### 2.4 验收口径（不变）

- PG：累计执行器耗时下降 ≥15%，最慢片中位数不增加（本轮四组全分片未跑，只交小样与守卫）。
- Wiki：正常命中 200 页由 200 次 delete + 200 次 flush 降至 **1 delete + 1 flush**；请求耗时中位数下降；
  真实向量残留、旁路误删、跨用例污染均为 **0**。
- 计时开销 ≤3%；仓库覆盖率 ≥80%；未达标保持原默认（`full` / `false`）。

## 3. 测试改动（最小）

- 新增 `backend/app/tests/unit/test_v15_int08_experiment_guard.py`（纯守卫 + 默认值；不新增 integration 文件）。
- `backend/app/tests/integration/test_b03_wiki_vector_delete.py`：
  - MV02[200] 真实路径补真实 Milvus `refreshCollection` 后 `page_id` 残留为 0 断言；记录 `MV02_COUNTS`
    （delete/flush/请求耗时）供原始计时审计；
  - 新增 `test_int08_cross_domain_same_name_only_target_removed`：同标题跨维度（`PROCESS` vs `RULE`）与近似 ID
    的保留页仅目标被删，向量/审计/PG 行不变，目标真实残留为 0。
  - **未新增 integration 文件** ⇒ 四分片文件清单不变；但新增 1 个 integration 节点 + 1 个 unit 文件，
    CI 节点基线需在冻结前统一重算（详见 `verification.md` §重算声明）。
- 不改 `baseline.csv`、不改 CI 分片算法/超时/门槛。

## 4. 迁移与契约

- **零迁移**；当前 head `0225`。不改任何 API 契约、权限语义、审计格式、前端、`pending_delivery_query/sql`、
  `object_instance_query`。

## 5. 风险与回退

- 风险：四组全量/冻结三轮未执行 ⇒ 性能结论不可宣布达标；小样仅单机同库顺序执行，不代表隔离四组结果。
- 回退：见 `rollback.md`（恢复默认 + 重启测试进程 + 复跑关键正反例；不自动修复历史残留）。
