# A03 · 回退（rollback）

> 本包代码在独立分支 `feat/a03-fusion-runner-fix`，代码提交 `223353a1`（证据提交另记于 summary）。
> 零迁移、零生产写入、零权限/开关变更；回退可按整体或按项执行，证据目录保持原貌不回退。

## 1. 一键整体回退

```bash
git revert 223353a1          # 撤回代码与单测（不含 Harness 证据提交）
# 或：git reset --hard <本分支基线 d3d6731a>（丢弃本包提交，保留远端 main）
```

回退后重跑受影响用例（命令见 verification.md §2）：

- 单测：`test_v10_a03_fusion_runner_fix.py` 文件不存在（随提交回退）；既有
  `test_p1_09_review_gate.py` / `test_v15_int03_generation.py` /
  `test_v15_int03_roster.py` / `test_v15_int03_degradation.py` 应保持绿（旧语义）。
- 集成：`test_v15_int03_fusion.py` 应保持 18 passed / 1 skipped（真实模型档跳过）。
- 评分离线复算：回退后 `SCORER_VERSION` 回到 `fusion-scorer-v1.4.0`，
  对 int-03 归档结果重算回到 24 pass / 8 fail（含 `ANSWER_REFUSED` ×6）。

## 2. 按项回退（均可独立 revert；无共同迁移）

| 项 | 回退面 | 回退后行为 | 影响用例 |
|---|---|---|---|
| O-9 逐模式期望 | `scoring.py`（`expectedDecisionFor`/`modeExpectations`/deny 泄真）、`v15_samples.py`（`deny_modes`）、`v152_mode_results.py`、`v15_runner_judge.py`（`decisionOf` answered） | 合同题 00/01 正确拒答回到 `ANSWER_REFUSED` ×4；错答仍记 `ANSWER_REFUSED` 而非 `VALUE_MISMATCH` | `TestPerModeExpectedDecision` |
| O-5/O-10 引用定位 | 删除 `citation_locator.py`；回退 `v15_runner_docs.py::_injectedRefs/_retrievalVersions`、`v15_record.py::retrievalVersions` | 证据引用回到仅读 `evidence.ref`（文档级，C03 合入后也无法消费 page/version） | `TestCitationLocator` |
| O-16 容差 | 回退 `v15_runner_judge.py::valueProblems` 与 `v15_runner_docs.py` 调用处 | 回到写死 `0.5` 宽限（FUSION-013 冲突 0.5 vs 0.3 假绿复现） | `TestRunnerValueTolerance` |
| A02-N1 正式驱动 | 删除 `v152_formal_run.py`、`run_fusion_formal.py` | 正式 40×4 无执行侧接线（仍只能 8×4=32） | `TestFormalPlanExecution` |
| R17-N2 身份 | 回退 `v15_runner_docs.py::_evalUser/_resolveEvalUser`、`v15_runner.py::_answerOnce` | `role=legal` 题回到 purchaser 构造身份 | `TestEvalIdentityFromIdentityRef` |
| 引用括注解析 | 回退 `generation.py::parseCitations` | 带括注的引用行会解析出条款号假越权 | generation 单测 / 新测试 |

## 3. 运行期状态清理（仅隔离环境）

- 本轮未改生产/共享库；未写 5433、未写 D01 `qa_metadata_test_d01`。
- 仅创建/使用隔离库 `qa_metadata_test_a03`（pytest）与 `qa_metadata_test_a03run`（真实模型诊断）；
  其中 `llm_config` 仅在 `qa_metadata_test_a03run` 写入一条本地模型配置（`Qwen4-35B-A3B-4bit`，
  密文 key，不回显）。
- 需要清理时：`DROP DATABASE qa_metadata_test_a03; DROP DATABASE qa_metadata_test_a03run;`
  （仅本地回环 5434；不影响共享栈）。
- 运行器进程内环境变量（`CHAT_DOC_CONTEXT*`）在 `finally` 中恢复；文档撤权由既有夹具恢复。
- 生成结果目录位于 `Harness/changes/2026-12-29-v10-a03-fusion-runner-fix/artifacts/`，
  默认拒绝覆盖；回退代码不删除/不覆盖这些证据。

## 4. 不回退的内容

- 历史证据 `Harness/changes/2026-12-27-v152-r17/`、`2026-12-27-v152-int-03/`（原貌保留）。
- 上游 W0 分支交付（A02/B02/C03）；本包未修改、未 merge。
- 题库、真值、审批状态、夹具、业务答案（均未改）。
