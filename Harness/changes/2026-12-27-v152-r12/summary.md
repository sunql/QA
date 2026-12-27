# R12 · V1.5.2 第三批增补 · CI 独立门禁与基线核验 —— 结论

- **状态**：**DONE_WITH_CONCERNS**（核验/证据已交付并本地提交；当前最终候选必需检查 failure 且无授权触发三轮远端运行 ⇒ C07 待验、不签发；未 push / 未开 PR / 未合并 / 未触发新远端运行 / 无生产操作）
- **日期**：2026-12-27（UTC）
- **worktree / 分支**：`…/.worktrees/v152-r12` / `feat/v152-r12`
- **基线**：`fe2fe77e0ed325085945ef8c921f41dd30149e36`（= origin/main；第 15 次重算）
- **提交**：本地分支 `feat/v152-r12`（未 push；见 `git log -2`）
- **迁移**：无新增/无修改（head 仍 `0233`）；无代码/门禁/测试差异；未新增测试文件/节点、未改 CI 表面文件（无需 B5 重算基线）

## 1. 做了什么

1. 固定基线与环境（HEAD/分支/工作区/开放 PR/分支保护/工具路径/输入文件），列出第一处与预期不符（`baseline.md`）。
2. 逐个 SHA 核对 `1c5a3481`（#332 头）、`950fb31e`（第 14 次重算 / #332 基线）、`ddb40635`（#332 合并提交）、`fe2fe77e`（第 15 次重算 / 当前候选）、`e3729816`（第 13 次重算）及 #329–#331：CI run、独立 `merge-gate` workflow、回写必需 check、分支保护（§2、`gate-runs.csv`）。
3. 读门禁规则并对照真实日志：`workflow_run` 过滤、并发取消、默认分支 checkout、基线选择、写回逻辑；区分真实差集失败 / 取消 / 归属口径 / 历史 CI surface；确认 404/超时 fail-closed（§3）。
4. 用工作流同参数独立调用两个既有工具，重建差集并与 GitHub check 摘要对账；核心检查两次独立复跑 exit 0（§4）。
5. 离线构造 6 类反例（零新增 / 新增失败 / 缺分片 / cancelled / 损坏日志 / 拉取异常 / 过期 SHA / 同 SHA 重跑），12 项断言全部符合原判据 ⇒ 无判定/归属缺陷可复现 ⇒ **未改任何门禁代码**（§5）。
6. 独立重算基线（`pytest --collect-only` 667 节点 → `gen_baseline.py`）：1435 行，与仓库 `baseline.csv` **0 差异**（§6、`baseline-diff.md`）。
7. 结论与移交：写六件套 + `gate-runs.csv` + `baseline-diff.md` + `evidence/`；未实测项单列并指定复跑人（§7、§8、`rollback.md`）。

## 2. 关键发现

| # | 发现 | 证据 |
|---|---|---|
| 1 | **#332**：CI #1027（`52096348659`）9/9 job success，但必需 check `161113200082` = **failure exit 5 `NEEDS_REVIEW`**（基线 `52092428476`/`950fb31e` 失败 1：`test_ontology_unified_id.py::testCreateClass_neo4j_receives_unified_id` 600s setup timeout；PR 0 失败 ⇒ 净新增 0 / 净丢失 1）。PR 于 `11:55:42Z` 由 `sunql` 合入（`enforce_admins=false`，属 admin 越权口）；合并时必需 check 是 failure，不是绿灯 | check `161113200082`；merge-gate #994；CI #1027；`branch-protection-main.json` |
| 2 | **`950fb31e`** 主线直推 gate #993 退出 1 `NEW_FAILURES`（+1 即上述 timeout ERROR）；**`e3729816`** 主线直推 gate #985 退出 6 `CI_SURFACE_CHANGED`（历史异常，未归因 CI 文件 `backend/alembic/versions/0233_v152_int02_semantic.py`、`backend/app/tests/_testapp.py`） | check `161108132605`、`161007793446` |
| 3 | **`ddb40635`**：CI #1028 因 `ci.yml` 并发取消（9 job 全 cancelled）；其 gate #995：tool exit 3 `STALE_RUN`（main head 已是 `fe2fe77e`）+ 核心检查 exit 1（核心 job cancelled）；必需 check `161114249973` 归因到 `ddb40635` 正确 | check `161114249973`；日志 `HEAD_SHA=ddb40635` |
| 4 | **当前候选 `fe2fe77e`**：CI #1029（`52104800025`）failure，`Backend / integration shard 0` 真实测试失败 `test_v152_r4_batch_recovery.py::TestR4Concurrency::test_同摘要并发确认幂等不重复`（断言 `[201, 409]`，1 failed / 1433 passed / 17 skipped）；gate #996 必需 check `161141328639` = **failure exit 1 `NEW_FAILURES`**（净新增 1 / 净丢失 1）；核心检查 OK（该失败文件不属 51 个核心套件）⇒ **阻止签收** | check `161141328639`；job `161113969519` |
| 5 | 归属口径：merge-gate workflow run API 的 `head_sha` 是默认分支 tip（#994=`950fb31e`、#995/#996=`fe2fe77e`），同名 job check `failure-set-diff` 挂在 tip 上但**非必需**；必需 check `merge-gate / failure-set-diff` 按 `HEAD_SHA`（被判 run 的 head）写回。取数只认必需 check 名 + check `head_sha` | §3.2；`gate-runs.csv` required 列 |
| 6 | #329–#331 原检查独立复核通过（exit 0 `MERGEABLE`，各自 CI 9/9 success） | check `161064132823` / `161061333676` / `161073017744` |
| 7 | 基线 1435 行不变；独立重算 0 差异；第 12–15 次重算前后数量与原因已列；0 轮转 | `baseline-diff.md`、`evidence/baseline-gen.txt` |
| 8 | 日志 404/超时 fail-closed：必需 check 伪 job（如 id `161113200082`）的 logs 端点实测 404，工具在拉日志前剔除；本机网络曾致 `gh api` 300s 超时，工具返回 exit 3 运行错误而非假「可合并」 | `verification.md` §3.3、§0（E10 重试记录） |

## 3. 测试结论

| 套件 | 用例数 | 退出码 | 说明 |
|---|---:|---:|---|
| §5 起始回归（4 个 CI 门禁测试文件） | **103 passed** | **0** | `test_ci_failure_set.py`、`..._flakes.py`、`..._surface.py`、`test_ci_check_core_test_set_absolute.py`（58.78s；锁包装、隔离库） |
| 扩展 CI 守卫单测（10 个文件） | **191 passed** | **0** | merge-gate workflow / head / main_tip / main_tip_note / flakes / report / surface_reverse×2 / shard / gh（98.83s） |
| 离线 T05 反例脚本（12 项断言） | **12 PASS** | **0** | `evidence/t05_counterexamples.py` / `t05_output.txt` |
| 核心集合检查（#332 run `52096348659`） | — | **0** | 独立复跑 `check_core_test_set.py`：OK |
| 核心集合检查（候选 run `52104800025`） | — | **0** | 独立复跑：OK（失败文件非核心套件） |
| `ci_failure_set` #332（base `52092428476` / PR `52096348659`） | — | **5** | `NEEDS_REVIEW`，与 check `161113200082` 一致 |
| `ci_failure_set` ddb40635（PR `52104759364`） | — | **3** | `STALE_RUN`，与 check `161114249973` 一致 |
| `ci_failure_set` 最终候选（base `52092428476` / PR `52104800025`） | — | 本地 exit 3（gh 300s 超时，fail-closed）；同输入工作流 **1** | 本地独立复跑受本机 GitHub 下载 300s 超时限制（第 1 次报错超时 ⇒ 工具 exit 3，第 2 次在 `git/trees` 过慢中止）；采用同 SHA 同输入工作流记录：check `161141328639` = exit 1 `NEW_FAILURES`（净新增 1 `test_同摘要并发确认幂等不重复` / 净丢失 1 `test_ontology_unified_id…`） |
| 基线独立重算（collect-only + gen_baseline + diff） | 667 collected | **0** | `COLLECT_EXIT=0` / `GEN_EXIT=0` / `DIFF_EXIT=0`（diff 0 字节） |

## 4. C01–C09 逐条结论

| 编号 | 结论 | 摘要 |
|---|---|---|
| R12.C01 | **通过** | 基线 SHA/分支/环境/输入/现状/前置回执/第一处不符可复核（`baseline.md`） |
| R12.C02 | **通过** | 每个 SHA 单列 CI / 独立 workflow / 回写 check / 分支保护；无必需字段未知；未沿用 PR 绿灯（#332 必需 check 实为 failure） |
| R12.C03 | **通过** | 区分真实差集失败 / 取消 / 归属口径 / 历史 CI surface；无工件丢失、无写回异常；独立失败仍阻断 |
| R12.C04 | **通过** | 同一 attempt=1 的 4 unit + 4 integration + frontend；独立复跑工具与 check 摘要一致；新增失败/核心缺失/不完整结果均不可放行 |
| R12.C05 | **通过** | 离线 6 类反例 12 项 PASS；证据完整才通过；旧 SHA 迟到 exit 3；同 SHA 重跑并发收敛 + 自指 job 剔除；写回失败可见（无 `|| true`，工具失败路径 exit 3） |
| R12.C06 | **通过** | 基线 1435 行与 HEAD 树独立重算 0 差异；第 12–15 次重算链齐全；0 轮转；无空重算；未删用例/未降阈值/未改保护规则 |
| R12.C07 | **待验（阻断签收）** | 最终候选 `fe2fe77e` 仅 1 轮 attempt 1 且必需 check `161141328639` = failure；无三轮完整运行（触发新远端运行无授权）；分支保护可读（无需交管理员）；不签发 |
| R12.C08 | **通过 / 经批准不适用（无脚本差异）** | 无脚本/门禁差异可撤销；保留原严格门禁与失败证据；交 D 冻结清单（`rollback.md` F1–F4） |
| R12.C09 | **通过** | 六件套 + `gate-runs.csv` + `baseline-diff.md` + `evidence/` 齐全；原始记录可定位；未实测项单列并指定复跑人 |

## 5. 遗留阻塞 / 待验与复跑条件

| # | 项 | 责任人 | 复跑条件 |
|---|---|---|---|
| F1 | 当前候选 `fe2fe77e` 真实失败 `test_同摘要并发确认幂等不重复`（integration shard 0，201/409）→ 必需 check failure | C3 / ONT-09（#324）；B5 核门禁 | 修复进入新 SHA 或书面裁决（不得降阈值/删用例） |
| F2 | 最终候选同一 SHA 三轮完整 CI + 独立检查 | B5 主责 + D 核发布条件 | 获授权后在冻结新 SHA 跑 attempt 1/2/3；9 job 完整、必需 check 可核查 |
| F3 | 修复若新增 `integration/test_*.py` | B5 | 合并后按纪律一次重算 `baseline.csv` 并复核 0 轮转/差异证明 |
| F4 | 真实浏览器 / L1-L3 联验与 G1–G5 | D 总控 / R18 | 不在 R12 范围；本单不代签 |

## 6. 交接件

- 归档：`Harness/changes/2026-12-27-v152-r12/`（`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`、`gate-runs.csv`、`baseline-diff.md`）
- 证据：`evidence/t05_counterexamples.py`、`evidence/t05_output.txt`、`evidence/branch-protection-main.json`、`evidence/gate-tool-runs.txt`、`evidence/baseline-gen.txt`
- 下游下一步：C3/ONT-09 处理 F1 ⇒ 新 SHA 冻结 ⇒ B5/D 执行 F2 三轮复核 ⇒ D 核 G1 发布条件（本单不代签）。
