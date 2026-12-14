# P0-06 第一批（V1.2）— verification.md

## 0. 环境

| 项 | 值 |
|---|---|
| 测试库（本批专用） | `postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p006`（可销毁；空库 `alembic upgrade head` → `0210`） |
| 为什么另建 | 共享库 `qa_metadata_test` 已被另一分支升到 `0212`，本分支（main 基线，头为 0210）不认 0212 ⇒ 用专用库 |
| Neo4j | `bolt://localhost:7688` |
| 同库串行 | 是 |

## 1. 验收矩阵（任务书 §4）

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P0-06.C01 | 核心用例出现一项失败 | 核心检查非零 | ✅ 复验：`test_ci_check_core_test_set_absolute.py::test_real_absolute_verdict_is_red_when_core_fails`（本地 passed）；`test_ci_merge_gate_workflow.py::test_merge_gate_never_passes_allow_ci_changes` 等 |
| P0-06.C02 | 分片取消或收集为零 | 结果不可用，不计绿 | ✅ 复验：`test_ci_failure_set.py::test_assessJob_treats_cancelled_as_unusable` / `test_assessJob_treats_skipped_as_unusable` / `test_assessJob_treats_missing_marker_as_unusable` / `test_verdict_is_blocked_when_any_job_is_unusable` |
| P0-06.C03 | 测试密钥无效 | 保留配置错误负例 | ✅ 事实核实：`.github/ci-known-flaky-tests.json` = `{"entries": []}`（零豁免）；#602 9/9 job success。无需改代码（T03） |
| P0-06.C04 | 无真实 MinIO | 依赖缺失，不得静默跳过 | ⏳ 待 T04 核对 |
| P0-06.C05 | 升级前后 | 单头、保留存量数据、差异有处置 | 🟡 部分：单头 `0210` + 空库升级 exit 0；脱敏旧库升级/行数差异待 T05 |
| P0-06.X01 | CI 总结成功但独立检查失败 | 保留两个结论及作业 ID，不能自动签署 | ✅ 已记录：`#602`（run `49265834633`）9/9 job success + job `151603626245`（`merge-gate / failure-set-diff`）failure — 两个结论并存，见 `gate-diff.md` |
| P0-06.X02 | 仅更换测试集合或修改提交 | 原轮次不并入新基线 | ✅ 按任务书口径：旧 T07 三轮（`49217254558` @ `be7a2247`）**不并入**新基线；本批 `baseline.csv` 只锁当前 `898105f4` 的集合 |

## 2. 本批跑过的命令

```bash
# 1) T06 本地负例（CI 闸门单测）—— 本批专用库
cd backend
TEST_DATABASE_URL=postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test_p006 \
TEST_NEO4J_URI=bolt://localhost:7688 \
uv run pytest app/tests/unit/test_ci_check_core_test_set_absolute.py \
              app/tests/unit/test_ci_merge_gate_workflow.py \
              app/tests/unit/test_ci_failure_set.py -q -p no:randomly
# → 96 passed in 60.46s

# 2) T01：coreIntegrationTests 41 套的收集节点
TEST_DATABASE_URL=.../qa_metadata_test_p006 \
uv run python -m pytest --collect-only -q $(python3 -c \
  "import json; print(' '.join(json.load(open('../.github/ci-core-test-set.json'))['coreIntegrationTests']))")
# → 482 tests collected

# 3) T01：unit 分片映射（实际 ci_shard 哈希）
for s in 0 1 2 3; do
  uv run python -m app.utils.ci_shard --root app/tests/unit --shards 4 --shard $s | wc -l
done
# → shard 0:132, 1:159, 2:154, 3:159（合计 604）

# 4) 迁移单头
DATABASE_URL=.../qa_metadata_test_p006 uv run alembic heads   # → 0210 (head)
```

## 3. #602 的原始证据摘录

- run `49265834633`（push，head `d4dfb459`）：9 个 job 全 `success`；日志里的 `*_SHARD_DONE ... status=0` 标记 8 个都在；各分片规模/pytest 汇总见 `baseline.md` §2。
- check-run `151603626245`：`merge-gate / failure-set-diff` → `conclusion=failure`，title「退出码 6 ⇒ 不可通过…」，summary 结论 `CI_SURFACE_CHANGED`、净新增 0 / 净丢失 0、核心集合检查 OK。
- `GET /actions/jobs/151603626245/logs` → 404（缺日志 ⇒ 待核，不改变 Check Run summary 已给出的结论）。

## 4. 未测 / 阻塞

- T02 / T04 / T05 剩余项、T07 / T08：见 `tasks.md`。
- #602 的 gate job 日志 404 ⇒ 仅 Check Run summary 证据（已记录待核）。
