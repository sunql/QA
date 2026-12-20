# 变更：v14-wiring 上游契约接线消费线（ONT-04 ↔ C4 / ONT-05 ↔ C4+执行上下文 / P1-10 ↔ P1-08）

- **日期**：2026-12-20
- **作者**：Claude（接线消费线执行）
- **Phase**：V1.4 · 接线消费线（batch47）
- **工作区 / 分支**：`.worktrees/v14-wire` / `fix/v14-batch47-wiring`
- **基线**：`58b3d15c`（= 最新 `main`）
- **提交**：`f7bd123e`（W1）· `7795f400`（W2 / W3）· 归档提交（本提交）
- **迁移版本**：`0223_v14_wiring_execution_context.py`（`revision = "0223"`，`down_revision = "0222"`）
  ⚠️ **迁移号编排**：`0222` 归 **P1-08**（PR #270 的 `0222_ai_applications.py`，先合入 main）；
  本包让号到 `0223` ⇒ 合并后链为 **0223 → 0222 → 0221（单 head）**。
  **本包依赖 #270 的 0222 先行合入**（详见 §5.4）
- **性质**：**只接线，不扩权**；三个上游开关全部默认关 ⇒ 未显式打开时行为与接线前一致。

---

## 1. 三项接线任务结论

| # | 接线点 | 结论 | 依据 |
|---|---|---|---|
| **W1** | ONT-04.T04 指标解释 ← **C4（P1-04）** | ✅ **完成** | `backend/app/services/object_metric_c4.py`（新）+ `object_metric_service.py` 接线 + `C4Availability` 加性扩展；V1–V4 集成用例全绿 |
| **W2** | ONT-05 版本快照 ← **语义发布版本（P1-04 / ONT-03）** | ✅ **完成** | `backend/app/services/ont05_semantic.py`（新）；版本快照改引 `semantic_release`；无发布时**显式标注占位来源与原因** |
| **W3** | ONT-05 执行标识 ← **执行上下文（P1-06 / A02）** | ✅ **完成** | `backend/app/services/ont05_execution_context.py`（新）+ 迁移 `0223`（补 `step_id` / `attempt` 两列）；`executionId` 不再自造 |
| **W4** | P1-10 委托授权 ← **P1-08 应用清单** | ⛔ **跳过（真实阻塞）** | P1-08 **未合入 main**（只在 `feat/v14-p1-08` 分支）⇒ 无权威应用清单可接；**不凭空造一份** |

### W4 阻塞详情（如实登记）

```
$ ls Harness/changes/ | grep -iE "p108|p1-08"      → （无输出）
$ git merge-base --is-ancestor 6ded7822 HEAD        → 1（非祖先 ⇒ 未合入 main）
$ git branch -a --contains 6ded7822                 → feat/v14-p1-08 / fix/v14-p108-frontend-coverage
$ git ls-tree --name-only 6ded7822 Harness/changes/ | grep p108
  Harness/changes/2026-12-20-v14-p108
```

- P1-10 的 `UnconfiguredDelegationResolver` **保持默认 fail-closed**（未配置 ⇒ 拒绝委托）；
- **不新建应用清单表**：凭空造 = 第二份权威表，且绕开 P1-08 的发布 / 灰度 / 禁用治理；
- **复跑条件**：P1-08 合入 main 后，按 P1-10 `summary.md` 的「后续负责包」重跑
  C02 / C03 / C04 / C09 与 T07（真实双应用 + 客户端撤销联验）。

---

## 2. 接线前后行为差异（摘要）

| 面 | 接线前 | 接线后 | 开关关时 |
|---|---|---|---|
| ONT-04 指标解释 `c4` | `available=false` / `reason=C4_NOT_DELIVERED` | C4 可用 ⇒ `available=true` + 发布版本标识 + 单位 / 粒度 / 过滤 / 时间窗 / 生效组织 / 脱敏列 / `queryHash`；不可用 ⇒ `available=false` + **C4 稳定原因码** | **逐字不变** |
| ONT-04 `semanticVersion` | 恒 `null` | 发布版本号（不可用时仍 `null`） | 恒 `null` |
| ONT-05 `versions.semanticVersion` | 恒 `ONT05-SANDBOX-V1`（自造占位） | 发布版本号；无发布 ⇒ 占位 **+ `semanticVersionSource=SANDBOX_PLACEHOLDER` + 原因码** | 整组 404（不变） |
| ONT-05 `executionId` | `newId()` 自造 | A02 执行上下文执行号（无上下文 ⇒ 服务端新生成） | 整组 404（不变） |
| ONT-05 响应 / 账本 | 无 `stepId` / `attempt` / `organization` | 响应补齐；账本新增 `step_id` / `attempt` 两列（迁移 `0223`） | 整组 404（不变） |

详细设计见 `design.md`；接线前基线见 `baseline.md`。

---

## 3. 硬约束遵守登记

| 约束 | 落地方式 | 验证 |
|---|---|---|
| 不新建第二份权威表 / 第二套语义版本体系 | 语义版本一律经 P1-04 `resolveSemanticVersionRef` → ONT-03 `semantic_release`；C4 DTO 直接复用 `controlled_query_schemas`；迁移只**加列**不建表 | `design.md` §2–§4；`alembic heads` 单 head |
| 前端传入的角色 / 组织 / 数据源不得成为授权依据 | C4 的身份 / 组织 / 来源全部由服务端 `CurrentUser` 推导；`orgCodes` 只作**请求侧收窄**（越权 ⇒ `c4_org_forbidden`）；ONT-05 的 `organization` 由服务端身份解析 | V4 用例（越权组织被拒）；C6 DTO `extra="forbid"` 未变 |
| 既有开关默认关 ⇒ 行为等价旧路径 | `ENABLE_SEMANTIC_QUERY` 关 ⇒ **不调用 C4**，响应逐字段一致 | V1 用例（逐字段断言 + warnings 文案逐字断言） |
| 通用动作仍只在隔离沙箱内 | `assertSandboxEnabled()`（开关 + `APP_ENV=test` + `qa_metadata_test*`）与 `READ_ONLY_HANDLER_REFS` 一字未改 | V8 用例（探针：零真实业务增量 / 零外发 / 模拟处理器仅隔离账本） |
| 采购只做脱敏只读演示 | 本包**未**触碰催交 / 发送 / ERP 写回 / 生产变更 / 推送 / 合并 | V8 + ONT-05 既有探针套件全绿 |
| 不代签 G1 / G2 / G3；模拟结果不计入 G3 | 未做；ONT-05 模拟结果仍只在 `ont05_simulation_result` 隔离账本 | 本包无签署动作 |
| 未知写 `unknown` 不写 0 | C4 不可用 ⇒ `available=false` + 原因码、`semanticVersion=null`；语义版本无发布 ⇒ 显式占位 + 原因码 | V3 / V5 用例 |
| 只修已复现 / 已确认的接线缺口 | 仅接线，未重构无关代码；改动文件清单见 §5 | `git diff` 逐文件核对 |

---

## 4. 已知取舍与真实阻塞

| 项 | 说明 |
|---|---|
| **C4 只编译不执行** | P1-04 交付的是**编译端点**（`rows=[]` / `total=null`）；「授权查询服务执行同一编译结果并回填 rows」尚未交付 ⇒ ONT-04 的**汇总数值仍来自 legacy 构形**，C4 只提供语义层（版本 / 粒度 / 单位 / 过滤 / 时间窗 / 组织 / 脱敏）。响应里 `source` 恒为 `LEGACY_PENDING_DELIVERY_QUERY`（如实标注汇总来源），语义层在 `c4.*` |
| **legacy 过滤无法全部用 C4 表达** | 逾期口径（`overdueOnly` / `minOverdueDays`）与无法解析出语义属性的过滤 ⇒ 登记在 `c4.unmappedLegacyFilters`（**不静默丢弃、不猜属性名**） |
| **ONT-05 占位语义版本** | 沙箱内通常没有任何语义发布 ⇒ 保留占位串但**显式标注**来源与原因；不谎称发布版本 |
| **W4 阻塞** | P1-08 未合入 main（详见 §1） |
| **未部署生产** | 未 push / 未开 PR / 未合并；未触碰共享库 |

---

## 5. 改动文件清单

### 5.1 新增

| 文件 | 说明 |
|---|---|
| `backend/app/services/object_metric_c4.py` | **W1** C4 消费适配层（投影，不复制契约） |
| `backend/app/services/ont05_semantic.py` | **W2** 语义版本解析（复用 ONT-03 发布版本） |
| `backend/app/services/ont05_execution_context.py` | **W3** A02 执行上下文投影 |
| `backend/alembic/versions/0223_v14_wiring_execution_context.py` | 迁移 `0223`（`down_revision="0222"`；既有沙箱表补 `step_id` / `attempt` 两列） |
| `backend/app/tests/integration/_v14_wiring_support.py` | 共用夹具（**非** `test_` 前缀 ⇒ 不进 CI 分片） |
| `backend/app/tests/integration/test_v14_wiring_ont04_c4.py` | **新增 integration 文件 1/2** |
| `backend/app/tests/integration/test_v14_wiring_ont05_context.py` | **新增 integration 文件 2/2** |

### 5.2 修改

| 文件 | 说明 |
|---|---|
| `backend/app/services/object_metric_service.py` | 指标解释消费 C4（开关关 ⇒ 旧路径逐字不变） |
| `backend/app/services/object_instance_service.py` | 缓存键纳入实际语义版本（发布版本变化 ⇒ 旧缓存不复用） |
| `backend/app/schemas/object_knowledge.py` | `C4Availability` 加性扩展（复用 C4 DTO 类型） |
| `backend/app/services/ont05_policy.py` | 版本快照新增语义版本六字段；摘要语义版本改取快照 |
| `backend/app/services/ont05_common.py` | `CapabilityContext` 携语义版本；`resolveCapabilityContext` 解析发布版本 |
| `backend/app/services/ont05_dry_run_service.py` | 执行号取 A02 上下文；落 `step_id` / `attempt`；响应补执行标识 |
| `backend/app/services/ont05_execution_service.py` | 响应补 `stepId` / `attempt` / `organization` |
| `backend/app/services/ont05_run_service.py` | 运行详情补执行标识 |
| `backend/app/schemas/ontology_actions.py` | `ActionDecisionRead` / `RunDetailRead` 加性补执行标识 |
| `backend/app/domain/ont05_models.py` | `ont05_intent` / `ont05_run` 补 `step_id` / `attempt` 列 |
| `frontend/src/types/objectKnowledge.ts` | `C4Availability` 类型加性同步（纯类型，运行时零变更） |

### 5.3 CI 面影响（**需重算 CI 基线**）

- **新增 integration 文件 2 个** ⇒ 集成分片（排序后下标 mod 4）轮转 ⇒
  `Harness/changes/2026-12-14-p0-06-batch1/baseline.csv` 的
  `core-suite` 节点分布**需重算**：
  - `backend/app/tests/integration/test_v14_wiring_ont04_c4.py`
  - `backend/app/tests/integration/test_v14_wiring_ont05_context.py`
- 新增 **1 个迁移**（`0223`，`down_revision="0222"`）⇒ #270 合入 main 后，
  `alembic head` 由 `0222` 变为 `0223`；
  迁移相关守卫（`test_orm_schema_ssot` / `test_schema_drift` /
  `test_orm_check_constraints`）**已在改号前的等价迁移（0222→0221）上实测通过**，
  改号后按**静态校验**复核（见 `verification.md` §2.6 / §4）。
- `app/config.py` / `app/main.py` / `app/tests/_testapp.py` / seed 脚本：**未改**
  ⇒ 路由面与配置面不变。
- 前端：`tsc -b` 通过；ONT-04 / ONT-05 前端用例通过（25 passed）。

### 5.4 迁移号编排（0222 归 P1-08，本包 0223 依赖其先合）

| 项 | 事实 |
|---|---|
| 撞号 | P1-08 的 PR #270 新增 `0222_ai_applications.py`（`revision="0222"`, `down_revision="0221"`），与本包原 `0222_v14_wiring_execution_context.py` **同号** ⇒ 两者合并后**两个 head** |
| 裁决 | **P1-08 保持 `0222`**（先合入 main）；**本包让号到 `0223`**，`down_revision = "0222"` |
| 合并后链 | `0223`（本包）→ `0222`（P1-08 #270）→ `0221`（ONT-05）⇒ **单 head** |
| 本地基线 | **没有 `0222`**（#270 未合入 main）⇒ 此刻 `alembic upgrade head` 必然失败（`KeyError: '0222'`），**属编排顺序问题，不是本包缺陷**；**未伪造 `0222`** |
| 本地测试库 | 已复位到「`0221` 之后、无 `0223` 两列」的干净状态 ⇒ #270 合入 + rebase 后 `alembic upgrade head` 会依次应用 `0222` → `0223` |
| 改号后校验 | 改为**静态校验**（AST 字面量 / ORM 一致性 / 表名一致 / ruff），见 `verification.md` §2.6 |
| 复跑条件 | **#270 合入 main 后 rebase 本分支，再跑全套**（unit 121 / integration 61+9 / 语义发布 183）；本包已有的实测数据沿用，**未因改号篡改任何断言** |

⚠️ 若 #270 最终未按 `0222` 合入（例如改号或重排），本包 `down_revision` 需随之调整
（只改 `down_revision` 字面量即可，迁移体不变）。

---

## 6. 归档

- 归档目录：`Harness/changes/2026-12-20-v14-wiring/`
  （`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`）
- 上游归档引用：`2026-12-20-v14-p104`（C4 契约）· `2026-12-20-v14-p106`（P1-06 契约）·
  `2026-12-20-v14-ont04` · `2026-12-20-v14-ont05` · `2026-12-20-v14-p110` ·
  `2026-12-17-v14-ont03`（发布版本）
- 规则：`Harness/rules/测试规范.md`（真实 PG + 完整 API 链路 + 真实数据库对象；
  新增 integration 文件 ⇒ 需重算 CI 基线）
