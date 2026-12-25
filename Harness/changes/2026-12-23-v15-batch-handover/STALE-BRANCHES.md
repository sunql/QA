# 历史未合并分支处置台账（V1.5 批次收尾时逐个实试合并的结论）

> **处置方针（2026-12-25 用户裁决，适用全部历史未合并分支）**
>
> 1. **一律不合并**（含无冲突的）—— 避免向 main 推 commit 触发额外 CI 排队。
> 2. **合并前必须先判「目标功能是否已在 main」**：
>    - 功能**不在** main ⇒ 才谈合并，且必须同时满足：无冲突 + 不改 `ci-core-test-set.json` + 不插断迁移链 + 跑测试；
>    - 功能**已在** main ⇒ 合并**无收益**，只是把后续加固覆盖回旧版 ⇒ **不合并**。
> 3. **日后确需其中某个特性 ⇒ 在 main 上按当前契约重做增量（配新测试）**，**不是**合并旧分支。
>    - 旧分支只作**需求参考**（看它当初想解决什么），不作为代码来源。
>    - 涉及历史表结构变更 ⇒ 一律**新增末尾增量迁移**（如 0233+），**禁止**回插中间编号
>      （回插会让已升级环境版本链错位 ⇒ 该迁移被静默跳过）。
> 4. ⚠️ `git merge-base --is-ancestor` 对 **squash merge** 无效（分支 commit 不是 main 祖先）
>    ⇒ 判「是否已在 main」要用 **patch-id（`git cherry`）+ 功能标记（迁移/表/字段）** 双证。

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

## 附：两个冲突分支的冲突明细与功能影响（2026-12-25 查实）

### `feat/p009-joint-ci`（21 提交）—— 19+ 文件冲突
**冲突面（全是权限与问答链路核心）**：`api/v1/session.py`、`api/v1/session_guard.py`、`domain/models.py`、`domain/schemas.py`、
`services/chat_context.py`、`services/data_access_guard.py`、`services/data_permission_resolver.py`、
`services/document_index_publish_service.py`、`services/document_index_run_open.py`、`services/history_visibility.py`、
`services/messages_zh.py`、`services/pdf_export_service.py`、`services/policy_decision_recorder.py`、
`services/rag_qa_service.py`、`services/rag_service.py`、`services/sensitive_access_gate.py`、
`services/session_fork_service.py`、`services/session_history_service.py`、`.github/ci-core-test-set.json`

**其功能是否已在 main**：**是** —— 核心特性「把权限判定指纹随消息落库，回放时与当前指纹比对」= 迁移
`0209_session_message_dependency_snapshot`（`policy_fingerprint` 字段）**已在 main**。

**合并的功能影响**：⚠️ **不是补功能，是回退**。这些文件在 V1.3 之后被 V1.4/V1.5 反复重写与加固
（撤权后历史重验 #269、敏感访问门加严、权限指纹版本化 `policyVersion`、文档索引发布/运行的并发与幂等修复），
合并旧分支会把这些**新加固覆盖回旧版**；另改 `.github/ci-core-test-set.json` ⇒ **分片构成变化 ⇒ CI 基线失效**。

### `feat/p103-t04-metric-version`（6 提交）—— 9 文件冲突
**冲突面（全是证据与执行号链）**：`domain/models.py`、`domain/wiki_models.py`、`services/chat_context.py`、
`services/chat_service.py`、`services/chat_stream_query.py`、`services/claim_evidence_service.py`、
`services/evidence_record_service.py`、`services/execution_recorder.py`、`tests/unit/test_evidence_metric_result.py`

**其功能是否已在 main**：**是** —— 迁移 `0210_evidence_execution_link`、`0211_claim_evidence_binding`
（结论↔证据多对多绑定，ORM 已在 `domain/wiki_models.py`）**都在 main**。

**合并的功能影响**：⚠️ 同样是**回退**。直接证据：`wiki_models.py` 相对 main 是 **+2 / −68 行**
⇒ 该分支版本**比 main 旧 68 行**（main 后来加的内容会被它删掉）。合并会回退
「数字↔指标版本」「结论↔证据多对多绑定」「执行号写入链」在 V1.4/V1.5 的后续演进
（#271 执行上下文投影、#274 关联有效期、#294 执行上下文接线等）。

### 结论与建议
- 两个分支的**目标功能都已在 main**；冲突全部源于**同一批文件被后续多轮重写**，不是「main 缺东西」。
- ⇒ 合并 = **功能倒退风险 + CI 基线失效**，**无功能收益** ⇒ 不合并（已裁决保留）。
- 若日后确实需要其中某个特性 ⇒ 正确做法是**在 main 上按当前契约重做增量**（+ 新测试），**不是**合并旧分支。
