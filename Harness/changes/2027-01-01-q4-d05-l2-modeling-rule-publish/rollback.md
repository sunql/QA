# Q4-D05 · rollback ｜ 回退对象、恢复点与残留检查

**任务**：Q4-D05 ｜ **日期**：2027-01-01 ｜ **候选**：`e09012c1`

## 1　回退对象（唯一新增目录）

- 仅 `Harness/changes/2027-01-01-q4-d05-l2-modeling-rule-publish/`（六件套 + tools/ + evidence/ + logs/ + deliverables/）。
- **未改产品代码 / 测试 / CI / 迁移 / i18n**，因此不存在代码回退面。
- 回退方式：提交后 `git revert <commit>`（或删除该目录后再提交）；无副作用。

## 2　共享库 5433

- **零写入**：本包对 5433 只做 `pg_dump`（只读）与前后读数；`evidence/rule_rollback_and_lock.json`
  `sharedUnchanged=true`（business_rule_set 1 行 / modeling_run 1 / candidate 16 全 PROPOSED / draft 0 /
  semantic_release 9 / ontology_class 249 / ontology_relation 10 / ai_application 7 / dataset 0）。
- ⇒ 5433 无需回退。

## 3　隔离库 5434 / `qa_metadata_test_q4d05`

回退点 = 克隆起点：
`/tmp/q4d05/qa_metadata_5433_clone_20270101.dump`（只读 `pg_dump` 自 5433；如缺失，可重新 `pg_dump -p 5433` 生成等价副本）。
需重建时：

```bash
export PGPASSWORD=<从本地 docker/.env 取>   # 不写进仓库
psql -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4d05 \
  -v ON_ERROR_STOP=1 -c "DROP SCHEMA public CASCADE; CREATE SCHEMA public;"
pg_restore -h localhost -p 5434 -U qa_user -d qa_metadata_test_q4d05 \
  --no-owner --no-privileges --exit-on-error /tmp/q4d05/qa_metadata_5433_clone_20270101.dump
```

- 隔离库内本包写入（可随重建清除）：
  - `users`：`platuser.must_change_password=false`（仅身份可调用 API）；
  - 种子：`organizations` A/B、`user_organizations`(demo_procurement↔A)、`kpi_catalog` PROCUREMENT_OVERDUE_LINES@v1.0、
    `ai_knowledge_snapshot` ont06-policy-v1 ×2、`ai_application_dataset_row` procurement_demo_v1 D1-D7；
  - 实测产物：`modeling_run` #2-#5 + `modeling_candidate` #17-#55；`business_rule_set` PO_TOTAL_QTY_CHECK v1/v2 + Q4D05_ORDER_CHECK v1；
    `knowledge_draft_change` 若干（`ont08-*`、`q4d05-*`）；`semantic_release` #25-#29 及 `release_projection_state`；
    `ontology_class` 新增 live 类与 tombstone（PurchaseOrderLine / Q4D05_TPL_CLASS_A/B / Q4D05_R14_CLASS_A / Q4D05_R14_CLASS_B）；
    `ontology_relation` 新增 DIM_FACILITY>SUPPLIES>DIM_SUPPLIER（11 行，无重复）；`ai_application` q4d05-isolated-procurement(-norule) 及其版本/授权；`audit_log`/`audit_outbox` 对应审计。
  - 注意：**不改共享 5433、不写 Oracle/MySQL、不重放 GRAPH/VECTOR（共享 Neo4j/Milvus 未写）**。

## 4　L2.05 「恢复演练」的语义与最终状态（非回退）

- 隔离库语义发布演练：`#28(v2027-d05-14-d) → rollback(目标 #27) → 副本 #29(v2027-d05-rb-14, ACTIVE)`；
  `#28` 归档；`#27/#25/#26/#1` 与全部历史 14 行保留（不删审计/不复活 ARCHIVED）；
- 治理恢复只回滚目标之后的差异（`Q4D05_R14_CLASS_B` 软删；`Q4D05_R14_CLASS_A` 保持 live）；
- 最终生效的**正式批准规则**仍是 `PROCUREMENT_LINE_JUDGEMENT` v1（digest `d51192c9…`，5433 & 隔离库均未撤销）；
  隔离库演练规则 `PO_TOTAL_QTY_CHECK` v1 经回滚恢复为 PUBLISHED（v2 ARCHIVED），仅隔离演练用。

## 5　回退后残留检查

- `git status --short`：仅本包新目录（提交后 clean）；
- 5433 前后读数一致（`sharedUnchanged=true`）；
- `/tmp/q4d05/*.dump` 为临时备份（不在仓库；可删，重建隔离库时再用）；
- 本包脚本均断言库名后缀 `/qa_metadata_test_q4d05`，不会误连 5433。
