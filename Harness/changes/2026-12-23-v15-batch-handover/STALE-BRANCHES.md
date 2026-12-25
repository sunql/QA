# 5 个历史未合并分支的处置（2026-12-25 逐个试合并，判据 = 「无冲突且不引入回退」）

| 分支 | 提交数 | 试合并 | 内容是否已在 main | 处置 |
|---|---|---|---|---|
| `docs/v13-handover` | 2 | ✅ **无冲突** | 否（V1.3 交接记录文档） | ⛔ **不合并**（2026-12-25 用户决定：**不合并、只保留分支** ⇒ 避免再向 main 推 commit 触发一轮 CI） |
| `sunql-patch-1` | 1 | ✅ 无冲突 | 否 —— 但它把 README 标题**硬编码**为「企业通用AI平台」 | ⛔ **不合并**：main 已有**品牌参数化**（`app/services/branding_service.py` + `api/v1/branding.py`，SSOT=`system_config`）⇒ 再合一个硬编码标题会与参数化**方向相反**、造成品牌漂移 |
| `feat/p009-joint-ci` | 21 | ❌ **有冲突** | 部分（`git cherry` 仅 1 条 `-`） | ⛔ **不合并**（用户指令：无冲突才合）。冲突面：`backend/app/domain/models.py`、`api/v1/session.py`、`api/v1/session_guard.py`、`.github/ci-core-test-set.json` ⇒ 全是 V1.5 已大改的核心文件 |
| `feat/p103-t04-metric-version` | 6 | ❌ **有冲突** | 部分（`528d40ac` 已在） | ⛔ **不合并**。冲突面：`domain/models.py`、`domain/wiki_models.py`、`services/chat_context.py`、`services/chat_service.py` |
| `feat/a4-0-approval-subject-key` | 33 | ⚠ **迁移插链风险** | 32/33 已在（0156/0157/0158 等迁移均在 main） | ⛔ **不合并**：该分支含 main 上**缺失**的迁移 **`0159_approval_task_subject.py`**，而 main 的迁移链是 `0158 → 0160`（**跳过 0159**）⇒ 合入会让 0159 插进链中间 ⇒ 必须改 `0160` 的 `down_revision` ⇒ ⚠ **改动历史迁移的 down_revision 会使已升级过的环境版本链对不上**（见记忆「中途插入迁移会被静默跳过」）。⇒ 若确实需要该能力，**正确做法是改号为一个末尾增量迁移（如 0233）+ 逐条重放 ALTER**，**不是**回插 0159 |

## 结论（2026-12-25 用户裁决：**全部保留、不合并**）
- ⛔ **实际合并：无**。5 个分支**全部保留**（含本可无冲突合并的 `docs/v13-handover`）—— 理由：合并会向 main 推 commit 触发一轮 CI，收益（2 个文档提交）不足以换这次排队成本。
- ⛔ 其余 4 个：**有冲突 / 与品牌参数化方向相反 / 会插断迁移链** ⇒ 同样**保留**（等需要时单独处理）。
- 判据记录方式：在 `.worktrees/merge-try` 临时 worktree 里 `git merge --no-ff` 实测（冲突即 `git merge --abort` 回退）⇒ **未改动 main**。
