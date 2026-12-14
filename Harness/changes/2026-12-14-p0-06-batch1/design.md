# P0-06 第一批（V1.2）— design.md

## 1. 本批改动归属

| 项 | 说明 |
|---|---|
| 代码改动 | **无**（无需新增/修改生产代码或 CI 配置）。本批是「核对 + 归档 + 负例复验」 |
| 新增文件 | 仅 `Harness/changes/2026-12-14-p0-06-batch1/` 下的证据文档与 `baseline.csv` |
| 复用 | `.github/scripts/check_core_test_set.py`、`.github/ci-core-test-set.json`、`.github/workflows/ci.yml`、`.github/workflows/merge-gate.yml`、`backend/app/utils/ci_shard.py` / `ci_failure_set.py` / `ci_judge.py` 均为既有实现，直接复用 |
| 迁移 | 无（本批不涉及数据库变更） |
| 兼容性 | 无变化（只读核对 + 归档） |

## 2. 关键事实（唯一归属，避免重复）

- **CI 清单与三轮原始记录唯一维护方 = P0-06**（任务书 §5）；本批的 `baseline.csv` 是「锁定测试集合」的当前快照。
- **`coreIntegrationTests` 的 41 套**（`.github/ci-core-test-set.json`）为唯一权威列表；本批只核对未修改（改动该文件需 CODEOWNER 复核）。
- 分片规则（实际工作流）：
  - unit = `ci_shard` 路径稳定哈希；
  - integration = 排序后下标 mod 4。
  - 二者不同 ⇒ T01 的「所属分片」必须按**实际**工作流取（本批已核对，并纠正了用 ci_shard 算 integration 的错误假设）。

## 3. T01 产出结构

`baseline.csv` 列：

```
kind,job,shard,node,depends_on,timeout_min,baseline_status,notes
```

- `kind`：`job`（9 行）/ `core-suite`（41 行）/ `core-node`（482 行）/ `unit-file`（604 行）
- `shard`：unit/integration 分片号；frontend 为 `-`
- 通过判据：只有 `success`（+ 完成标记 `status=0`）算通过；**取消 / 收集 0 / 缺结束标记** 在 `ci_failure_set.assessJob` 里一律判 `UNUSABLE`（不计通过）

## 4. T06 判定说明

- 闸门协议：`.github/workflows/merge-gate.yml` 由 `workflow_run` 触发；工具退出码：`0` 可合 / `1` 净新增 / `2` UNUSABLE / `5` NEEDS_REVIEW / `6` CI_SURFACE_CHANGED。
- #602 的 Check Run `output.summary` 给出结论与原因（「两次 run 跑的 CI 相关面不同……对差不成立」）——**配置变更类**；失败集合对差（净新增 0 / 净丢失 0）本身成立，但被 CI 面差异否决可比性。
- 「缺日志」：job logs API 404 ⇒ 记为待核；但 Check Run summary 可读 ⇒ 结论可定（不是「无日志则无结论」）。
- 本地负例：`test_ci_check_core_test_set_absolute.py` / `test_ci_merge_gate_workflow.py` / `test_ci_failure_set.py` 共 96 passed，其中 `test_real_absolute_verdict_is_red_when_core_fails` 证明「核心失败 ⇒ 非零阻断」。

## 5. 无回归风险

- 没有改动任何 `backend/` 或 `.github/` 文件 ⇒ 不改变 CI 相关面、不需要 CODEOWNER 仲裁。
