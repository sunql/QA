# Q4-D07 · rollback ｜ L3 反馈、复测与问题双向追踪

## 1　回退对象

| 对象 | 回退方式 | 说明 |
|---|---|---|
| 产品最小修复（D-Q4D07-02） | `git revert <本包提交>` 或手工还原 `backend/app/api/v1/business_rules.py` 一处参数名 | 无迁移、无配置、无数据；回退后 diff 端点恢复 500（旧行为） |
| 回归测试（C11） | 随同一提交回退 | 仅测试文件追加 |
| 本包证据目录 `Harness/changes/2027-01-01-q4-d07-l3-feedback-trace/` | 可整体删除或保留归档 | 纯文档/证据/工具，不影响运行 |
| 隔离库 `5434/qa_metadata_test_q4d07` | 可弃库重建：`DROP DATABASE` → `CREATE` → `pg_restore /tmp/q4d07/qa_metadata_5433_clone.dump`（5433 只读克隆） | 数据为隔离实测产物，非共享；重建后与 5433 基线同值 |
| 隔离库内注入（`ai_application_dataset_row.A:PO02:10`） | **已在第 9 行恢复为真值 `receipts=[{"qty":60}]`**；如未恢复按 `evidence/row_01_L3_01.json#injection.diff.before` 写回 | 仅 5434；业务源未触碰 |
| 隔离库内规则演练版本（`D07_FEEDBACK_FIX_RULE` v1/v2/v3）与七类样本 | 仅存在于 5434；如需清理可弃库重建 | **不进 5433 / 不进 approved-rules.json / 不进正式规则集** |
| 临时验证库 `qa_metadata_test_q4d07_verify` | 可 `DROP DATABASE` | pytest TRUNCATE 用的独立库，非证据库 |

## 2　明确不回退 / 不删除

- 反馈/案件/问题台账/事件流水/审计出箱/审批发布记录为**只增不改**的历史：回退产品代码不清库、不删历史；
- 原运行（错答 run）与重放运行**均保留**（`ai_application_run` 两条独立行），原结果哈希未被覆盖；
- 共享 `5433/qa_metadata` **零写入**（`evidence/shared_5433_readonly.json`：193 表行数 before/after 一致），无需回退；
- 未触碰 Oracle / MySQL / Neo4j / Milvus / MinIO；无需回退。

## 3　回退后影响

- 仅影响 `GET /api/v1/business-rules/{code}/diff`（恢复为 500 缺陷态）；其余 L3 机制端点与证据不受影响；
- `D-Q4D07-01`（answer 问题无生产链路）为**产品既有缺口**，本包未修改、无需回退，需由 B4/D3 按设计补齐。

## 4　回退验证建议（如执行）

1. `git checkout <base> -- backend/app/api/v1/business_rules.py backend/app/tests/integration/test_v15_rule_01_rule_lifecycle.py`；
2. 复跑 `pytest -q app/tests/integration/test_v15_rule_01_rule_lifecycle.py`（预期 C11 失败）；
3. 隔离库如需复原：重建 5434 后重跑 `tools/d07_setup_world.py` + `d07_provision_apps.py`；
4. 核对共享 5433 逐表行数仍与 `/tmp/q4d07/shared_5433_before.txt` 一致。
