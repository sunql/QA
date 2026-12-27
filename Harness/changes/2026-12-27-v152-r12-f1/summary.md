# R12 遗留项 F1 · 同摘要并发导入竞态幂等修复 —— 结论

- **状态**：**DONE**（本地提交；未 push / 未开 PR / 未合并 / 未动生产）
- **日期**：2026-12-27（UTC）
- **worktree / 分支**：`…/.worktrees/r12-f1` / `fix/v152-r12-f1-ont09-concurrency`
- **基线**：`fe2fe77e`（= R12 冻结候选 `origin/main`）
- **提交**：`1171ac86`（test）、`869aff6a`（fix）、docs 提交见 `git log -1`
- **迁移**：无新增 / 无修改（head 仍 `0233`）
- **测试文件**：未新增文件；在既有 `backend/app/tests/integration/test_v152_r4_batch_recovery.py` 内新增 **3 个节点**（交 B5：需按新基线重算）

## 1. 根因（已复现证实，非仅有猜想）

CI #1029 失败 `TestR4Concurrency::test_同摘要并发确认幂等不重复` 的实际 409 来自**两条**真实并发交错路径：

1. **预检跨域误报（CI 实际命中）**
   - `backend/app/services/ontology_import_service.py` 原 `_applyParsed` 在解析目标键**之前**调用 `assertPreflightOk(session, actor, draftInputs)`；
   - `backend/app/services/ontology_import_policy.py::assertPreflightOk` 调 `preflightItems(session, draftInputs)`，未传 `excludeDraftKey`；
   - `preflightItems` → `draft_batch_context.analyzeDraftBatch` → `_otherDraftClassOwners`（`draft_batch_context.py:137-153`）把先到请求 A 刚提交的同键草稿视为「另一未发布草稿占用」⇒ `raiseForBatchIssue` 抛 409 `CROSS_DOMAIN_REFERENCE`，`details.otherDraftKey` 恰为 B 自己的目标键（`draft_batch_context.py:209-232`）。
   - 本地 12 次复现 2 次失败，失败响应体与 CI 完全一致：`[201, 409]` + `otherDraftKey == 自身 draftKey`。
2. **`openDraft` 既有行 → DraftError 绕过幂等收敛**
   - 两请求都过 `_earlyIdempotent` / 预检 / `_resolveTargetKey`（查无行）；A 提交后，B 进入 `draft_change_service.openDraft`（`draft_change_service.py:453`）的 `_loadItems` 看到已有行，抛 `DraftError`（`ConflictError` 子类，非唯一索引异常）；
   - 原 `_openDraft` 的 `except DomainError` 直接写 REJECT 审计并重抛 ⇒ 409「不允许 重复建草稿」，没有走后面只处理 `Exception`（唯一索引 `ix_knowledge_draft_change_group` 冲突）的幂等收敛分支。

## 2. 修复摘要

- `ontology_import_service.py`：
  - 目标键解析提前到预检之前；`_resolveAndCreate` 以 `excludeDraftKey=key` 调预检，仅排除**本请求自身目标键**（同摘要并发先到者在同键上的行不再误报跨域；其他批次/其他键冲突照旧报）。
  - 抽出 `_convergeConcurrentExisting`：回滚后回读目标键行；同摘要且状态非 `REVOKED/REJECTED` ⇒ `_existingResult`（200 幂等，不写 REJECT）；摘要不同或状态非法 ⇒ `keyConflict` 409 `ONT09_DRAFT_KEY_CONFLICT`；无行 ⇒ 返回 `None`。
  - `_openDraft` 的 `except DomainError` 与 `except Exception` **共用**该收敛；无行时 DomainError 仍写 REJECT 审计并原样重抛（`_recordDomainReject`），Exception 仍走 `_openFailed` 409 `ONT09_DRAFT_UPSTREAM_FAILED`。
  - `draft_change_service.openDraft` 的对外 409 语义**未改**（无代码改动）。
- `ontology_import_policy.py`：`assertPreflightOk` 新增可选关键字 `excludeDraftKey` 透传 `preflightItems`。

## 3. 测试结论

| 阶段 / 套件 | 用例数 | 退出码 | 说明 |
|---|---:|---:|---|
| RED（修复前）`TestR4Concurrency` | 3 failed / 1 passed | 1 | 预检竞态 `[201,409]`（CROSS_DOMAIN_REFERENCE，otherDraftKey=自键）、开草稿竞态 `[201,409]`（DraftError）、不同摘要同键缺 `ONT09_DRAFT_KEY_CONFLICT` |
| 修复前既有并发用例复现 | 12 次中 2 次失败 | — | 与 CI `[201,409]` 同响应体 |
| GREEN `TestR4Concurrency` | 4 passed | 0 | 同摘要两请求 `200+201`（created True/False、idempotent False/True）、单组草稿行、单 release、单 CREATE 审计；不同摘要同键 `[201,409]` + REJECT |
| `test_v152_r4_batch_recovery.py` 全文件 | 11 passed | 0 | 含原有用例与新增 3 用例 |
| 相关 5 文件（ONT-09 apply / INT-02 draft / ONT-09 preview / INT-02 projection / semantic draft） | 52 passed | 0 | 真实 PG + 完整 API 链路 |
| 相关单测 2 文件（`test_v15_int02_draft.py`、`test_v15_ont_09_templates.py`） | 50 passed | 0 | |
| 原偶发用例连续 10 次 | 10/10 passed | 0 | `test_同摘要并发确认幂等不重复` |

命令与退出码明细见 `verification.md`。

## 4. 新增测试节点（交 B5）

均在既有 `backend/app/tests/integration/test_v152_r4_batch_recovery.py` 的 `TestR4Concurrency` 内：

- `TestR4Concurrency::test_同摘要并发_预检竞态仍幂等`（line 859）
- `TestR4Concurrency::test_同摘要并发_开草稿撞既有批次仍幂等`（line 875）
- `TestR4Concurrency::test_不同摘要同键并发仍拒绝`（line 891）

未新增测试文件（不在新分片内）；**节点数 +3 integration**，请 B5 合并后统一重算 `baseline.csv` 并复核 0 轮转/差异证明。

## 5. 交接件

- 归档：`Harness/changes/2026-12-27-v152-r12-f1/`（`summary.md`、`verification.md`、`rollback.md`、`baseline.md`）
- 下游：R12.F1 关闭条件满足（真实失败已修，测试只增不减、断言未放宽）；R12.F2 三轮完整 CI 与 F3 基线重算由 B5/D 在合并后执行。
