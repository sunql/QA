# B03 · CI 性能专项 —— rollback.md（回退）

包号 **B03**｜ 代码提交 `ed4d25cf`

## 1. 回退层次（从轻到重）

| 层次 | 手段 | 影响面 | 何时用 |
|---|---|---|---|
| **L0 关采集**（**首选**） | 不设 `QA_PHASE_LOG` / `QA_OPS_LOG` ⇒ 插件与计时层**完全 no-op** | **零**（不改任何判定） | 怀疑采集影响 CI 时；**不需要改代码** |
| **L1 卸插件** | 从 ci.yml 的 pytest 命令去掉 `-p ci_phase_times`（保留产物上传，空产物被 `if-no-files-found: ignore` 忽略） | 只丢采集数据 | 插件在 CI 上出问题 |
| **L2 回退整包** | `git revert ed4d25cf`（或 `git revert --no-commit` 后 `git reset --hard`） | ci.yml / 夹具 / CODEOWNERS / ci_surface 全部回到原状 | 采集链路引发 CI 不稳定 |

> ⚠️ **L0 是「回退」而不是「关」**：ci.yml 里 `export QA_PHASE_LOG=…` 是**无条件**的
> ⇒ L0 需要把该 `export` 行删掉或改成条件式（`${QA_PERF_ENABLED:+...}`）。
> 若只想临时关掉而不改仓库：**在 workflow dispatch 上没有开关** ⇒ 走 L1/L2。

## 2. 回退顺序（任务书 §3：先全局切回原排序取模，再逐项回退夹具/批处理）

1. **先确认本包没有改分片算法** —— 本包**没有**改（`for ((i=shard_index; i<…; i+=SHARD_COUNT))` 原样）
   ⇒ **不存在**「先切回原排序取模」这一步（那一步是给 T05 用的）。
2. **再回退采集接入**：L1（去掉 `-p ci_phase_times`）⇒ CI 立即回到原行为，判定语义**逐项不变**。
3. **再回退夹具计时**：`git revert ed4d25cf` ⇒ `_pg_support.py` / `integration/conftest.py` 回到原状
   （它们只**加**了计时，不改业务逻辑 ⇒ 回退零风险）。
4. **再回退产物上传步骤**：同上（随 revert 一起回退）。
5. **保留失败记录**：回退**不删** `Harness/changes/2026-12-16-v13-b03-ci-performance/`
   与已上传的 artifact（保留 14 天），便于复盘。

## 3. 回退演练（口径）

```bash
# 演练（在本地做，不推 main）
git -C <worktree> revert --no-commit ed4d25cf
git -C <worktree> status --short          # 期望：只列出本包改过的文件
git -C <worktree> diff --stat             # 期望：与本包改动规模一致
git -C <worktree> reset --hard HEAD       # 撤销演练（工作区回到提交态）
```

回退后**必须复验**（口径与 `verification.md` §2 相同）：
分片索引校验、空参数拦截、退出码传递、完成标记、分片算法、Milvus flush 配额。

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest \
  app/tests/unit/test_ci_integration_step.py app/tests/unit/test_ci_perf_workflow.py -q
```

## 4. 「已回退后仍然可用」的判据

- `INTEGRATION_SHARD_DONE shard=… status=…` 仍出现在每个集成 job 的日志里；
- 失败集合工具（`ci_failure_set.py`）的结论不变；
- 核心检查（`.github/scripts/check_core_test_set.py`）结论不变。

## 5. 与「性能或正确性回退」的关系

本包**只增加采集**，不改判定 ⇒ 正确性回退 = L2（整包 revert）；
性能回退**不适用**（本包没有做优化，T03/T04/T05 另包处理）。
