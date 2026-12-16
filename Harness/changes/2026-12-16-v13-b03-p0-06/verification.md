# B03 · P0-06 发布基线与真实恢复 —— 验证记录（V1.3）

包号 **B03** ｜ 分支 `feat/v13-b03-p0-06` ｜ 基点 `origin/main` = `993e7718`
本包提交：`fd6a8858`（B03.01/B03.02 代码）· `0a313431`（B03.03 代码）· 归档提交（本文档所在）

## 0. 环境与隔离（去敏）

| 项 | 值 |
|---|---|
| 工作区 | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v13-b03` |
| 分支 / 基点 | `feat/v13-b03-p0-06` ← `origin/main` `993e7718` |
| 测试库（源） | `qa_metadata_test_v13b03`（localhost:5433，可销毁）；`alembic upgrade head` ⇒ **`0216`（head）** |
| 恢复库（目标） | `qa_metadata_test_v13b03_restore`（本包新建；脚本每次 `DROP … WITH (FORCE)` 后重建） |
| PostgreSQL | `localhost:5433`（`qa_user`，口令来自主检出 `backend/.env`，不入库） |
| Neo4j | `bolt://localhost:7688`（**不碰** 7687） |
| Milvus | `http://localhost:19530`，库 **`qa_v13b03`**（本包新建；**不 drop** `default`） |
| MinIO | `localhost:9000`（`qa-objects` 容器，真实对象存储） |
| pytest 串行锁 | `python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …`（全程使用，无无锁直跑） |
| 业务源 / 生产 | **只读**；未部署生产；未外发业务内容；**未开 PR、未 push** |

## 1. 验收矩阵逐项（§4 原文编号）

> 判定口径：**PASS** = 本轮有可复跑证据；**复用** = 沿用既有证据且本轮复跑过；**待跑** = 前提未满足（见 §5）。

### P0-06.C01 ｜ 核心用例出现一项失败 ⇒ 核心检查非零

- **判定**：PASS（复用 + 本轮复跑）
- **实测**：`backend/app/tests/unit/test_ci_check_core_test_set_absolute.py` 与 `test_ci_failure_set.py`、`test_ci_merge_gate_workflow.py` 本轮 **122 passed / 19 skipped**（skipped 全部是 `test_ci_integration_step.py` 的 bash≥4.4 行为部分，macOS 自带 bash 3.2 ⇒ 本机跳过，CI 必跑）。
  - 核心 job 失败 ⇒ 非零：`test_core_job_failures_are_all_counted`、`test_real_absolute_verdict_is_red_when_core_fails`
  - 核心 job 未跑完 ⇒ 不可判：`test_verdict_is_blocked_when_marker_missing`
- **真实 run 佐证**：`49828383342`（main push @ `8234970b`）上 `check_core_test_set.py` 退出码 **0（OK）**，报告见 `evidence/core-check-run-49828383342.txt`。
- **证据**：`evidence/pytest-b03-suite.log`、`evidence/core-check-run-49828383342.txt`

### P0-06.C02 ｜ 分片取消或收集为零 ⇒ 结果不可用，不计绿

- **判定**：PASS（复用 + 本轮复跑）
- **实测**：`test_ci_failure_set.py` 的 `test_assessJob_treats_cancelled_as_unusable` / `_missing_marker_` / `_skipped_` / `_signal_killed_status_` 与 `test_verdict_is_blocked_when_any_job_is_unusable` 本轮全绿 ⇒ **取消 / 缺标记 / 收集 0 一律 UNUSABLE**，不计入绿。
- **补强（本包）**：`scripts/three_round_regression.sh` 现在**以 attempt 计数真的涨了**才算「复跑已触发」，并有空状态重试 ⇒ 不会把「没跑起来」记成一轮。守卫：`backend/app/tests/unit/test_three_round_regression_script.py`（4 passed）。
- **证据**：`evidence/pytest-b03-suite.log`

### P0-06.C03 ｜ 测试密钥无效 ⇒ 保留配置错误负例

- **判定**：PASS（复用；本包**未新增**负例，也**未新增**白名单条目）
- **既有机制**：`backend/app/tests/conftest.py:48-57` **无条件覆盖** `SECRET_KEY`（Fernet 临时密钥）⇒ CI/本地预设的无效密钥不会污染测试；白名单 `.github/ci-known-flaky-tests.json` **本包零改动**。
- **本轮实测**：B03 套件 159 passed、无红；`git diff d4dfb459..HEAD -- .github/ci-known-flaky-tests.json` ⇒ **无变化**（不会用白名单掩盖真实红）。
- **证据**：`evidence/pytest-b03-suite.log`

### P0-06.C04 ｜ 无真实 MinIO ⇒ 依赖缺失，不得静默跳过

- **判定**：PASS（复用）
- **既有机制**：CI 在 integration 作业里显式给 `MINIO_ENDPOINT`（`ci.yml:257-260`），缺 `MINIO_ENDPOINT` 时 `object_storage._getClient` 抛 `ObjectStorageError`（不静默跳过）。
- **本轮环境**：本机 `qa-objects` 容器在跑（真实 MinIO，`localhost:9000`）⇒ 本轮**未走**该负例分支（记为「环境具备，未复现负例」；负例机制沿用既有证据）。
- **证据**：`ci.yml:243-262`、既有 `Harness/changes/2026-12-11-p006-test-baseline/failures.md`

### P0-06.C05 ｜ 升级前后 ⇒ 单头、保留存量数据、差异有处置

- **判定**：PASS（本轮实测）
- **单头**：`alembic upgrade head` → **`0216`**（head）；`alembic heads` ⇒ `0216 (head)`（唯一头，无多头）。
- **保留存量数据**：恢复库与源库 **40 张表行数一致** + **12 张表内容校验和一致**（`restore-check.csv`）。
- **差异有处置**：`alembic check` 退出码 **255**（既有 ORM↔DDL 漂移）⇒ **记录不修**（见 §3），符合「禁止顺手改历史迁移」。
- **证据**：`restore-check.csv`、`evidence/restore-run.log`、`evidence/alembic-check-drift.log`

### P0-06.X01 ｜ CI 总结成功但独立检查失败 ⇒ 保留两个结论及作业 ID，不能自动签署

- **判定**：PASS（本轮实测取证）
- **实测**：run `49828383342`（main push @ `8234970b`）
  - CI 侧：9 个作业 **9/9 success**（`evidence/ci-run-49828383342-jobs.json`）
  - 独立检查侧：`merge-gate / failure-set-diff` **conclusion=failure**，**作业 ID `153614372484`**，`evidence/merge-gate-checkrun-153614372484.json`
    - 闸门摘要：「基线 run `49807469221`（head `12699c55`）失败 1 条 / 本 run 失败 0 条 ⇒ **净新增 0 条 / 净丢失 1 条**」⇒ 归因「须人工确认不是把失败藏起来了」
    - 独立核心集合检查同 run 内 **OK（退出码 0）**
  - ⇒ **两个结论并存记录**（CI 全绿 ≠ 独立门禁绿）；本包**不代签**、不自动裁决。
- **证据**：`evidence/ci-run-49828383342-jobs.json`、`evidence/merge-gate-checkrun-153614372484.json`

### P0-06.X02 ｜ 仅更换测试集合或修改提交 ⇒ 原轮次不并入新基线

- **判定**：PASS（本轮口径固化）
- **本轮实测**：核心集合从 41 → **51** 个套件（他线 2026-12-15 更新，**非本包**），节点 482 → **586**；本包按当前 HEAD **重新生成** `baseline.csv`（631 unit / 469 integration / 51 核心套件 / 586 核心节点）⇒ **旧轮次的失败集合未被并入新基线**。
- **口径固化**（B03.04/05 直接引用）：**变更 SHA ⇒ 重新冻结**；「只换测试集合」也**必须**重新冻结候选并重跑三轮；旧 run 只能作为**基线参照**，不得当作本轮结果（与 `Harness/changes/2026-12-16-p101-three-round-regression/` 的纪律一致：本包只作方法参考）。
- **证据**：`baseline.csv`、`gate-diff.md` §2

### P0-06.V13-01 ｜ 三轮同 SHA、核心失败 0 且无静默丢失，常规失败与独立门禁分别披露

- **判定**：⏸ **待跑（等最终 SHA）** —— 前提：D04 / D06 / A03 全部合入后**冻结的最终候选 SHA**。
- **已交付**：命令与判定口径见 **§5.1**（含守望脚本修复后的正确用法：**一次调用即产出三轮**）。
- **未执行原因**：提前在非冻结 SHA 上跑 ⇒ 结果作废（任务书 §3 B03.04 明确要求）。
- **本轮已做的前置**：守望脚本三轮覆盖缺陷已修 + 守卫已加（否则 B03.04 会因脚本只跑两轮而拿不到三轮）。

### P0-06.V13-02 ｜ 恢复库与备份校验一致，旧版迁移成功不能替代恢复

- **判定**：PASS（本轮实测）
- **实测**：`restore-check.csv` **57/57 PASS**
  - 迁移头：`V-01` 源 `0216` = 恢复 `0216`
  - 表计数：40 张表逐表一致（另 2 张本库不存在 ⇒ 标「表不存在，跳过」）
  - 内容校验和：12 张表（`document_index_run` / `document_version` / `semantic_release` / `session_query_state` / `ontology_class` / `organizations` / `session_ownership` / `session_message` / `evidence` / `claim_evidence` / `knowledge_claim` / `document_catalog`）一致
  - 发布指针 `P-01`、会话归属 `O-01`、证据链 `E-01`：**逐行**一致
  - 向量可检索性 `V-02`：`{"documentId": "B03-DOC-001", "writtenCount": 2, "retrieved": 2, "ok": true}`
- **「旧版迁移成功不能替代恢复」的证据**：本轮**没有**只跑迁移就算数——恢复走的是**真实 pg_dump 文件 → 重建库 → psql 恢复**，且用**四条负例**证明对账不是恒绿：
  - `NC-1` 会话归属被篡改 ⇒ 检出（退出码 1）
  - `NC-2` 证据被删除 ⇒ 检出（退出码 1）
  - `NC-3` 发布指针被清空 ⇒ 检出（退出码 1）
  - `NC-4` Milvus 向量被删除 ⇒ 检出（退出码 1）
- **证据**：`restore-check.csv`、`evidence/restore-run.log`、`evidence/negative-NC-{1..4}.{log,csv}`

## 2. B03.02 明细：超时止于单用例（新增可执行证据）

- **发现**：仓库此前**无任何**用例断言「挂死用例被杀后其余用例继续」（`grep -rn "timeout_method" backend/app/` 只命中 `backend/pyproject.toml` 自身；`backend/app/tests/` 下无 `test_pytest_timeout*.py`）⇒ 只有叙述性证据。
- **补测**：`backend/app/tests/unit/test_pytest_timeout_behaviour.py`（3 passed）
  1. 静态：`backend/pyproject.toml` 必须是 `timeout_method = "signal"`（thread 会**杀掉整个 pytest 进程** ⇒ 剩余用例不跑 ⇒ 失败集合残缺）+ `timeout = 600`
  2. 行为：子进程 pytest 里一个用例 `time.sleep(30)` ⇒ 断言它**判失败**且带用例名（`Failed: Timeout (>3.0s) from pytest-timeout`）
  3. 行为：断言**后续用例照样执行**（`FOLLOWING_TEST_RAN` + `test_runs_after_the_hanging_one` 出现在结果里）
- **实测输出**：`1 failed, 1 passed in 3.04s`（挂死用例红、后续用例绿）⇒ 「超时止于单用例」成立。
- **与 Milvus 限流的关系**：2026-11-17 生产事故（flush 配额 0.1 qps + 写路径「删+插」两次 flush ⇒ 服务端**拒绝式**限流 ⇒ pymilvus 重试到 210s）曾把 CI integration 分片拖到撞 job 上限 ⇒ job `cancelled` ⇒ **失败集合为空** ⇒ merge-gate 得出「净新增 0」的**假结论**。本机的 `qa-milvus` 已挂 `user.yaml`（`flushRate.collection.max: 5`，**实测确认**），CI 侧另有「Verify Milvus flush quota」行为级验证步骤（`ci.yml:334-378`）。
- **证据**：`evidence/pytest-b03-suite.log`

## 3. 既有漂移记录（记录，不修）

`alembic check`（`qa_metadata_test_v13b03`，head `0216`）退出码 **255**，报告 12 项既有 ORM↔DDL 差异：

| 类型 | 次数 | 涉及对象（节选） |
|---|---:|---|
| `remove_table` | 2 | `procurement_object_reconciliation_journal` |
| `remove_fk` | 4 | `entity_mapping.entity_type` / `feature_definition.entity_type` 等 |
| `remove_constraint` / `add_index` | 2 / 2 | `procurement_chase_draft.chase_draft_id`（唯一约束 ↔ 唯一索引） |
| `modify_nullable` | 14 | `procurement_chase_decision` / `procurement_chase_draft` / `procurement_chase_line` 时间列 |
| `modify_comment` | 2 | `procurement_chase_line.is_dirty` |

⇒ **本包零模型 / 零迁移改动**，上述漂移与本包无关；按任务书「记录既有漂移，禁止顺手改历史迁移」**只记录不修**。
证据：`evidence/alembic-check-drift.log`。

## 4. 本轮命令与退出码（完整台账见 `runs.csv`）

| 命令 | 退出码 | 结果 |
|---|---:|---|
| `alembic upgrade head`（`qa_metadata_test_v13b03`） | 0 | head `0216` |
| `pytest app/tests/unit/test_pytest_timeout_behaviour.py` | 0 | 3 passed |
| `pytest app/tests/unit/test_three_round_regression_script.py` | 0 | 4 passed |
| `pytest app/tests/integration/test_ontology_api.py` | 0 | 56 passed |
| `pytest`（CI 闸门相关 3 文件 + 上面 2 个新文件 + ontology 集成文件） | 0 | **159 passed / 14 warnings** |
| `python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run 49828383342` | **0** | 结果 OK（51 核心套件齐全、9 作业全 success） |
| `bash scripts/verify_backup_restore.sh "$TEST_DATABASE_URL" qa_metadata_test_v13b03_restore <csv>` | **0** | 57/57 PASS |
| `bash tools/restore_negative_controls.sh` | **0**（4 条负例各以退出码 1 被检出） | 四条负例全部检出 |
| `alembic check` | **255** | 既有漂移（见 §3） |
| `git diff --check` | 0 | 无空白问题 |

## 5. B03.04 / B03.05：命令与判定口径（⏸ 待跑 —— 等最终候选 SHA）

### 5.1 B03.04 同 SHA 连续三轮

**前提（全部满足才可跑）**

1. D04 / D06 / A03 的 PR **全部合入** `main`；
2. 取合入后的 `main` 提交 SHA ⇒ **冻结为候选 SHA**（写进 `runs.csv` 与归档）；
3. 冻结后**不得**再改任何影响 CI 面的文件（`.github/**`、`backend/alembic/**`、CI 相关种子脚本）⇒ 否则**重新冻结**并重跑三轮（X02）。

**执行命令**

```bash
# 0) 环境（隔离库 + 隔离 Milvus 库 + Neo4j 测试实例）
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<PW>@localhost:5433/qa_metadata_test_v13b04"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_URI="http://localhost:19530"
export MILVUS_TEST_DB_NAME="qa_v13b04"

# 1) 候选 SHA 上触发一次 CI（push 事件），记下 run id
SHA=$(git rev-parse origin/main)
git -c http.proxy= push            # 由负责人统一推；本包不推
gh run list --repo sunql/QA --workflow=ci.yml --limit 1 --json databaseId,headSha

# 2) 三轮驱动（**一次调用即产出三轮**；本包已修好「只触发一次复跑」的缺陷）
bash scripts/three_round_regression.sh <RUN_ID> /tmp/v13b03-three-rounds
# 产物：/tmp/v13b03-three-rounds/attempt{1,2,3}.json
#       /tmp/v13b03-three-rounds/attempt{1,2,3}_jobs.json
#       /tmp/v13b03-three-rounds/attempt{1,2,3}_fails.txt
#       /tmp/v13b03-three-rounds/round{1,2,3}.json（兼容名）

# 3) 逐轮记录作业结论 + 失败用例
for a in 1 2 3; do
  echo "== attempt $a"; cat /tmp/v13b03-three-rounds/attempt${a}_fails.txt
done

# 4) 独立检查（每轮各跑一次，**不并入** CI 总结）
for a in 1 2 3; do
  python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run <RUN_ID>
done
```

**判定口径（逐轮记 `runs.csv`，一行一轮）**

| 判据 | 通过条件 | 不通过时 |
|---|---|---|
| 候选 SHA 一致 | 三轮的 `headSha` **完全相同**且等于冻结 SHA | 作废，重新冻结后重跑 |
| attempt 递增 | `attempt1 < attempt2 < attempt3`（**实际计数**，不是日志宣称） | 作废（脚本已守这条） |
| 9 个作业 | 前端 1 + unit 4 + integration 4 = **9/9 success** | 该轮失败集合不可用 |
| 完成标记 | 8 个后端分片日志都有 `*_SHARD_DONE shard=N status=0` | 判「不可用」⇒ 不计绿 |
| 核心失败数 | **0**（`check_core_test_set.py` 退出码 0） | 红 |
| 静默丢失 | 逐轮作业清单与 `baseline.csv` 的 9 个作业**一致**；核心套件文件 **0 缺失** | 红 |
| 失败披露 | **常规 CI 失败**与**独立门禁（merge-gate）失败**分别列，**各自带作业 ID**；两者不互相替代、不自动签署 | 保留两个结论，交人工裁决 |
| 空状态 | 任何一次 `gh` 瞬时空输出**不得**判为失败 ⇒ 脚本重试（已由守卫覆盖） | — |

### 5.2 B03.05 独立检查与裁决

**前提**：B03.04 三轮跑完、且候选 SHA 未变。

```bash
# 保留原始日志（先拉，别只留 summary —— 闸门自身 job 的 logs 接口曾返回 404）
gh run view <RUN_ID> --repo sunql/QA --log-failed > /tmp/v13b03-three-rounds/round<N>_raw_failed.log
gh api repos/sunql/QA/check-runs/<GATE_JOB_ID> > /tmp/v13b03-three-rounds/gate-checkrun.json
gh run view <RUN_ID> --repo sunql/QA --json jobs > /tmp/v13b03-three-rounds/round<N>_jobs.json
python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run <RUN_ID> \
  > /tmp/v13b03-three-rounds/round<N>_core_check.txt; echo "exit=$?"
```

**判定口径**

| 判据 | 通过条件 |
|---|---|
| 原始日志留存 | 每轮保留 **失败日志原文 + 退出码 + 配置差异**（summary 不可替代日志） |
| 不移植旧裁决 | 裁决**只对本候选 SHA 有效**；`2026-12-16-p101-three-round-regression/`（main `f46761a1`）与 `2026-12-16-three-round-regression/`（run `49750991830`）的裁决**不得移植**到本候选 |
| 退出码分类 | `0` 通过；`1` 常规失败/不可用；`2` 参数或拉取失败（fail-closed）；`5` 净丢失；`6` CI 相关面变更 ⇒ 逐条**人工裁决并留痕**，不自动签署 |
| 变更重新冻结 | 裁决期间若候选 SHA 或 CI 相关面变更 ⇒ **作废本轮**，改 §5.1 重新冻结重跑 |
| 交付 | 三个结论并存：① CI 作业结论（逐轮 9 作业）；② 常规失败用例清单；③ 独立门禁结论 + 作业 ID |

## 6. 复跑命令（接收包可直接重跑）

```bash
# 环境
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<PW>@localhost:5433/qa_metadata_test_v13b03"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688"
export MILVUS_TEST_DB_NAME="qa_v13b03"
export MINIO_ENDPOINT=localhost:9000

cd <worktree>/backend && uv sync --frozen --extra dev

# B03.01 / B03.02
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_pytest_timeout_behaviour.py \
  app/tests/unit/test_three_round_regression_script.py \
  app/tests/integration/test_ontology_api.py -q -p no:randomly

# B03.03
cd <worktree>
backend/.venv/bin/python Harness/changes/2026-12-16-v13-b03-p0-06/tools/seed_restore_fixture.py
bash scripts/verify_backup_restore.sh "$TEST_DATABASE_URL" qa_metadata_test_v13b03_restore \
  Harness/changes/2026-12-16-v13-b03-p0-06/restore-check.csv
QAPW='<PW>' bash Harness/changes/2026-12-16-v13-b03-p0-06/tools/restore_negative_controls.sh
```
