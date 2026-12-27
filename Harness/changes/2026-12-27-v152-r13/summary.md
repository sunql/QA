# 变更：V1.5.2 R13 · RULE 候选转业务规则草稿

- **日期**：2026-12-27
- **作者**：C4（建模与前端）/ B2（转换契约与测试）
- **Phase**：V1.5.2 第三批增补 · R13（C 线）
- **状态**：in-review（本地分支 `feat/v152-r13`；**未 push / 未开 PR / 未合并 / 未部署**）
- **工作树 / 基线**：`.worktrees/v152-r13` / `feat/v152-r13`；基线 `origin/main = fe2fe77e0ed325085945ef8c921f41dd30149e36`
- **迁移版本**：无（head 仍 `0233`；不新增 / 不修改迁移）
- **关联变更**：B2 `Harness/changes/2026-12-27-v152-rule-01/`（转换契约 `v152-rule01/1.0`）；ONT-08 `Harness/changes/2026-12-27-v152-ont-08/`；C1 `Harness/changes/2026-12-27-v152-int-02/`；前序 A5 异常清单 `Harness/changes/2026-12-27-v152-int-03/artifacts/L2-exceptions.md`（E-1/E-1a/E-1b）
- **MEMORY**：本包不代写全局 memory；交接事实见本目录 `baseline.md` / `summary.md`
- **说明书**：[AI-MODELING-MANUAL.md](../2026-12-23-v15-batch-handover/AI-MODELING-MANUAL.md)（同次提交同步）

## 1. 需求

**背景**：V1.5.2 审计未闭环项 ONT-08.C04 / L2.02（`modeling_review.py:449-459`）：
规则（RULE）候选仍抛 409「B2 审阅契约尚未合入」（提示过期，B2 `from-candidate` 契约已在主线），
前端无 RULE 专用动作（`grep business-rules frontend/src` = 0）；且真实模型（v3 提示）把
`payload.definition` 写成自然语言句子（基线库候选 22/23）⇒ 不可转换。

**验收标准（用户视角、可测量）**：
- 管理员在 RULE 候选详情点「转业务规则草稿」⇒ 复用 `POST /api/v1/business-rules/from-candidate/{candidateId}`（201 `RuleCandidateReviewRead`），刷新可定位原候选（已接受 + `rule:CODE@N`）与规则 `DRAFT`；**只生成规则草稿**（无本体写入 / 无自动审批 / 无发布）；
- 普通接受 / 修改对 RULE 仍 409 且零写入，旧提示替换为专用动作引导；普通用户 403；过期 / 已驳回 / 不存在按实际契约提示且无内部信息泄漏；
- 合法定义可回读；缺定义 / 非法运算符 / 跨域字段 / 自然语言伪定义不生成草稿；模型未给有效定义时前端禁用并提供「重新发起建模」入口；
- 双击 / 并发 / 超时重试 ⇒ 至多一个有效映射（明确冲突 + 已有草稿引用），非 RULE 转换零写入；
- 交 A5 `approved-rules.json`（无业务授权只列空表 + 待办，不代签）；给 R16 规则号/正式版/合法输入/预期差异（草稿不得作为可执行版本）；
- 回退可关闭新增动作 / 回退前端，草稿按原生命周期处置，保留映射审计。

## 2. 设计评审

| 议题 | 方案 A | 方案 B | 方案 C（选定） | 取舍理由 |
|---|---|---|---|---|
| RULE 如何进入规则审阅 | 普通 accept 内联转草稿 | 新增独立端点 | **复用 B2 `from-candidate` + 前端详情专用动作** | 不重写 B2 追踪/审批/发布；保留「普通接受不处理 RULE」防绕过；最小改动 |
| 模型定义缺失 / 非法 | 前端拼定义 / 后端加 patch 接口 | 只报 422 | **v4 提示由 `rule_model` SSOT 渲染契约（修生成点）+ 前端「重新发起建模」入口** | 不伪造样本、不新增接口；同时修复真实模型 v3 的定义形态缺陷 |
| 同 `ruleCode` 并发 | 按名称复用已有草稿 | 唯一约束 + 显式 409 | **唯一约束 + 捕获 `IntegrityError` ⇒ 409 `RULE_REVIEW_DRAFT_EXISTS`；同候选 row lock ⇒ 409 + `draftRef`** | 不把不同候选混成一单；不 500；可回到已有草稿引用 |
| 过期文档来源 | 不检查（admin 可凭 id 转换） | 与 ONT-08 读面同口径 404 | **同口径 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND`** | 与撤权口径一致、不泄露来源坐标；不影响既有表来源样本 |

## 3. 数据模型变更

**无**。不新增 / 不修改表、列、索引、CheckConstraint；不新增 alembic 迁移（head 保持 `0233`）。
复用：`business_rule_set.note`（溯源 JSON）、`modeling_candidate.draft_ref / decision_note / decided_by`、`modeling_candidate_event`。

## 4. 接口契约变更

- **复用不变**：`POST /api/v1/business-rules/from-candidate/{candidateId}`（admin，201 `RuleCandidateReviewRead`，`draftRef=rule:{code}@{version}`，只落 DRAFT）、`GET /{code}/review`、`GET /approved`、审批 / 发布 / 回退；无新增路由。
- **修改（向后兼容）**：
  - `POST /api/v1/ontology-modeling/candidates/{id}/accept`（及 `/modify`）对 RULE 仍 **409 `ONT08_EDIT_NOT_DRAFTABLE`**；`error` 文案替换为专用动作引导（含「转业务规则草稿」/ 端点），`details` 去掉过期 `pendingPackage=RULE-01`、新增 `dedicatedAction`。
  - `POST /api/v1/business-rules/from-candidate/{id}` 错误响应：`RULE_REVIEW_CANDIDATE_NOT_PENDING` 的 `details` 新增 `draftRef`（可为 null）；并发撞唯一约束 ⇒ 409 `RULE_REVIEW_DRAFT_EXISTS`（不再 500）；来源文档过期 / 停用（或缺失）⇒ 404 `RULE_REVIEW_CANDIDATE_NOT_FOUND`（不泄露来源坐标）。
- **建模提示契约**：`PROMPT_VERSION` `ont08-modeling-v3` → **`ont08-modeling-v4`**；新增 RULE `definition` 决策表对象结构（top keys / row keys / condition keys / operators / nullPolicy / severities / per-domain fields，全部从 `rule_model` SSOT 渲染）。

## 5. 实现要点

**后端**
- `backend/app/services/ontology_modeling/modeling_review.py`：RULE 分支 409 提示替换（防绕过不变）。
- `backend/app/services/ontology_modeling/modeling_prompt.py`：`_ruleDefinitionContract()` + `PROMPT_VERSION=v4`。
- `backend/app/services/business_rule/rule_review.py` + `rule_catalog_service.py`：同 code 事务级 advisory lock（`lockCode`）串行化；`IntegrityError` → 409 冲突；`NOT_PENDING.draftRef`；文档来源可见性校验（404）。

**前端**
- `frontend/src/api/businessRules.ts`：`createBusinessRuleFromCandidate(candidateId)`（`silentErrors`，201 契约类型）。
- `frontend/src/pages/discovery/ruleCandidate.ts`：纯判定（`inspectRuleDefinition` / `ruleConvertBlock` / `parseRuleDraftRef` / `ruleStatusLabel`）。
- `frontend/src/pages/discovery/modelingRuleSection.tsx`：RULE 详情专区（「转业务规则草稿」+ 前置禁用原因 + 「重新发起建模」）。
- `frontend/src/pages/discovery/ModelingPanel.tsx`：专用动作弹窗 / 201 映射（规则号 / 版本 / 状态 / draftRef / 候选号）/ 刷新定位 / 忙态 / 失败保留输入 / `actionSeqRef` 丢弃迟到响应 / 重新建模范围预填。
- `frontend/src/pages/discovery/modelingActionModal.tsx`：`rule` 类型；`okButtonProps.loading` 替代 `confirmLoading`（可取消在途）。
- `modelingCandidateDetail.tsx` / `modelingColumns.tsx` / `modelingLabels.ts` / `i18n/zh-CN.ts` / `i18n/en-US.ts`：规则草稿引用旁注、行内提示、错误码中文「怎么办」、双语键对等。
- 说明书：`Harness/changes/2026-12-23-v15-batch-handover/AI-MODELING-MANUAL.md` 同步。

**依赖注入点**：复用 FastAPI `requireAdmin`、B2 `rule_candidate_review_service`、`business_rule_service.stageDraft`；无新开关。

## 6. 测试

- 新增 backend integration（真实 PG + 完整 API 链路，隔离库 `qa_metadata_test_v152_r13`）：
  `backend/app/tests/integration/test_v152_r13_rule_candidate.py`（6 例）——见 `verification.md §2` 详细断言与命令退出码。
- 既有后端定向回归：`unit/test_v15_ont08_modeling.py`（+1 例）、`unit/test_v15_rule_01_decision_table.py`、`integration/test_v152_rule_01_ai_review.py`、`integration/test_v152_ont08_modeling.py`、`integration/test_v15_ont08_modeling.py`、`integration/test_governance_write_route_auth.py`。
  - 首轮 7 文件：**215 passed / 1 failed（exit 1）**——失败项是同 code 并发用例，**真实暴露并发竞态**（`[201,201]` 同 code 两个在途草稿）⇒ 增加事务级 advisory lock（`rule_catalog_service.lockCode`）后，受影响 3 文件重跑 **21 passed（exit 0）**；其余 215 项全部通过（见 `verification.md §2.3`）。
- 新增前端测试：`frontend/src/tests/ontologyModelingRule.test.tsx`（13 例）；既有建模三套件回归（4 文件 **74 passed / exit 0**）；`npx tsc -b` 0；全量 `vitest run --coverage` **exit 0 / 369 files / 3705 passed / Funcs 82.67%**（无 Errors 行）；`npm run build` exit 0。
- 覆盖率：前端全量 functions 82.67% ≥ 80%；后端 CI 分片门槛不变。
- 无 skip / xfail；无 sqlite；无降级。

## 7. 安全审查

- 权限：专用动作 / 审阅读面 / 获准清单保持 `requireAdmin`（普通用户 403）；前端禁用覆盖后端拒绝前提（类型 / 状态 / 来源 / 定义缺失或不可解析）。
- 防绕过：普通接受 / 修改对 RULE 仍 409 且零写入；只生成 DRAFT，不自动审批 / 发布；`evaluate` 仍只认 `PUBLISHED`。
- 信息泄露：错误响应仅含候选 id / 状态 / 编码 / issues，无堆栈 / SQL / 路径；过期文档来源 404 不泄露来源坐标 / 文档 id。
- 不代签：无独立授权人 / 业务授权 ⇒ `approved-rules.json` 空表 + 待办；不伪造真实模型样本；真实候选只读自查。
- 并发：row lock + 唯一约束，避免并发重复建单 / 500。
- 未发现 CRITICAL / HIGH；真实浏览器与独立审批人环节保留待验。

## 8. 部署验证

- **未部署**（本包不涉及生产启用；未 push / 未开 PR / 未合并）。
- 迁移：无（head `0233`），无需 DDL 回滚。
- 隔离环境验证：见 `verification.md`（真实 PG + 完整 API 链路 + 前端组件/构建/覆盖率）。
- 生产 / 真实浏览器 / 真实模型：待验（见 §9）。

## 9. 关联与交接

- 归档：`Harness/changes/2026-12-27-v152-r13/`：`baseline.md`、`design.md`、`tasks.md`、`verification.md`、`rollback.md`、`summary.md`
- 交接件：`candidate-map.csv`、`rule-contract.json`、`approved-rules.json`、`L2.02-browser-receipt.md`
- Wiki / rules：`Harness/rules/界面可用性与可理解性规范.md`、`Harness/rules/测试规范.md`、`Harness/rules/变更记录强制规范.md`
- 下游：R16（等正式获批发布版本，当前仅契约/待办）、R17（`approved-rules.json` 空表 ⇒ 规则变化 `UNTRACEABLE`）、R18（L2.02 浏览器回执待验）、B5（新增 integration 测试文件需重算 CI 基线）。

## C01–C09 结论

| 编号 | 结论 | 摘要 |
|---|---|---|
| R13.C01 | ✅ 通过（隔离） | 基线/环境/复用/差异/第一处不符已存档（`baseline.md`） |
| R13.C02 | ✅ 通过（隔离+既有真跑只读取证） | 真实候选 22/23 取证；RULE vs CLASS 路径对照（各自草稿、互不干扰）；真实模型 v4 重跑待凭据 |
| R13.C03 | ✅ 通过（隔离） | 合法定义回读；缺定义/非法运算符/跨域字段/自然语言伪定义 422 且不生成草稿；v4 提示契约 + 重新生成入口 |
| R13.C04 | ✅ 通过（隔离；浏览器待验） | 详情专用动作 → 201 映射；刷新定位候选+DRAFT；无本体写入/自动审批/发布 |
| R13.C05 | ✅ 通过（隔离；浏览器待验） | 普通接受仍 409（旧提示已替换）、普通用户 403；过期/驳回/不存在按契约提示无泄漏；双语/忙态/失败保留/迟到响应 |
| R13.C06 | ✅ 通过（隔离） | 重试/双击/并发均至多一个有效映射 + 明确冲突/draftRef；同 code 并发 409；非 RULE 零写入 |
| R13.C07 | ⚠️ 待验（清单/契约已交；不代签） | `approved-rules.json` `rules=[]` + 待办；`rule-contract.json` 待独立授权人审批发布；草稿不可执行 |
| R13.C08 | ✅ 通过（方案；未在生产执行） | `rollback.md`：关闭动作/回退前端、草稿按原生命周期、保留映射审计、无迁移 |
| R13.C09 | ✅ 通过（交付物齐；未实测项单列） | 六件套 + 4 交接件；未实测：浏览器 L2.02、真实模型 v4、独立审批发布 |
