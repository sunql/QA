# R12 · 设计 / R12.Δ 分类（T01–T08）

## 1. 结论先行

本单以**独立核验 + 证据**为主。核对现有 CI 门禁（`.github/workflows/ci.yml` → `merge-gate.yml` → `ci_failure_set.py` + `check_core_test_set.py`）的判定与归属后，**未复现出最小判定/归属缺陷** ⇒ **不改门禁脚本、不删用例、不降阈值、不改保护规则、不新增/修改迁移**（alembic head 仍 `0233`）。工作区只新增本归档与证据。

## 2. R12.Δ 逐项分类

| 项 | 分类 | 依据 / 说明 |
|---|---|---|
| T01 固定基线 | **复用 + 新取** | HEAD/分支/仓库状态本地实测；GitHub 运行/检查只读 API 新取；台账第 12–15 次重算复用 |
| T02 核对矛盾 | **复用 + 新取** | #332 头 `1c5a3481` / CI #1027 / check `161113200082` 反查 workflow、attempt、事件、时间、目标 SHA、URL；另列 `ddb40635`、`fe2fe77e`、`950fb31e`、`e3729816`、#329–#331 |
| T03 辨认门禁 | **复用**（workflow 契约/单测）+ **新取**（运行日志与环境变量） | `workflow_run` 过滤、并发取消、默认分支 checkout、写回逻辑均来自现有 workflow；对审计 run 的 job 日志逐条核对 `HEAD_SHA` / `PR_RUN_ID` / 退出码 |
| T04 重建差集 | **复用 + 新取** | 用工作流同参数调用两个既有工具（`ci_failure_set` / `check_core_test_set`），核对两侧失败节点、核心缺失与改名 |
| T05 回归反例 | **复用既有单测 + 离线构造** | 6 类反例离线跑真实判定代码；**缺实现：否**；无缺陷 ⇒ 不改代码 |
| T06 冻结基线 | **复用台账 + 独立重算证明** | 对比 HEAD 树与 `baseline.csv`；重新执行 `gen_baseline.py` 做 0 差异证明；记录 12–15 次重算前后数量与原因 |
| T07 复核候选 | **缺证 + 外部阻塞** | 最终候选 `fe2fe77e` 只有 1 轮 attempt 1，且其必需检查为 failure；触发新远端运行**无授权** ⇒ 待验，责任人/复跑条件见 `verification.md` §7 |
| T08 回退与移交 | **无脚本差异（经批准不适用）** | 本包不改脚本/门禁；保留原严格门禁和失败证据；交 D 冻结清单 |

## 3. 门禁链路（被核验对象，未修改）

1. **CI 触发面**（`.github/workflows/ci.yml`）：
   - `on: push[main] / pull_request[main] / workflow_dispatch`（L3–L11）；
   - `concurrency: group=ci-${{ github.workflow }}-${{ github.ref }}, cancel-in-progress: true`（L16–L18）；
   - 9 个 job：`Frontend / typecheck + coverage`（L21）、`Backend / unit shard 0..3`（L42，matrix L63–L64）、`Backend / integration shard 0..3`（L196，matrix L215–L216）；
   - unit 分片 = 路径稳定哈希（`app/utils/ci_shard.py`）；integration 分片 = 排序后下标 mod 4（L408/L489–L491）；分片完成标记 `UNIT_SHARD_DONE` / `INTEGRATION_SHARD_DONE`。
2. **merge-gate 触发与并发**（`.github/workflows/merge-gate.yml`）：
   - `on: workflow_run(workflows=["CI"], types=[completed])`（L29–L32）；
   - `concurrency: group=merge-gate-${{ github.event.workflow_run.head_sha }}, cancel-in-progress: true`（L39–L41）；
   - job 过滤：仅 `pull_request` 或 `(push && head_branch == main)`（L59–L62）；
   - checkout 显式 `ref: ${{ github.event.repository.default_branch }}`（L76）⇒ 闸门代码/工具/白名单始终取自默认分支；
   - `jobs.failure-set-diff`（L44）**不设 job 级 `name:`** ⇒ 其 job check 名 `failure-set-diff`，与 API 写回的必需 check `merge-gate / failure-set-diff` 不同名；
   - 等待 job conclusion 收敛最多 30 分钟（L78–L90，fail-closed）；
   - 基线取法：main 上 `event=push && head_branch=main && status=completed && conclusion != cancelled`，PR 侧取 `created_at <=` PR run 的 `created_at`，main 直推侧取严格 `<` 且排除自身（L143–L270）；
   - 工具调用 `python3 -m app.utils.ci_failure_set --repo ... --base-run ... --pr-run ... --gate-title-file ...`（L274–L278，**不传** `--allow-ci-changes` / `--flake-whitelist`）；
   - 核心集合检查 `python3 .github/scripts/check_core_test_set.py --repo ... --run ... --core-set ...`（L287–L291）；
   - 退出码合成：`code != 0` 优先，否则取 `CORE_CODE`（L293–L310）；`first-main-push` 且 core=0 → `neutral`（不是通过）；
   - 写回：`gh api -X POST repos/${GITHUB_REPOSITORY}/check-runs --input /tmp/gate_payload.json`（L348–L350），`name=CHECK_NAME="merge-gate / failure-set-diff"`、`head_sha=${HEAD_SHA}`（= `github.event.workflow_run.head_sha`）、`conclusion`、`title`、`summary`；最后 `exit "${code}"`（L352）。写回命令无 `|| true` ⇒ 写回失败会令该步/该 job 失败（可见）。
3. **失败集合对差工具**（`backend/app/utils/ci_failure_set.py`）：
   - 退出码：0 可合并 / 1 净新增 / 2 不可用 job / 3 运行错误（含 run 过期、基线不可信、白名单读不出、渲染/写标题失败）/ 4 覆盖不等价 / 5 净丢失待人工确认 / 6 CI 相关面改动；
   - 逐 job 判定在 `ci_judge.py`：只信 `success|failure` + 分片完成标记 + pytest 收尾汇总行 + 汇总数与解析失败数一致；日志拉取失败 ⇒ 不可用并带「日志拉取失败：…」原因；
   - 闸门自身 job 名 `merge-gate / failure-set-diff` 在两侧都按名剔除（`ci_judge.GATE_JOB_NAME`，拉日志前剔除）；
   - 新鲜度守卫 `ci_head.py`：run 的 head_sha ≠ 分支当前 head ⇒ 退出码 3（`STALE_RUN`），优先级高于不可用/净新增（`_applyFreshnessGuard` 在 `verdictFor` 之后覆盖 reasonCode；`_exitCodeFor` 先取 reasonCode）。
4. **核心集合脚本**（`.github/scripts/check_core_test_set.py`）：
   - `zeroRedMode=absolute`：核心 job（frontend + unit 0..3）全量失败计入核心；integration 分片只认 51 个 `coreIntegrationTests` 文件；
   - 定义里的 9 个 job 必须都在 run 中出现；核心 job conclusion ∈ {success, failure}；51 个核心文件必须存在；未分类的额外 job 报错；闸门自身 job 不参与判定；
   - 任何异常/拉取失败 ⇒ 退出码 2（fail-closed）。

## 4. 为什么不改代码

- T02/T03/T04 用真实 GitHub 证据核对，工具的判定/归属与设计一致（见 `verification.md`）。
- T05 离线构造 6 类反例（含 `cancelled`/缺分片/损坏日志/日志拉取失败/过期 SHA/同 SHA Gate job 自指）全部满足原判据，无判定缺陷可复现。
- T06 独立重算与仓库 `baseline.csv` **0 差异** ⇒ 不存在需重算/修复的基线漂移。
- R12 不新增测试文件/节点，也不改 CI 表面文件（workflow / conftest / pytest 配置 / pyproject / uv.lock / compose / ci 工具脚本）⇒ **无需 B5 重算基线**。

## 5. 证据源

- GitHub REST（只读）：`actions/runs`、`actions/runs/{id}/jobs`、`actions/jobs/{id}/logs`、`actions/workflows`、`commits/{sha}/check-runs`、`check-runs/{id}`、`branches/main/protection`、`pulls/332`、`pulls/{329,330,331}`。
- 本地：`git`（HEAD/分支/日志/diff）、`backend/.venv`、`pytest`（锁包装、隔离库）、`gen_baseline.py`、离线反例脚本（`evidence/t05_counterexamples.py`）。
- 不提交令牌、连接串、密码或受限原文；本机无生产/外发操作。
