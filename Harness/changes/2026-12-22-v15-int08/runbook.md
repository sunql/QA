# INT-08 · 四组对照与冻结三轮运行手册（可直接执行）

> 约束：不改 CI 分片算法/超时/门槛；不改 `baseline.csv`；不碰生产；不使用共享/生产 Milvus 库。
> 所有组必须保持 `WIKI_VECTOR_SYNC_ENABLED=true`。所有 pytest 在本机通过
> `python3 /tmp/qa_pytest_lock.py` 串行执行。

## 0. 公共准备（仓库根目录执行）

```bash
set -euo pipefail
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v15-b
export PATH="$PWD/backend/.venv/bin:$PATH"
# 隔离服务就绪（本机已核验值，其他机器按实际替换 host/port/库名）
# PG: 5434+ 每队列独占 qa_metadata_test_<env>_<group>
# Neo4j: 17688+ / bolt://localhost:<port>（禁止 7687）
# Milvus: http://127.0.0.1:<独占端口>，逻辑库 qa_<env>_<group>（禁止 default）
python3 scripts/ci/b03_experiment_guard.py restore-check --json
```

## 1. 环境清单（四组必须互不共享库/集合/服务）

| 组 | PG（示例端口/库） | Neo4j | Milvus（端口/逻辑库） | 开关 |
|---|---|---|---|---|
| A | `127.0.0.1:5437 / qa_metadata_test_v151b_a` | `bolt://localhost:17688` | `127.0.0.1:19531 / qa_v151b_a` | `full` / `false` |
| B | `127.0.0.1:5438 / qa_metadata_test_v151b_b` | `bolt://localhost:17689` | `127.0.0.1:19532 / qa_v151b_b` | `selective` / `false` |
| C | `127.0.0.1:5439 / qa_metadata_test_v151b_c` | `bolt://localhost:17690` | `127.0.0.1:19533 / qa_v151b_c` | `full` / `true` |
| D | `127.0.0.1:5440 / qa_metadata_test_v151b_d` | `bolt://localhost:17691` | `127.0.0.1:19534 / qa_v151b_d` | `selective` / `true` |

> 若 Milvus 端口不是 19531（或 CI 的 19530/19531），显式设置
> `B03_ALLOWED_MILVUS_PORTS=19531,19532,19533,19534`。
> 若四组无法各起独立服务，**停止全分片四组矩阵**，按「资源不足」登记阻塞；不得用共享库/集合冒充。
> 依赖/镜像固定：导出 `B03_DEPENDENCY_LOCK_SHA256=<backend/uv.lock sha256>` 与
> `B03_IMAGE_DIGEST=<候选镜像 digest>`，四组/三轮必须一致。

## 2. 单组守卫与环境快照（C01 / C09）

```bash
GROUP=A
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@127.0.0.1:5437/qa_metadata_test_v151b_a"
export TEST_NEO4J_URI="bolt://localhost:17688"
export MILVUS_URI="http://127.0.0.1:19531"
export MILVUS_TEST_DB_NAME="qa_v151b_a"
export QA_TEST_PG_RESET=full
export WIKI_BATCH_VECTOR_DELETE_ENABLED=false
export WIKI_VECTOR_SYNC_ENABLED=true
mkdir -p /tmp/b03-int08/groups
python3 scripts/ci/b03_experiment_guard.py group --group "$GROUP" --json \
  > "/tmp/b03-int08/groups/$GROUP.json"
# 对 B/C/D 重复（端口/库名/开关按第 1 节替换），然后校验四组矩阵：
python3 scripts/ci/b03_experiment_guard.py matrix --groups-dir /tmp/b03-int08/groups --json
```

拒绝场景（应退出码 2 并输出 `拒绝：...`）：

- 任两组共用 PG 库或 PG 服务、Milvus 逻辑库/服务、Neo4j 服务；
- 组开关不符合 A/B/C/D 矩阵、`WIKI_VECTOR_SYNC_ENABLED != true`、未知 `QA_TEST_PG_RESET`；
- 四组 `runtimeFingerprint`/镜像 digest 不一致；
- 目标不是 `qa_metadata_test*`、非回环主机、Milvus `default` 库或非独占端口、Neo4j `7687`。

## 3. 小样三对（先跑，先定罪再跑量）

```bash
# 3.1 A/B：PG 清理小样（真实 PG，full vs selective 交替 5 轮，稀疏 1 行）
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@127.0.0.1:5437/qa_metadata_test_v151b_a"
backend/.venv/bin/python Harness/changes/2026-12-22-v15-int08/tools/measure_pg_reset.py

# 3.2 A/B：PG 夹具回归（独占测试库 + 锁）
#     A: QA_TEST_PG_RESET=full；B: QA_TEST_PG_RESET=selective
cd backend
QA_TEST_PG_RESET=full python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  -q -p no:randomly app/tests/integration/test_b03_pg_reset.py --durations=30
QA_TEST_PG_RESET=selective python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  -q -p no:randomly app/tests/integration/test_b03_pg_reset.py --durations=30
cd ..

# 3.3 A/C：Wiki 200 页命中 / 空命中 / 跨域同名（真实 Milvus，保持向量同步开）
#     用单组驱动脚本落盘原始证据（会自动过守卫、写 env.json/files/phases/operations）
B03_PYTEST_LOCK=1 Harness/changes/2026-12-22-v15-int08/tools/run_b03_group.sh \
  C /tmp/b03-int08/sample-C-wiki \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv01_empty_list_422_and_zero_vector_calls \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv01_all_missing_does_not_create_collection \
  'app/tests/integration/test_b03_wiki_vector_delete.py::test_mv02_actual_hit_chunking_and_flush_counts[200]' \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv04_multi_chunk_scope_and_inbound_relations_untouched \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_int08_cross_domain_same_name_only_target_removed \
  app/tests/integration/test_b03_wiki_vector_delete.py::test_mv08_real_milvus_sample_timing

# 3.4 A/D：组合小样（同一批页依次跑 A 组与 D 组，核对 200 页 delete/flush、残留、旁路误删）
```

判停条件：出现污染、误删、授权差异、异常未捕获 ⇒ 停该路径、保留原始证据、不启用对应默认值。

## 4. 四组全分片交错三轮（C04）

按现有 CI 算法生成清单（**只读调用，不改 ci.yml**）：

```bash
cd backend
find app/tests/integration -name 'test_*.py' -print0 | sort -z > /tmp/b03-int08/all-files.nul
mapfile -d '' -t ALL < /tmp/b03-int08/all-files.nul
# 第 <SHARD> 片（0..3）：
shard_tests=()
for ((i=SHARD; i<${#ALL[@]}; i+=4)); do shard_tests+=("${ALL[$i]}"); done
printf '%s\n' "${shard_tests[@]}" > /tmp/b03-int08/shard-SHARD-files.txt
sha256sum /tmp/b03-int08/shard-SHARD-files.txt
```

对顺序 `ABCD`、`DCBA`、`BADC` 的三轮，每轮每组每片调用：

```bash
# 先导出该组 env（第 2 节），再：
OUT="/tmp/b03-int08/full/round<1|2|3>/<group>/shard<0..3>"
B03_PYTEST_LOCK=1 Harness/changes/2026-12-22-v15-int08/tools/run_b03_group.sh \
  "$GROUP" "$OUT" "${shard_tests[@]}"
# 结束后把每组 env.json 汇聚并校验：
python3 scripts/ci/b03_experiment_guard.py matrix --groups-dir <四组env目录> --json
```

每轮每组每片记录到 `runs.csv`（列定义见 `runs_template.csv`，**每行 = 一个分片**）：
`group,round,sha,run_id,attempt,shard_index,manifest_sha256,mode_pg,mode_wiki,job_s,pytest_s,setup_s,call_s,teardown_s,pg_reset_s,pg_probe_s,pg_lock_s,pg_full_fallback_count,wiki200_delete_count,wiki200_flush_count,wiki200_flush_s,wiki200_request_s,wiki200_visibility_s,passed,failed,skipped,xfail,exit_code,complete,artifact_sha256,evidence_path,notes`

汇总（输入/输出目录分离）：

```bash
python3 scripts/ci/summarize_integration.py /tmp/b03-int08/full/round1 --out /tmp/b03-int08/report/round1
```

判定（仅四组 12 份齐全且互补本时才计算）：累计执行器收益 = `1 - median(候选每轮累计秒数) / median(参照每轮累计秒数)`；
最慢片取每轮 max 后中位数；PG 目标累计降幅 ≥15% 且最慢片中位不增；Wiki 200 页 1 delete+1 flush、残留/误删=0、请求中位下降；
计时开销 ≤3%；偏斜 = `max(t)/mean(t) - 1`。资源不足时只交付已完成的组并明示缺组。

## 5. 冻结候选连续三轮完整 CI（C05）

冻结候选后（SHA、依赖、镜像、清单不变）在同一工作流连续跑三轮，**不得跨 SHA 拼轮**。
每轮记录一份 `rounds.json`：

```json
{"rounds":[
  {"round":1,"sha":"<sha>","runtimeFingerprint":"<deps>","manifestSha256":"<sha256>","switchFingerprint":"<sw>","imageDigest":"<sha256:...>","complete":true,"exitCode":0,"failed":0,"skipped":0},
  {"round":2,"sha":"<sha>","runtimeFingerprint":"<deps>","manifestSha256":"<sha256>","switchFingerprint":"<sw>","imageDigest":"<sha256:...>","complete":true,"exitCode":0,"failed":0,"skipped":0},
  {"round":3,"sha":"<sha>","runtimeFingerprint":"<deps>","manifestSha256":"<sha256>","switchFingerprint":"<sw>","imageDigest":"<sha256:...>","complete":true,"exitCode":0,"failed":0,"skipped":0}
]}
```

```bash
python3 scripts/ci/b03_experiment_guard.py rounds --manifest /tmp/b03-int08/rounds.json --json
```

同时核对：核心测试集（`.github/scripts/check_core_test_set.py`）、失败集合差异、skip/xfail、取消/未完成标记、
独立 merge-gate 结论、仓库覆盖率 ≥80%。失败与跳过必须保留，不写 0。

## 6. 恢复与对账（C06 / C07 / C08）

```bash
unset QA_TEST_PG_RESET WIKI_BATCH_VECTOR_DELETE_ENABLED
export WIKI_VECTOR_SYNC_ENABLED=true
python3 scripts/ci/b03_experiment_guard.py restore-check --json
# 真实清理恢复 + 关键正反例：
cd backend
QA_TEST_PG_RESET=full python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_b03_pg_reset.py app/tests/integration/test_b03_wiki_vector_delete.py
# 历史向量残留只读对账（不自动删除、不回放原批删请求）：
DATABASE_URL="$TEST_DATABASE_URL" MILVUS_URI="$MILVUS_URI" MILVUS_DB_NAME="$MILVUS_TEST_DB_NAME" \
  .venv/bin/python scripts/audit_wiki_vector_orphans.py --json
```

迁移 0225 恢复演练（独立可销毁恢复库/独立窗口；需 D 线与发布负责人配合）：
用 `scripts/backup_pg.sh` 源库备份 → 恢复库导入 → `alembic current` 核对 `0225` →
对账元数据（关键表计数/迁移头）、索引（`wiki_page_embeddings`/`document_embeddings` 可检索）、
授权（旧权限不得重新授予；撤权记录仍在）→ 只读孤儿对账；证据归档后由 D 引用。
