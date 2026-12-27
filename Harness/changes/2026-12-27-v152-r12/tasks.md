# R12 · 分步任务（T01–T08）

> 结论限定：通过 / 失败 / 待验 / 经批准不适用。证据编号对应 `verification.md` 与 `gate-runs.csv`。

| 步骤 | 状态 | 实际动作与结果 | 证据 |
|---|---|---|---|
| **R12.T01 固定基线** | 通过 | 记录 worktree/分支/HEAD=`fe2fe77e`、origin/main=`fe2fe77e`、工作区 clean、开放 PR=[]；保存输入文档、规则、工具路径、分支保护快照；列出第一处与预期不符（#332 必需 check 为 failure；当前候选必需 check failure；workflow run API `head_sha` 口径；#985 exit 6 历史异常）；外部阻塞单列（T07 新远端运行无授权） | `baseline.md`、`evidence/branch-protection-main.json` |
| **R12.T02 核对矛盾** | 通过 | 从 `1c5a3481` / CI #1027 `52096348659` / check `161113200082` 反查：workflow=`merge-gate`(#407228278)、run `52104458993`(#994)、attempt=1、event=`workflow_run`、created `11:53:04Z`、judged PR run `52096348659`、HEAD_SHA=`1c5a3481`、详情 `https://github.com/sunql/QA/runs/161113200082`；另列 `ddb40635` / `fe2fe77e` / `950fb31e` / `e3729816` 与 #329–#331。每个 SHA 单列 CI、独立工作流、回写 check、分支保护；无查不到字段（GitHub 只读 API 全部可取） | `verification.md` §2、§3；`gate-runs.csv` |
| **R12.T03 辨认门禁** | 通过 | 读 `workflow_run` 过滤（L59–L62）、并发取消（L39–L41）、默认分支 checkout（L76）、基线查询（L143–L270）、写回（L348–L352）；核对同名任务/来源：job check `failure-set-diff` 与必需 check `merge-gate / failure-set-diff` 不同名，后者 `head_sha` = 被判 run 的 `head_sha`；按目标 `head_sha` 取有效 check。对审计 run 的失败分类：真实差集失败（950fb31e / fe2fe77e / #332）、取消（ddb40635）、历史 CI surface（e3729816）；未发现工件丢失/写回异常；日志拉取失败路径 fail-closed | `verification.md` §3 |
| **R12.T04 重建差集** | 通过 | 用工作流同参数独立调用 `ci_failure_set` 与 `check_core_test_set`：<br>• #332（base `52092428476` / PR `52096348659`）：`exit 5` `NEEDS_REVIEW`（净新增 0 / 净丢失 1：`test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id`）；核心检查 `exit 0` OK；两侧各 9 个 CI job 覆盖等价（闸门 job 已剔除）<br>• 950fb31e 主线直推（base `52065082852` / run `52092428476`）：工作流记录 `exit 1` `NEW_FAILURES`（+1：同一 `test_ontology_unified_id.py::…` 的 600s setup timeout；`1470 passed, 11 skipped, 1 error in 5334.48s`）<br>• ddb40635（取消 run `52104759364`）：独立复跑 `exit 3` `STALE_RUN`，核心检查 `exit 1`（核心 job cancelled）<br>• 最终候选 `fe2fe77e`（base `52092428476` / run `52104800025`）：工作流同输入 check `161141328639` 为 `exit 1` `NEW_FAILURES`（净新增 1：`test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`；净丢失 1：基线 timeout flake）；核心检查独立复跑 `exit 0` OK；本地 `ci_failure_set` 复跑受本机 gh 300s 超时限制（exit 3 fail-closed，未替代工作流结论）<br>• 全部使用同一 attempt（attempt=1）的完整 9 个 job，未混用重跑/基线版本 | `verification.md` §0/§4、`gate-runs.csv`、`evidence/gate-tool-runs.txt` |
| **R12.T05 回归反例** | 通过 | 离线构造：完整零新增→exit 0；新增失败→exit 1；缺分片→exit 4；cancelled 分片→exit 2；损坏日志（缺汇总行 / 汇总数不符）→exit 2；日志拉取异常→不可用且原因含「日志拉取失败」；旧 SHA 迟到→exit 3 `STALE_RUN`；同 SHA 重跑（PR 侧带闸门自指 job）→exit 0 且闸门 job 被剔除；merge-gate 并发 group 含 `workflow_run.head_sha` 且 `cancel-in-progress=true`。**未复现判定/归属缺陷 ⇒ 未改最小逻辑/未新增测试文件**；已有守卫单测 103 passed（exit 0） | `evidence/t05_counterexamples.py`、`evidence/t05_output.txt`；`verification.md` §5 |
| **R12.T06 冻结基线** | 通过 | 逐批核对新增测试清单：第 12 次 +3 integration / 第 13 次 +10 integration +7 核心节点（`test_governance_write_route_auth.py` 新增参数化路由）/ 第 14 次 +1 integration（`test_v152_app_01_l1_joint.py`）/ 第 15 次 +0（C5 只扩既有文件）；`baseline.csv` 1435 行（9 job / 51 core-suite / 667 core-node / 708 unit-file）不变、0 轮转；独立执行 `gen_baseline.py` 与仓库 `baseline.csv` diff 为 **0**。无变化 ⇒ 交差异证明，不再空重算；未删除失败用例、未降阈值、未改保护规则 | `baseline-diff.md`、`evidence/baseline-gen.txt` |
| **R12.T07 复核候选** | **待验（阻断签收）** | 最终候选 `fe2fe77e`：CI #1029 仅 attempt 1 且 conclusion=failure（integration shard 0 真实失败 1 条）；必需 check `161141328639` conclusion=failure（exit 1 `NEW_FAILURES`）。**无三轮完整运行**；触发新远端运行无授权 ⇒ 不伪造证据、不签收；分支保护可读（不需交仓库管理员）。历史异常（#985 exit 6、#332 exit 5 裁决合入）与当前候选分开判定 | `verification.md` §7、`gate-runs.csv` |
| **R12.T08 回退与移交** | 经批准不适用（无脚本差异） | 本包无脚本/门禁差异可撤销；原严格门禁、失败证据与阈值全部保留；冻结清单与未实测项见 `rollback.md` / `verification.md` §8 | `rollback.md` |

## 未实测项（单列）

| 项 | 原因 | 复跑条件 / 责任人 |
|---|---|---|
| 最终候选同一 SHA 三轮完整 CI + 独立检查 | 本单无授权触发新远端运行；当前候选已有 1 次失败 | B5 主责 + D 核发布条件；先由 C3/ONT-09 修复或书面裁决 `test_同摘要并发确认幂等不重复`，冻结新 SHA 后重跑 3 轮 |
| 当前候选必需检查转绿 | 必需 check `161141328639` = failure（真实测试失败） | 修复后新 SHA 重建候选，重跑 CI 并复核 `merge-gate / failure-set-diff` |
