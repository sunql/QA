# P0-06.T06 — #602 独立差异检查失败：分类与结论

## 结论先行

**#602 的 `merge-gate / failure-set-diff` 失败 = 退出码 6（`CI_SURFACE_CHANGED`）—— 配置变更类，不是「新增失败」。**
它不是旧 T07 三轮的 exit 5（净丢失 6）同一类，**不能推定相同**。

| 项 | 值 |
|---|---|
| 被裁决 run | **#602** = `49265834633`，head `d4dfb459`，event `push`（main） |
| Check Run | job `151603626245`：`merge-gate / failure-set-diff`，`conclusion=failure`，title = 「退出码 6 ⇒ 不可通过（净新增 / 不可用 job / 核心集合缺失 / 待人工确认）」 |
| 基线 run / SHA | `49217254558` / `be7a2247`（旧 T07 三轮用的同一 main push run） |
| PR run 的 main 侧底座 | `d4dfb459`（= 本次 run 自己的 head）——基线 `be7a2247` 是其祖先，main 在基线之后推进过 |
| 差集 | **净新增 0 / 净丢失 0**（两条 run 各 0 条失败） |
| 原因（Check Run summary 原文） | 「两次 run 跑的 CI 相关面不同、**但归因不到本 PR**（`['.github/workflows/ci.yml', 'backend/alembic/versions/0209_session_message_dependency_snapshot.py']`）⇒ 通常是 main 改了 CI 文件、PR 分支没跟上 ⇒ 这两次 run 跑的 CI 定义本身不同 ⇒ 失败集合不可比 ⇒ 对差不成立」 |
| 核心集合（`check_core_test_set.py`） | 结果：**OK**（absolute 模式；9 job 全 success；41 coreIntegrationTests 声明齐全） |
| 日志接口 | `GET /actions/jobs/151603626245/logs` → **404 Not Found**（与任务书描述一致） |
| 分支必需项 | `merge-gate / failure-set-diff`（`app_id=15368`，`strict=false`，`enforce_admins=false`） |

## 分类（按任务书要求的五类）

| 类别 | 是否命中 | 说明 |
|---|---|---|
| 新增失败 | **否** | 净新增 0 条（两边失败集合都为空） |
| 消失（净丢失） | **否** | 净丢失 0 条 |
| 取消 / 不可用 job | **否** | 9/9 job `success`；8 个分片都有 `*_SHARD_DONE ... status=0` 结束标记；无收集 0 |
| 缺日志 | **是**（gate 自身 job 日志 404） | 只能读到 Check Run 的 **output summary**（结论与原因可读）⇒ 原因可归因到 `CI_SURFACE_CHANGED`；日志原文留待核（不影响结论） |
| 配置变更（CI 相关面） | **是** — 即本次失败根因 | 两个文件相对基线在 CI 相关面内：`.github/workflows/ci.yml`（#191 改过） + `backend/alembic/versions/0209_...py`（#191 新增迁移，迁移脚本属 CI 面） |

## 归因链

1. 基线 run `49217254558` 的 head 是 `be7a2247`；#602 的 head 是 `d4dfb459`（`be7a2247` 的后继提交，即 #191 的 squash merge）。
2. 二者之间的提交改动了 CI 相关面：`.github/workflows/ci.yml`（CI 配置）与新增迁移 `0209_session_message_dependency_snapshot.py`（`alembic upgrade head` 会执行 ⇒ 属 CI 面）。
3. 闸门工具判定：两次 run 的 CI 定义不同 ⇒ 失败集合不可比 ⇒ `CI_SURFACE_CHANGED`（退出码 6）。
4. `d4dfb459` 是 **main push** 的 run（不是 PR）⇒ 无「PR 分支没跟上」的补救路径；处置只能是人工仲裁或等下次 main push 产生新基线。
   （注：Check Run summary 用了 PR 口径的措辞「PR run」，因为同一工具同时服务 PR/main 两条路径。）
5. 核心集合检查同一 run 里是 **OK**（absolute，无核心失败）⇒ 不是「核心缺失 / 核心红」。

## 本地负例验证（「已知核心失败一定阻断」）

在专用库 `qa_metadata_test_p006` 上跑 CI 闸门单测（`TEST_DATABASE_URL=...qa_metadata_test_p006`）：

```
uv run pytest app/tests/unit/test_ci_check_core_test_set_absolute.py \
              app/tests/unit/test_ci_merge_gate_workflow.py \
              app/tests/unit/test_ci_failure_set.py -q -p no:randomly
→ 96 passed
```

| 负例 | 对应节点 |
|---|---|
| 核心 job 失败 / 核心套件内失败 ⇒ 非零（阻断） | `test_ci_check_core_test_set_absolute.py::test_core_job_failures_are_all_counted`、`test_real_absolute_verdict_is_red_when_core_fails` |
| 非核心分片只算声明的核心测试 | `test_non_core_shard_only_counts_declared_core_tests` |
| 白名单环境红被剔除 | `test_whitelisted_environment_failures_are_excluded` |
| 不可用 job 不计入失败集合（取消 / 缺标记 / skipped / 信号杀 / 收集错误） | `test_ci_failure_set.py::test_assessJob_treats_cancelled_as_unusable`、`test_assessJob_treats_missing_marker_as_unusable`、`test_assessJob_treats_skipped_as_unusable`、`test_assessJob_treats_signal_killed_status_as_unusable`、`test_verdict_is_blocked_when_any_job_is_unusable`、`test_verdict_is_blocked_when_marker_missing` |
| 闸门必不传危险开关（`--allow-ci-changes` / flake 白名单） | `test_ci_merge_gate_workflow.py::test_merge_gate_never_passes_allow_ci_changes`、`test_merge_gate_never_passes_flake_whitelist` |
| 闸门 job 名与工具常量一致 | `test_gate_job_name_constant_matches_the_workflow` |

⇒ 「核心用例失败 ⇒ 非零（阻断）」在本地负例中已被证明；无「已复现的判定错误」需要修复（本批不改代码）。

## 处置建议

- #602 的 exit 6 是 **设计行为**（CI 相关面被改 ⇒ 需人工仲裁），**不是 bug**。
- 下次 main push（如 #193/#194 merge 后的 CI）会以更近的 main run 为基线；新基线之后若 CI 面不再变，差集即可恢复可比。
- 本项**无需代码修复**；按任务书「无日志或规则权限时留待核」——日志 404 记为待核，**不推定与旧 exit 5 相同**（已由 Check Run summary 证伪）。
