# V1.5.2 B2 · RULE-01 —— 回退与恢复

## 1. 本包没有上线（默认不可用）

| 项 | 状态 |
|---|---|
| 生产部署 | **未部署**（不触碰生产） |
| 新开关 | **无**（沿用既有 `business-rules` 路由，写面 admin；未新增开关） |
| 数据 | 生产 `business_rule_set` / `business_rule_trial_run` 为空或沿用既有；本包不写生产；**无迁移** |
| G1–G5 签署 | **不代签** |

⇒ 回退门槛：代码未上线 ⇒ 当前无生产回退动作。下面是「若已部署」的完整步骤。

## 2. 回退步骤（若已部署）

### 2.1 业务层回退（优先，**不删数据**）

1. **停用候选来源的规则版本**：`POST /api/v1/business-rules/{code}/retire`（admin）
   ⇒ 当前 PUBLISHED 版本转 ARCHIVED、有效期右端点封口、跨实例 `pg_notify` 失效缓存；
2. **恢复前版**：`POST /api/v1/business-rules/{code}/rollback`（admin）
   ⇒ 新版本归档、前版恢复 PUBLISHED（定义未变 ⇒ 原命中解释与结论复原）；
3. **重跑关键正反例**：`POST /{code}/evaluate`（D1–D7）⇒ 结论/命中行/解释与回退前一致；
4. **核对审计**：`audit_outbox` 中 `business_rule_set` 的 `transition` 序列
   （`DRAFT → APPROVED → PUBLISHED → ARCHIVED → ROLLBACK`）与 `modeling_candidate_event`
   的 `ACCEPTED` 事件快照（`reviewLink`）齐全；
5. **撤销候选侧追踪不丢历史**：候选行保留（`ACCEPTED` + `draft_ref`），不删行；重复提取不覆盖已拒记录。

### 2.2 禁用新审阅入口（若需彻底停用增量）

- 新端点只有 3 个：`POST /from-candidate/{candidateId}`、`GET /{code}/review`、`GET /approved`；
  **不改既有 11 个端点行为** ⇒ 禁用新入口不影响现有规则生命周期/求值。
- 代码层回退：`git revert <本包提交>`；**无迁移可回**（本包不新增迁移，head 仍 `0233`）。
- 回退后清理缓存：重启全部副本，或调用 `business_rule_registry.invalidate(None)` 后按 code `reloadCode`。

### 2.3 候选脚本边界

- 候选定义经 `parseTable` 校验（封闭运算符白名单 + 载荷键白名单 + 脚本特征拒绝）；
  规则求值器只做标量比较，**绝不执行候选脚本 / SQL / 外部动作**；
- 回退过程中**不得**为绕过校验而放宽 `rule_model` 白名单。

## 3. 恢复后的复验清单

| # | 项 | 判据 | 覆盖用例 |
|---|---|---|---|
| 1 | 合法规则版本 | `rule-review.json.samples.validRuleDefinition` 校验无阻断 | 既有单测 `test_template_itself_has_no_conflict_or_duplicate` |
| 2 | 四类边界 + 命中对账 | 60 / 30 / 140 逐档相等 | 既有集成 C02 |
| 3 | 同级冲突阻止发布 | 422 + `PRIORITY_CONFLICT` + `rowIds` 两侧保留 | 新增 `test_c09_conflict_candidate_blocks_publish_and_retains_both_rows` |
| 4 | 候选 → 规则版本追踪 | candidateId / sourceRefs / inputVersion / 审批发布结果可查 | 新增 `test_delta_candidate_review_creates_draft_with_trace` |
| 5 | 未获准不影响执行 | DRAFT/APPROVED 期间默认求值仍是旧版（无版则 404） | 新增 `test_c04_unapproved_candidate_keeps_previous_behaviour` |
| 6 | 两实例一致 | 热/冷重载后同版本同结论；旧版缓存查不到 | 新增 `test_c05_candidate_approved_version_converges_across_instances` |
| 7 | 回退恢复原命中解释 | 结论与命中行 `rowId` 复原 | 新增 `test_c06_candidate_version_rollback_restores_hit` |
| 8 | 权限不足 | 非 admin 写面 / 审阅读面 / 获准清单 403 | 新增用例 + 路由门禁守卫 |
| 9 | 拒绝样例 | 类型不符 / 非待审 / 无来源 / 缺定义 / 非法定义 / 编码不一致 | 新增 `test_rejection_samples_for_candidate_intake` |
| 10 | 审计与零业务写入 | `transition` 序列齐全；数据集行数不变 | 新增 C06 / C09 + 既有 C08 |
| 11 | 外部动作 | 规则只判定不执行（无外部写 / 无脚本执行） | 既有自查 + 新增用例断言零业务表变化 |

## 4. 异常处置

| 现象 | 立即动作 | 禁止 |
|---|---|---|
| 规则给出相反结论（同优先级） | `retire` 该 code；候选转审阅只能生成 DRAFT，不得绕过审批/冲突闸门 | 不得直接改 PUBLISHED 行；不得放宽校验 |
| 跨实例结论不一致 | 查 `pg_notify` 送达 + 各副本 `isReady()`；未就绪 ⇒ 报不可评估 | 不得把空命中当正常结论 |
| 候选脚本疑似执行 | 停用转审阅入口；核对候选 payload 已过 `parseTable`；保留审计 | 不得放宽 `rule_model` 白名单 |
| 试算疑似写业务数据 | 停用写面；核对 `business_rule_trial_run` 与业务表行数 | 不得删除历史业务数据自证 |
| 越权可见审阅读面 | 停用相关入口；保留最新撤权与审计 | 不得回退权限配置 |
