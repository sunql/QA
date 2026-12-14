# P0-06 测试与发布基线 — 第一批（V1.2）summary

- **日期**：2026-12-14
- **分支**：`feat/p006-test-baseline`（从 `origin/main` = `898105f4` 拉出）
- **任务书**：`docs/1211/1214/QA_Batch1_9_Harness_V1.2/01_P0-06_测试与发布基线_Harness_V1.2.md`
- **计划**：`docs/1211/1214/QA_ONT_Harness_V1.1/QA_P0_P1_ONT_Development_Plan_20261214_V1.0.md`（派单顺序 01）

## 结论先行

| 任务 | 状态 | 产物 |
|---|---|---|
| **T01 锁定测试集合** | ✅ 完成 | `baseline.md` + `baseline.csv` |
| **T06 验证门禁强制性** | ✅ 完成（分类 + 本地负例） | `gate-diff.md` |
| T03 清理密钥豁免 | 🟡 已核实零豁免（无需改代码） | `tasks.md` |
| T05 校验迁移和镜像 | 🟡 部分（单头 + 空库升级） | `verification.md` §1 |
| T02 / T04 / T07 / T08 | ⏳ 未做（见 `tasks.md`） | — |

**T06 的结论**：#602（run `49265834633` @ `d4dfb459`）的 `merge-gate / failure-set-diff`
失败 = **退出码 6 `CI_SURFACE_CHANGED`**（配置变更类，**不是**「新增失败」）——
基线 run `49217254558`（`be7a2247`）与本 run（`d4dfb459`）之间 `.github/workflows/ci.yml`
与 `0209` 迁移（均属 CI 相关面）改动 ⇒ 两次 run 的 CI 定义不同 ⇒ 失败集合不可比。
净新增 0 / 净丢失 0；核心集合检查 OK；gate 日志 404 记录待核；**不能推定与旧 exit 5 相同**。

**T01 的结论**：
- 预期作业 = 9（frontend + 4 unit shard + 4 integration shard）
- 分片映射：unit = `ci_shard` 路径稳定哈希（604 文件 → 132/159/154/159）；
  integration = 排序后下标 mod 4（448 文件 → 112/112/112/112）
- 旧 41 套 coreIntegrationTests：**缺失 0、重命名 0**；当前收集 482 节点；
  相对 #602 新增 5 个测试文件（见 `baseline.md` §3）
- 取消 / 收集 0 / 缺结束标记一律不算通过（`ci_failure_set.assessJob` → UNUSABLE）

## 本批改动

- **无代码 / 无 CI 配置改动**；只新增 `Harness/changes/2026-12-14-p0-06-batch1/`：
  `baseline.md`、`baseline.csv`（1136 行）、`gate-diff.md`、`design.md`、`tasks.md`、
  `verification.md`、`rollback.md`、`summary.md`

## 验证摘要

- `pytest app/tests/unit/test_ci_check_core_test_set_absolute.py test_ci_merge_gate_workflow.py test_ci_failure_set.py` → **96 passed**（专用库 `qa_metadata_test_p006`）
- `pytest --collect-only -q` 41 个 coreIntegrationTests → **482 tests collected**
- `alembic heads` → `0210 (head)`；空库 `qa_metadata_test_p006` `upgrade head` exit 0

## 未解除阻塞 / 尚缺

- T02 环境差异复跑（MinIO / 隔离命名空间）
- T04 对象存储 29 项核对
- T05 脱敏旧库升级 + linux/amd64 镜像验证
- T07 同版本三轮：等 P0-09 汇总新增节点后冻结（旧 `be7a2247` 三轮不并入）
- T08 恢复演练
- #602 gate job 日志 404（待核）

## 交接 / 回退

- 无外部依赖变更；回退 = 删除本目录或 revert 文档提交（见 `rollback.md`）。
- 环境：本批专用库 `qa_metadata_test_p006`（共享库 `qa_metadata_test` 已被另一分支升到 0212，避开）。
