# 变更：v14-wiring 上游契约接线消费线（ONT-04 ↔ C4 / ONT-05 ↔ C4+执行上下文 / P1-10 ↔ P1-08）

- **日期**：2026-12-20
- **作者**：Claude（接线消费线执行）
- **Phase**：V1.4 · 接线消费线（batch47）
- **工作区 / 分支**：`.worktrees/v14-wire` / `fix/v14-batch47-wiring`，基线 `58b3d15c`（= 最新 main）
- **性质**：**只接线，不扩权**。不改表结构、不建第二套版本体系、不新增权威表。

---

## 0. 接线点总表（接线前 / 接线后 / 开关关时 / 验收节点）

| # | 接线点 | 上游契约（权威方） | 接线前行为 | 接线后行为 | 开关关时的行为 | 验收节点 |
|---|---|---|---|---|---|---|
| **W1** | ONT-04.T04 指标解释 ← **C4（P1-04）** | `p1-04/c4/v1`；`compileRuntimeControlledQuery`；`SemanticVersionRef`（复用 ONT-03 `semantic_release`） | `c4.available=false`、`reason="C4_NOT_DELIVERED"`、`semanticVersion=null`、`source="LEGACY_PENDING_DELIVERY_QUERY"`；单位/粒度/过滤/时间窗全部取 legacy | C4 编译成功 ⇒ `c4.available=true`、`semanticVersion` / `semanticReleaseId` / `semanticManifestHash` / `semanticBaseReleaseId` 取自 **ACTIVE 发布行**；单位、粒度、受控过滤、时间窗、生效组织、脱敏列、`queryHash`、来源全部取自 C4 计划；C4 失败 ⇒ `c4.available=false` + **C4 稳定原因码**（不编造版本、不静默吞错） | `ENABLE_SEMANTIC_QUERY=false`（默认）⇒ **完全不调用 C4**，响应逐字段与接线前一致（既有断言不改） | V1 开关关=旧行为；V2 开关开+C4 可用=消费；V3 开关开+C4 不可用=诚实降级；V4 越权/越组织仍 fail-closed |
| **W2** | ONT-05 版本快照 ← **语义发布版本（P1-04 / ONT-03）** | `resolveSemanticVersionRef` → `semantic_release`（`version` / `manifest_hash` / `base_release_id`） | `versions.semanticVersion="ONT05-SANDBOX-V1"`（**硬编码占位**，`app/domain/semantic_version.py` 明文要求不得自造版本号） | 解析到 ACTIVE 发布 ⇒ `semanticVersion=<发布版本>` + `semanticReleaseId` / `semanticManifestHash` / `semanticBaseReleaseId` / `semanticVersionSource="SEMANTIC_RELEASE"` 进入版本快照 ⇒ 进入意图摘要 ⇒ 进入授权凭据与幂等摘要 | 无独立开关；`ENABLE_ONTOLOGY_ACTIONS=false`（默认）⇒ 整组 404（既有行为）。开关开但库中无 ACTIVE 发布 ⇒ 保留占位**并显式标注** `semanticVersionSource="SANDBOX_PLACEHOLDER"` + 原因码（不伪装成发布版本） | V5 无发布⇒占位+标注（既有 ONT-05 断言不破）；V6 有 ACTIVE 发布⇒真实版本进入摘要/授权/执行 |
| **W3** | ONT-05 执行标识 ← **执行上下文（P1-06 / A02）** | `ExecutionContext.executionId / stepId / attempt`（`execution_context.py`）；`AgentToolContext` 五字段（`execution_id` / `run_id` / `step_id` / `attempt` / `organization`） | `execution_id = newId()`（**自造**）；响应无 `stepId` / `attempt` / `organization` | `execution_id` 取 **A02 执行号**（同一执行上下文内重试复用同号；无上下文时新生成 UUID）；响应新增 `stepId` / `attempt` / `organization`（组织由服务端身份解析，**不接受客户端入参**） | 同 W2（整组 404） | V7 带执行上下文⇒响应回同一 executionId/stepId/attempt/organization；V8 沙箱硬门禁与零业务写入/零外发断言不变 |
| **W4** | P1-10 委托授权 ← **P1-08 应用清单** | `UnconfiguredDelegationResolver`（P1-10，默认 fail-closed） | fail-closed 占位（无可用应用清单） | — | — | **跳过（阻塞）**：`Harness/changes/2026-12-20-v14-p108/` **不在 main**（`git log --all` 无 P1-08 提交）⇒ 无应用清单可对接，**不凭空造一份** |

---

## 1. 任务分解

| T | 任务 | 状态 | 判据 |
|---|---|---|---|
| T1 | ONT-04 指标解释消费 C4（服务层接线 + DTO 加性扩展） | ✅ 完成 | V1–V4 |
| T2 | ONT-05 语义版本接 P1-04（复用 ONT-03 发布版本） | ✅ 完成 | V5–V6 |
| T3 | ONT-05 执行上下文接 P1-06/A02 | ✅ 完成 | V7–V8 |
| T4 | P1-10 委托授权对接 P1-08 | ⛔ **跳过（真实阻塞）** | P1-08 未合入 main |
| T5 | 归档六件套 + CI 基线影响登记 | ✅ 完成 | `summary.md` / `rollback.md` |

---

## 1.1 迁移号编排（0222 归 P1-08，本包 0223 依赖其先合）

| 项 | 事实 |
|---|---|
| 撞号 | P1-08 的 PR #270 新增 `0222_ai_applications.py`（`revision="0222"`, `down_revision="0221"`），与本包原 `0222_v14_wiring_execution_context.py` 同号 ⇒ 合并后两个 head |
| 裁决 | **P1-08 保持 `0222`**（先合入 main）；**本包改为 `0223`**（`down_revision = "0222"`） |
| 合并后链 | `0223`（本包）→ `0222`（P1-08）→ `0221`（ONT-05）⇒ 单 head |
| 本地基线 | 无 `0222` ⇒ `alembic upgrade head` 必然 `KeyError: '0222'`（**编排顺序**问题，非本包缺陷）；**未伪造 `0222`** ⇒ 改用静态校验 |
| 复跑条件 | **#270 合入 main → rebase 本分支 → 跑全套**；已有实测数据（121 / 61 / 183 / 97 passed）沿用，**未因改号篡改断言** |

迁移文件：`backend/alembic/versions/0223_v14_wiring_execution_context.py`
（`revision = "0223"`，`down_revision = "0222"`；只加 `step_id` / `attempt` 两列，零数据写入）。

## 2. 硬约束遵守登记

| 约束 | 落地方式 |
|---|---|
| 不新建第二份权威表 / 第二套语义版本体系 | W1/W2 全部复用 P1-04 `semantic_version_ref` → ONT-03 `semantic_release`；本包**只加列不建表**（迁移 `0223`，见 §1.1） |
| 不让前端传入的角色/组织/数据源成为授权依据 | W1 的 `orgCodes` 仅作**请求侧收窄**（C4 与服务端可见组织取交集，越权 ⇒ 403 `c4_org_forbidden`）；C4 的身份/组织/来源全部由服务端 `CurrentUser` 推导；W3 的 `organization` 由服务端身份解析 |
| 既有开关默认关 ⇒ 行为等价旧路径 | W1：`ENABLE_SEMANTIC_QUERY` 默认关 ⇒ 不调用 C4，响应逐字段一致（V1 断言） |
| 通用动作仍只在隔离沙箱 | W2/W3 未改 `ont05_policy.assertSandboxEnabled`（开关 + `APP_ENV=test` + `qa_metadata_test*` 三条件）与 `READ_ONLY_HANDLER_REFS` |
| 采购只做脱敏只读演示 | 本包**未**触碰催交/发送/ERP 写回/生产变更/推送/合并 |
| 不代签 G1/G2/G3；不把模拟结果计入 G3 | 未做；ONT-05 模拟结果仍只在隔离账本 |
| 未知写 `unknown` 不写 0 | W1 C4 不可用时写 `c4.available=false` + 原因码；`semanticVersion=null`；不写 0 |
| 只修已复现/已确认的缺口 | 仅接线，不重构无关代码 |
