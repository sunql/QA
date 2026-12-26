# V1.5.2 B2 · RULE-01 决策表与应用、AI建议联调 —— 结论

- **包**：B2 · RULE-01（V1.5.2 · B 数据与语义 · 第 2 批 · P1；职责口径含 `2026-12-27` APP-02 增补版总控）
- **日期**：2026-12-27
- **worktree / 分支**：`.worktrees/v152-b2` / `feat/v152-b2`
- **基线**：`origin/main = a625768c4a7218edf1218608d3e6e5e6c5c1f316`
  （已含第 1 批 B1 2eeb3e91 / C1 a7791984 / D1 f7ad5317 与 #308 f6556af3 / #309 a6612ebd；未 rebase / 未 merge / 未 checkout main）
- **迁移**：不新增 / 不修改（head `0233` 单头）
- **状态**：已实现 + 已本地提交；**未 push / 未开 PR / 未合并 / 未部署**；未放行生产；未代签 G1–G5
- **代码提交**：见 `verification.md` / git log（`feat(rule01): …`）；协议先发提交 `5ef97a4c`

## 1. 做了什么（一句话）

在 V1.5.1 既有版本化决策表（只判定不执行 / 四眼审批 / 冲突挡发布 / 跨实例失效）之上，
按任务书 `T01 → Δ → T02～T08` 补齐**「C4 AI 规则候选 → 人工审阅 → 规则版本」**通路：
先发审阅协议与样例（`v152-rule01/1.0`），再消费 C4 `RULE` 候选转人工审阅（**只生成 DRAFT**，
候选 ID / 来源 / 输入版本 / 审批结果双向关联，未获准不改变执行），并向 A4/A5/C4 交
`rule-review.json`、`replica-check.csv` 与增补交付物 `c4-rule-review-sample.json`、`a4-stable-version.json`。

## 2. 关键口径（均已测试钉住）

1. **候选转审阅只生成 DRAFT**：`POST /api/v1/business-rules/from-candidate/{candidateId}`（admin）
   同一事务写规则 DRAFT + 候选 `ACCEPTED/draft_ref=rule:{code}@{version}` + 候选事件 + `business_rule_set.note` 溯源 JSON；
   不审批、不发布、不执行、不写生效版；不新增迁移。
2. **只接获准规则**：`evaluate` / `BusinessRuleRegistry` 只认 `PUBLISHED`；
   `GET /business-rules/approved` 只列 PUBLISHED；DRAFT/APPROVED 期间保持旧行为（无发布版 ⇒ 404，不返回空命中成功）。
3. **可追踪**：规则侧 `note` 记录 candidateId / candidateTargetKey / payload 摘要 / sourceRefs / inputVersion
   （runId/scopeKey/modelVersion/promptVersion/sourceIds/tableNames/documentIds）/ acceptedBy/At；
   审批发布结果 = 规则版本既有列；`GET /{code}/review`（admin）返回溯源 + 候选事件 + 审批发布 + 行级命中原因。
4. **同级冲突仍挡发布**：候选带入的同优先级相反结论 ⇒ `PRIORITY_CONFLICT`（`rowIds` 两侧保留）422，
   状态停 APPROVED，无 PUBLISHED，数据集行数不变，outbox 仅 `business_rule_set`。
5. **权限**：新写面/审阅读面/获准清单均 admin；非 admin 403；未知候选 404；四眼审批（创建人自批 409）。
6. **候选定义校验复用既有 `parseTable`**：无权字段 / 脚本表达式 / 运算符 / 类型一律 422 `RULE_REVIEW_DEFINITION_INVALID` + issues。

## 3. 交付物清单

| 类别 | 路径 |
|---|---|
| 协议与样例（A4/A5/C4） | `Harness/changes/2026-12-27-v152-rule-01/deliverables/rule-review.json` |
| 两实例一致性表 | `Harness/changes/2026-12-27-v152-rule-01/deliverables/replica-check.csv` |
| **C4 脱敏样例**（增补版要求） | `Harness/changes/2026-12-27-v152-rule-01/deliverables/c4-rule-review-sample.json` — 候选来源 / 规则版本 / 条件 / 动作 / 冲突 / 拒绝原因 + 真实候选消费 `pending` |
| **A4 稳定版号**（增补版要求） | `Harness/changes/2026-12-27-v152-rule-01/deliverables/a4-stable-version.json` — `PROCUREMENT_LINE_JUDGEMENT@1`（digest `d51192c9…d2ef`，PUBLISHED 可选） |
| 新增服务 | `backend/app/services/business_rule/rule_review.py`（协议编解码 / 定义规范化 / 转审阅 / 审阅追踪 / 获准清单） |
| 修改 | `backend/app/services/business_rule/rule_catalog_service.py`（抽出 `stageDraft` 不提交；`createDraft` 行为不变）<br>`backend/app/schemas/business_rules.py`（审阅读模型）<br>`backend/app/api/v1/business_rules.py`（3 个新端点，均 admin） |
| 测试 | 新增 `backend/app/tests/integration/test_v152_rule_01_ai_review.py`（6 例）<br>既有 `backend/app/tests/unit/test_v15_rule_01_decision_table.py` 29→35 例<br>既有 `backend/app/tests/integration/test_governance_write_route_auth.py` 登记新路由（+1 写 / +3 admin 读参数化） |
| 归档 | 本目录六件套 + `deliverables/` + `tools/run_v152_b2_checks.sh` |

## 4. C01–C09 结论

| 编号 | 结论 | 摘要（详见 `verification.md §6`） |
|---|---|---|
| C01 | ✅ 通过（复用 + Δ 回归） | 无权字段/脚本在候选定义仍拒绝；既有编辑/提交路径不变 |
| C02 | ✅ 通过（复用） | 今天到期/关闭/缺日期可区分；`rule-review.json` 给 D1–D7 命中原因与 60/30/140 对账 |
| C03 | ✅ 通过（复用 + Δ 回归） | 同优先级矛盾行发布 422 + `rowIds`；候选带入冲突同样阻止 |
| C04 | ✅ 通过（独立链路）/ ⚠️ 跨包互回执待联 | 未获准不改执行；获准后差异/来源可查、零业务写入；交付物已交 A4/A5/C4 |
| C05 | ✅ 通过（隔离两实例）/ ⚠️ 容器级待部署 | 热/冷同版同结论、失效版本缓存查不到；`replica-check.csv` |
| C06 | ✅ 通过（独立链路）/ ⚠️ 跨包互回执待联 | 回退恢复原命中解释与命中行；审计齐全、无业务写入 |
| C07 | ✅ 通过（复用 + Δ 回归） | 非 admin 403、未知 404、不扩权、不把未知当成功；路由守卫登记 |
| C08 | ✅ 通过（复用 + Δ 回归） | 撤销激活/恢复前版/跨实例失效缓存/审计/无新增业务副作用 |
| C09 | ✅ 通过（复用 + Δ 回归） | 冲突发布阻止、保留两侧来源、数据集行数不变、outbox 仅规则实体 |

**本轮增量退出条件**：AI 候选可追到人工审阅（✅）；未获准不影响执行（✅）；获准版本在两实例命中一致（✅）。
**C4 真实候选回收后双向链路**：⚠️ **待联**（见 §6）。

## 5. 已复用 / 实际修改 / 测试

**已复用**：V1.5.1 RULE-01 决策表引擎/生命周期/注册表/采购口径（零改行为）；C1 草稿/发布体系未越线；ONT-08 候选表与事件（只读消费 + 写 `ACCEPTED` 事件）；既有路由鉴权守卫框架。
**实际修改**：见 §3（新增 1 服务 + 3 端点 + 1 schema 组；`stageDraft` 抽取为等价重构；无迁移；未改 C4/A4/A5 代码）。
**测试**：基线 29 unit + 9 integration；TDD RED 6 failed（404 `{"detail":"Not Found"}`）；GREEN 定向回归合计 **221 passed，退出码 0**（566.81s，无 skip）；ruff 0 错；`git diff --check` 0；`alembic heads = 0233`。

## 6. 剩余阻塞 / 待联 / 复跑条件

| # | 项 | 责任人 | 缺件 / 状态 | 复跑条件 |
|---|---|---|---|---|
| 1 | **回收 C4 真实候选后再验双向链路** | C4（ONT-08） | C4 `2026-12-27-v152-ont-08/modeling-trace.json` 记录真实 runId=1 有 RULE 候选 id 22/23（`rule:RULE-PO-HEADER-ITEM-001` / `rule:RULE-SUP-PO-002`），但未交付含 `payload.definition` 的可消费候选 | C4 交付真实候选 payload（或同库快照）后：`POST /business-rules/from-candidate/{id}` → 201 `draftRef=rule:{code}@{version}` → `GET /{code}/review` 核对 sourceRefs/inputVersion → C4 `GET /candidates/{id}` 回执 `ACCEPTED + draft_ref`；若真实候选缺 definition ⇒ 记录 422 `RULE_REVIEW_DEFINITION_MISSING` 并回交 C4 补契约 |
| 2 | A4 稳定版号消费回执 | A4（APP-01） | 已交 `a4-stable-version.json`；设计器实机选取待联 | 隔离环境有 PUBLISHED 规则后选择 `PROCUREMENT_LINE_JUDGEMENT@1` 并回执 |
| 3 | A5 规则依据消费 | A5（INT-03） | 已交 `rule-review.json`；第三批 | A5 正式评分时消费生效规则 + 命中原因并回执 |
| 4 | 浏览器走查 / 业务自助审阅 UI | 产品/业务负责人 | 无独立规则前端页；当前入口=admin REST；UI 需求待确认 | 确认需要后另立最小表单 → 隔离部署浏览器走查 |
| 5 | 多副本容器级一致性 | 发布负责人 | 本包以两 registry + 真实 `pg_notify` LISTEN 覆盖 | 部署批次 |
| 6 | 生产迁移/数据/权限 | 发布负责人 | 本批不放行生产；生产项 unknown | 发布批次 |
| 7 | CI 基线重算 | B5（INT-08） | 新增 1 integration 文件 + 节点变化 | 本批合并后统一重算（`tasks.md §4`） |

## 7. 判定（分开报告）

- **可合并**：**是**（隔离环境全绿 221 passed；无迁移；路由只增不改；CI 基线需按 §6.7 重算）。
- **可联调**：**是**（协议 `v152-rule01/1.0`、合法/冲突/拒绝样例、C4 脱敏样例、A4 稳定版号均已备；A4/A5/C4 接收回执待联；C4 真实候选回收后复跑双向链路）。
- **可验收**：本包范围内 C01–C09 通过（含独立链路与隔离两实例）；**不签正式通过 / 不代签 G1–G5**（跨包回执、浏览器、生产未齐）。
- **可启用**：**否**（未部署、生产未放行；无新开关，默认沿用既有 admin 入口）。

## 8. 纪律自查

| 项 | 状态 |
|---|---|
| 未新增/未修改迁移 | ✅（head 仍 `0233`） |
| 未改 `baseline.csv` / 未独自调分片 | ✅ |
| 未触碰生产 / 未连业务源 | ✅ |
| 未 push / 未开 PR / 未合并 / 未 checkout main | ✅ |
| 未代签 G1–G5 | ✅ |
| 未重写已有功能（C01–C03/C05–C09 复用既有证据） | ✅ |
| 未模拟外部证据（RED 实际 404、联调回执保留待联） | ✅ |
| 测试无 skip / xfail；真实 PG + 完整 API 链路 | ✅ |
| 未新增 `api/*.ts` / 未改前端 | ✅（本包无前端改动） |
