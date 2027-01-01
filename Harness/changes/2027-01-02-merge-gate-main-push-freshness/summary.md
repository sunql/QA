# merge-gate：main 直推不套 PR 的新鲜度守卫（2027-01-02）

> 分支 `fix/merge-gate-main-push-freshness`（基点 `78d770e7`）
> 触发：闸门 run #1192（`53100995597`，裁决 `c04a78ac`）退出码 3 `STALE_RUN` —— 两侧 run 均 0 失败。

## 1　问题

`ci_failure_set` **无条件**套用 PR 的新鲜度守卫（`ci_head.resolveHeadFreshness`）：
被裁决 run 的 head sha ≠ 分支当前 head ⇒ `STALE_RUN`（退出码 3）。

- 对 **PR** 成立：操作者可能拿旧 run 来对差，「净新增 0」是假的。
- 对 **main 直推**是结构性错配：被裁决对象是 main 的**历史快照**（由 `workflow_run`
  事件钉死，不是操作者挑的），基线已按 `created_at` 钉在「本次 push run 之前最近完成的
  main push run」⇒ main 在闸门跑之前又前进（哪怕只是 `[skip ci]` 的文档合入）
  **并不**使对差失效。

实测：`c04a78ac` 的 run 05:29Z 派发；闸门跑时 main 已到 `e3047a57`（我在它 CI 刚结束、
闸门未跑时推的 `[skip ci]` 合入）⇒ 假红。

## 2　修法（最小改动）

| 文件 | 改动 |
|---|---|
| `backend/app/utils/ci_head.py` | 新增 `resolveMainPushFreshness`（+ `MAIN_BRANCH` / `MAIN_PUSH_EVENT`）：main 前进 ⇒ **恒新鲜 + 报告留痕**；前提（本仓库 ∧ `head_branch=main` ∧ `event=push` ∧ runSha 与 run 自身 head_sha 一致）不成立或核对不出来 ⇒ **失败关闭** |
| `backend/app/utils/ci_failure_set.py` | 新增 `--judged-kind {pull_request,main_push}`（默认 `pull_request`，**行为不变**）与 `--run-sha`；`_resolveFreshness` / `_decide` 按类型分流；其余判据一字未动 |
| `.github/workflows/merge-gate.yml` | 按 `RUN_EVENT=push && RUN_BRANCH=main` 传 `main_push`，否则 `pull_request`；并传 `--run-sha "${HEAD_SHA}"`（事件 payload）|
| `backend/app/utils/ci_gh.py` | 新增 `mainPushRunMismatch`（前提 SSOT）+ `MAIN_BRANCH` / `MAIN_PUSH_EVENT` |
| `backend/app/utils/ci_surface.py` | `_baseTrustError` 改走共享判定（措辞不变）|
| `.github/CODEOWNERS` | 新守卫用例补 owner |
| 测试 | `test_ci_head.py` +16；新增 `test_ci_failure_set_judged_kind.py` +8；`test_ci_merge_gate_workflow.py` +1（钉住 workflow 接线）|

### 只放松「新鲜度」这一条

净新增 / 净丢失 / 不可用 job / CI 相关面 / 覆盖等价 / 白名单 / 标题落盘 **全部不变**
（反向守卫用例：`main_push` 下净新增仍退出码 1；PR 口径仍被过期 run 拦下退出码 3）。

### 防 fail-open

`main_push` 跳过守卫的前提是「它确实是本仓库 main 的 push run」——工具侧**独立核对服务端事实**，
不只信 workflow 的查询串；任一不成立或拉取失败 ⇒ 退出码 3（与 PR 侧守卫同纪律）。

## 2.1　安全评审（2027-01-02）后的补强

security-reviewer 结论：**无 CRITICAL / HIGH**；4 条 MEDIUM + 6 条 LOW。已处理：

| # | 问题 | 处置 |
|---|---|---|
| M-1 | `currentSha != runSha` 分不清「main 前进」与「main 被 force-push / 历史改写」⇒ 守卫强度比 PR 侧低，且会把改写误报成「已前进」 | **已修**：main 前进时用 `fetchMergeBaseSha(runSha, currentSha)` 核对被裁决 commit **仍在 main 主线上**；不是祖先 / 拉取失败 ⇒ 失败关闭（退出码 3） |
| M-2 | `runSha` 交叉核对是**同源**的（与 `headInfo.headSha` 同一个 API），不构成独立保证 | **已修**：新增 `--run-sha`（workflow 传 `HEAD_SHA` = 事件 payload）⇒ 事件与 API 记录**独立绑定**；`runSha` 在 docstring 里明确标注为「同源自洽性复核」 |
| M-3 | 被裁决 run 与基线 run 的「本仓 main 的 push run」前提有两份实现 ⇒ 漂移风险 | **已修**：抽 `ci_gh.mainPushRunMismatch`（SSOT），`ci_head` 与 `ci_surface._baseTrustError` 共用；加守卫测试钉住「两处走同一函数」 |
| M-4 | 前提的 fork 腿（`head_repository != repo`）没有测试 | **已修**：补 fork / 非 push 事件 / 分支名大小写 / `head_repository` 为空 四条反向用例 |
| L-1 | `runSha is None` 时跳过交叉核对（由 exit 6 兜底）但无测试 | **已修**：补「main_push + `surface.error` ⇒ 退出码 6」用例 |
| L-3 | 前提失败复用 `STALE_RUN` 标题（「PR run 已过期」对 main 直推是误导） | **不改**：正文 `blockingReason` 已写明真实成因；标题属呈现层，改它要动 `ci_report` 的退出码映射（扩大改动面）。记录为已接受 |
| L-4 | 新测试文件未纳入版本控制 | **已修**：`git add` + CODEOWNERS 补 owner（`test_ci_codeowners` 守卫要求） |
| L-5 | `--judged-kind` 非法值 argparse 退出码 2 与「不可用 job」撞码 | **不改**：workflow 只传两个字面量，不可能触发；fail-closed |
| L-6 | `resolveMainPushFreshness` 69 行 > 50 行规范 | **已修**：拆出 `_mainPushPremiseError`（前提核对）|
| L-2 | 成功标题不含「main 已前进」 | **不改**：main 前进对 main 直推是常态，写进标题会变噪音；提示在报告正文（与 fork PR 同类提示一致）|

## 3　验证

- `pytest app/tests/unit -k ci_`（闸门相关全部单测）：见 verification（本机 venv）
- `ruff check` 改动文件：通过；`git diff --check`：CLEAN
- TDD：先写用例（红）→ 实现 → 全绿；安全评审后再补 12 个用例（红）→ 实现 → 全绿

## 4　回退

`git revert <本提交>`（5 文件 + 1 新增测试文件）。回退后 main 直推恢复「main 前进即 STALE_RUN」。

## 5　操作纪律（配套）

main 的下一次 push 应等上一次 push 的 merge-gate 跑完再推（本次假红就是违反了这一条）。
本改动只消除「已经推了之后的假红」，不消除「连续推 main」本身。
