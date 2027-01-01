# 首批业务规则批准 + 回填 approved-rules.json（2027-01-01）

> 依据：用户 2027-01-01「首批业务规则批准 + 回填 approved-rules.json → 解 APPROVED_RULES_EMPTY → 再派 D05 → A05 → D06」；
> `decision-authorization-batch.md` **D-04**（业务负责人 + 独立授权人四眼批准首批业务规则进 `business_rule_set`）+ **D-12**（审批人 ≠ 发布人）。
> 目标库：5433 `qa_metadata`（dev/prod 同库，admin 授权）。
> 备份：`backups/pg/qa_metadata_pre_rule01_2027-01-01.dump`（19.8MB，`pg_restore --list` 2064 条目可读）。

## 1　做了什么

**走真实服务链路**（`business_rule_service`：建草稿 → 四眼审批 → 发布；不直接拼 SQL），
规则 = 采购订单行判定决策表（`app/services/business_rule/procurement_rules.py` 的
`PROCUREMENT_RULE_TEMPLATE`，code **`PROCUREMENT_LINE_JUDGEMENT`**，domain `procurement`）——
口径与 2027-01-01 Q2～Q5 裁定一致（未关闭排除 / 缺交期异常 / 逾期三条件 / 今日不逾期 / 结清）。

| 步骤 | 调用 | actor | 结果 |
|---|---|---|---|
| 建草稿 | `createDraft(definition=PROCUREMENT_RULE_TEMPLATE)` | `admin` | `DRAFT` v1（`created_by=admin`） |
| 审批（四眼） | `approve(code)` | `sunql`（业务负责人 孙启琳） | `APPROVED`（`approved_by=sunql`，≠ created_by） |
| 发布 | `publish(code, effectiveFrom=2027-01-01, effectiveTo=2028-01-01)` | `platuser`（平台管理员，≠ 审批人，D-12） | **`PUBLISHED`** v1 |
| 读回 | `listApproved`（= `GET /api/v1/business-rules/approved` 同实现） | — | 1 条 |

落库复核（5433）：

```
id=1  PROCUREMENT_LINE_JUDGEMENT  v1  PUBLISHED
created_by=admin  approved_by=sunql  published_by=platuser
effective_from=2027-01-01  effective_to=2028-01-01
digest=d51192c962ff…  approved_digest=d51192c962ff…（= 模板摘要）
```

工具：`tools/apply_first_rule.py`（幂等：已 PUBLISHED ⇒ 不重复写；已 DRAFT/APPROVED ⇒ 沿用到发布）。
先在 5434 `qa_metadata_test_q4a05d` 干跑通过，再打 5433。

## 2　回填 `approved-rules.json`

`Harness/changes/2026-12-27-v152-r13/approved-rules.json`（schemaVersion `v152-r13/1.0`）：

- `rules[]` 回填 1 条：
  ```json
  {"ruleCode":"PROCUREMENT_LINE_JUDGEMENT","formalVersion":"1",
   "effectiveFromUtc":"2027-01-01","effectiveToUtc":"2028-01-01",
   "approvedBy":"sunql",
   "source":"template:procurement_rules.PROCUREMENT_RULE_TEMPLATE/v152-rule01/1.0/business_rule_set#1"}
  ```
- `authorization` 改为已批准（四眼 + 发布人）+ `backfilledAt: "2027-01-01"`；`pending: []`。

校验：`approved_rules.validateApprovedRules` → `passed=True, rulesCount=1, active=1, issues=[]`。

## 3　结果：`APPROVED_RULES_EMPTY` 已解

```
run_fusion_v15 --today 2027-01-01 --sample-fingerprint <fp> plan --profile formal40 \
  --plans scripts/eval/fixtures/fusion/plans.jsonl \
  --approved-rules ../Harness/changes/2026-12-27-v152-r13/approved-rules.json \
  --candidate-version e3255fdb --model-ref Qwen3.8-27B-4bit --unified 0
⇒ 题数 28（期望 28）；计划键 112（期望 112）
⇒ 阻断 refuse 0 / block 0
⇒ 结论：计划成立且闸门全开 ⇒ 可进入执行
```

（改前唯一阻断 = `APPROVED_RULES_EMPTY`。）

## 4　回退

- 规则行：`UPDATE business_rule_set SET status='ARCHIVED' WHERE code='PROCUREMENT_LINE_JUDGEMENT' AND version=1;`
  （或用服务 `retire`），并还原 `approved-rules.json` 为 `rules: []` / `pending` 原样；
- 或整库 `pg_restore` 备份 `backups/pg/qa_metadata_pre_rule01_2027-01-01.dump`。

## 5　生效窗口提示

`effective_from=2027-01-01`（UTC 左闭右开）⇒ 生效；`effective_to=2028-01-01` ⇒ 2028-01-01 起
过期（`EXPIRED`，需续版）。
