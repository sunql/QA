# 变更：v14-wiring 上游契约接线消费线 — Baseline（接线前状态）

- **日期**：2026-12-20
- **工作区 / 分支**：`.worktrees/v14-wire` / `fix/v14-batch47-wiring`
- **基线提交**：`58b3d15c`（= 最新 `main`；「第五次重算 CI 基线」提交）
- **性质**：**只接线，不扩权**。不改表结构语义、不建第二套权威表 / 版本体系。

---

## 1. 上游交付（已在本基线上，均已归档）

| 上游 | 归档目录（worktree 内） | 关键契约 |
|---|---|---|
| P1-04 | `Harness/changes/2026-12-20-v14-p104/`（`C4-contract.md`） | C4 受控查询契约 `p1-04/c4/v1`；端点 `POST /api/v1/semantic/query/plan`；开关 `ENABLE_SEMANTIC_QUERY`（默认关）；稳定原因码 `c4_*`；语义版本复用 ONT-03 发布版本 |
| P1-06 | `Harness/changes/2026-12-20-v14-p106/`（`contract.md`） | 工具协议 / 执行上下文 `execution_id` / `run_id` / `step_id` / `attempt` / `organization`；租约与取消恢复 |
| ONT-04 | `Harness/changes/2026-12-20-v14-ont04/` | 4 个只读端点；开关 `ENABLE_OBJECT_KNOWLEDGE`（默认关）；**T04 指标解释标 `c4.available=false` / `semanticVersion=null`** |
| ONT-05 | `Harness/changes/2026-12-20-v14-ont05/` | 隔离沙箱；C6 试算 / 授权 / 执行；**版本快照暂用 `ONT05-SANDBOX-V1`**，未接 P1-04 语义版本与 P1-06 执行上下文 |
| P1-10 | `Harness/changes/2026-12-20-v14-p110/` | 开放 API / MCP；`UnconfiguredDelegationResolver` 默认 fail-closed |
| ONT-03 | `Harness/changes/2026-12-17-v14-ont03/` | 语义发布版本体系（`semantic_release` / `base_release_id`） |

## 2. 接线缺口（基线上的**已确认**事实）

| # | 缺口 | 基线证据 |
|---|---|---|
| G1 | ONT-04.T04 指标解释**不消费 C4** | `backend/app/services/object_metric_service.py` 恒置 `C4Availability(available=False, reason="C4_NOT_DELIVERED")` 与 `semantic_version=None`；`backend/app/services/object_instance_service.py:97` `C4_NOT_DELIVERED_REASON = "C4_NOT_DELIVERED"` |
| G2 | ONT-05 语义版本是**硬编码占位** | `backend/app/services/ont05_policy.py:19` `SEMANTIC_VERSION = "ONT05-SANDBOX-V1"`，被 `buildVersions` / `buildIntentSummary` 直接写死 |
| G3 | ONT-05 执行标识是**自造**的 | `backend/app/services/ont05_dry_run_service.py` `executionId = newId()` / `runId = newId()`，与 A02 执行上下文无关联 |
| G4 | P1-10 委托授权无实现可接 | `backend/app/api/v1/open_api.py:9` 注明「P1-08 未开工 ⇒ 默认 `UnconfiguredDelegationResolver`」；**P1-08 未合入 main**（见 §4） |

## 3. 接线前后的行为差异一览

| 面 | 接线前 | 接线后 | 开关关时 |
|---|---|---|---|
| ONT-04 指标解释 `c4` | `available=false` / `reason=C4_NOT_DELIVERED` / `contractVersion=null` | C4 编译成功 ⇒ `available=true` + 发布版本标识 + 单位 / 粒度 / 过滤 / 时间窗 / 生效组织 / 脱敏列 / `queryHash`；失败 ⇒ `available=false` + **C4 稳定原因码** | **完全不变**（不调用 C4，响应逐字段一致） |
| ONT-04 指标解释 `semanticVersion` | 恒 `null` | C4 可用 ⇒ 发布版本号（如 `2026.12.20-w1`）；否则仍 `null` | 恒 `null`（不变） |
| ONT-05 `versions.semanticVersion` | 恒 `ONT05-SANDBOX-V1` | 有 ACTIVE 发布 ⇒ 发布版本号；无 ⇒ 占位串 **+ 显式来源标注** | `ENABLE_ONTOLOGY_ACTIONS` 关 ⇒ 整组 404（不变） |
| ONT-05 `versions` 新增键 | — | `semanticReleaseId` / `semanticManifestHash` / `semanticBaseReleaseId` / `semanticVersionSource` / `semanticVersionReason` | 同上 |
| ONT-05 `executionId` | `newId()`（自造） | A02 执行上下文执行号（无上下文时服务端新生成） | 同上 |
| ONT-05 响应 | 无 `stepId` / `attempt` / `organization` | 补齐（服务端派生） | 同上 |
| ONT-05 账本 | `ont05_intent` / `ont05_run` 无步骤号 / 尝试号 | 迁移 `0223`（`down_revision="0222"`）补 `step_id` / `attempt` 两列 | 同上 |

## 3.1 基线上的迁移 head 与本包迁移号编排

| 项 | 值 |
|---|---|
| 基线（`58b3d15c`）的 alembic head | `0221`（ONT-05 隔离沙箱表） |
| 本包迁移 | `0223_v14_wiring_execution_context.py`（`revision="0223"`, `down_revision="0222"`） |
| `0222` 归谁 | **P1-08**（PR #270 的 `0222_ai_applications.py`，`revision="0222"`, `down_revision="0221"`）⇒ 本包**让号**，避免两个 head |
| 合并后链 | `0223` → `0222` → `0221` ⇒ 单 head |
| 本基线的后果 | 本地**没有 `0222`** ⇒ `alembic upgrade head` 报 `KeyError: '0222'`（**编排顺序**问题，不是本包缺陷）；**未伪造 `0222`**，改号后以**静态校验**替代（见 `verification.md` §2.6） |

## 4. P1-08 合入状态核实（W4 前置条件）

```
$ ls Harness/changes/ | grep -iE "p108|p1-08"
（无输出 —— 归档目录不在 main 上）

$ git merge-base --is-ancestor 6ded7822 HEAD ; echo $?
1                                   # P1-08 归档提交不是 HEAD 的祖先

$ git branch -a --contains 6ded7822
  feat/v14-p1-08
  fix/v14-p108-frontend-coverage
  remotes/origin/feat/v14-p1-08

$ git ls-tree --name-only 6ded7822 Harness/changes/ | grep p108
  Harness/changes/2026-12-20-v14-p108
```

⇒ P1-08 **只存在于分支 `feat/v14-p1-08`**，**未合入 main** ⇒ **W4 跳过**，
不凭空造一份应用清单（详见 `summary.md` §4）。

## 5. 基线回归（接线前，作为对照）

| 套件 | 命令 | 结果 |
|---|---|---|
| ONT-04 单测 | `pytest app/tests/unit/test_v14_ont04_query_contract.py` | 16 passed |
| ONT-05 单测 | `pytest app/tests/unit/test_v14_ont05_policy.py` | 17 passed |
| ONT-04 集成 | `pytest app/tests/integration/test_v14_ont04_{instances,knowledge_evidence}.py` | 18 passed |
| ONT-05 集成 | `pytest app/tests/integration/test_v14_ont05_{sandbox,idempotency}.py` | 26 passed |
| P1-04 单测 | `pytest app/tests/unit/test_v14_p104_{contract,runtime}.py` | （同接线后，见 `verification.md`） |
