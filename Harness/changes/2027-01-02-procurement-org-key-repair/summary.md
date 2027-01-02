# 变更：procurement-org-key-repair

- **日期**：2027-01-02
- **作者**：Claude
- **Phase**：采购只读面生产缺口修复（运维脚本）
- **状态**：in-review
- **关联变更**：[2027-01-02-release-0102-q4v1301](../2027-01-02-release-0102-q4v1301/runbook.md)（§10 技术债 #1：生产本体缺组织/状态属性 ⇒ 采购只读面 422）
- **迁移版本**：无
- **MEMORY**：[qa-system-procurement-org-key-repair-0102.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-procurement-org-key-repair-0102.md)

## 1　需求

背景：生产开启七中心后，用户打开「采购协同 → 待到货/逾期未到」报
`422 BINDING_MISSING_ORG_KEY：收货行绑定缺少同口径组织键属性（无法按组织汇总净收货）`。

只读核对（生产 5433）：

| 类 | BASE 绑定 | 生效属性绑定 | 解析到的组织键 |
|---|---|---|---|
| `DWD_PURCHASE_ORDER_DTL` | id=8 已确认 | 含 `COM_CODE → COM_CODE` | **COM_CODE** |
| `DWD_GOODS_RECEIPT_DTL` | 已确认 | **仅 5 条**：`PO_NO`/`PO_LINE_NO`/`RCV_DATE`/`RCV_QTY_STU`/`ITEM_DESC` | **空** |

判定口径（`backend/app/services/procurement_query_utils.py:135`）：两侧必须解析出**同一个**
组织键属性名（候选顺序 `ORG_CODE`→`COM_CODE`→`COMPANY_CODE`→`ORGANIZATION_CODE`→`PUR_ORG_CODE`）
⇒ 收货侧一个都没命中 ⇒ `receiptOrg(None) != orgProperty(COM_CODE)` ⇒ fail-closed 422。
本地 5433 两侧均绑 `COM_CODE`（收货行 41 条生效绑定）⇒ 不报 ⇒ 属**生产绑定数据不完整**。

验收标准：
- 提供**可复跑、幂等、可回滚**的运维脚本，把收货行侧组织键补成与订单行**同名**；
- 脚本只补**这一个**缺口；补完仍缺的（行状态键 / 单位键）必须**如实列出**，不假装修好了；
- 不改业务数据、不改代码逻辑、不绕开既有 fail-closed 判定。

## 2　设计评审

| 方案 | 说明 | 取舍 |
|---|---|---|
| **A. 运维脚本 + 走既有绑定服务（采纳）** | 新增 `backend/scripts/repair_procurement_binding_org_key.py`：失效旧源绑定 → 建候选 → 补属性绑定 → 逐条确认 → 确认源绑定 | 复用 `ProcurementBindingService`（版本冻结 / 复合键序号连续性 / 审计三道闸门）；元数据改动可审计、可回滚 |
| B. 直接 UPDATE `procurement_property_binding` | 手写 SQL 插一行 | 绕过「父已确认 ⇒ 子集合冻结」与复合键序号闸门；无审计；**拒绝** |
| C. 调整候选名单顺序 / 加候选名绕过 | 改 `ORG_PROPERTY_CANDIDATES` | 拿猜测换口径（把「两侧都没绑」变成「绑了另一列」）；**拒绝** |
| D. 重跑 `seed_procurement_bindings` | 官方种子补齐三类绑定 | 它的终态校验用**同一套候选口径** ⇒ 在缺属性的表上必然失败（`BINDING_MISSING_STATUS` 那次已踩）；**拒绝** |

最终决定：**A**（用户 2027-01-02 指定「出一份可复跑的脚本」）。

## 3　数据模型变更

无表结构变更。数据行变更（生产执行时发生）：

- `procurement_source_binding`：收货行旧行**软失效**（`valid_to`），新增一行同键位的新版本；
- `procurement_property_binding`：新版本下重建既有 5 条属性绑定 + **1 条 `COM_CODE`**；
- `audit_log`：每次写入留痕（`CREATE` / `UPDATE`，含 before/after 快照）。

## 4　接口契约变更

无 API 变更。脚本是运维入口，不新增 HTTP 端点。

## 5　实现要点

`backend/scripts/repair_procurement_binding_org_key.py`：

- **默认只读**（`mode=report`）：打印两侧组织键、缺口清单、绑定行数；**只读不要求** `--allow-prod-write`
  （运维「看一眼现状」不该被写库开关拦住）；`--apply` / `rollback` 写正式库才强制 `--allow-prod-write`。
- 组织键候选名单**从 `app.services.procurement_query_utils` 导入**（不抄名单、不改顺序）。
- 修复流程（复用 `ProcurementBindingService`，顺序不可颠倒）：
  1. `expireSourceBinding`（旧行软失效，级联失效其子行）；
  2. `createSourceBinding`（新**候选**行，同 class/ds/schema/table/role）；
  3. `createPropertyBinding` × N（键列在前、序号升序，满足「序号前缀齐全」闸门）；
  4. `confirmPropertyBinding` × N；
  5. `confirmSourceBinding`（版本冻结点）。
- **只补组织键**：收货侧单位属性不补（可选，补了可能触发 `BINDING_UNIT_KEY_MISMATCH`）；
  订单侧行状态键不补（源表无该列 ⇒ 数据治理，不在本包）。
- **幂等**：两侧已对齐 ⇒ 直接返回、不失效不新建；上一轮中断留下的**候选源绑定**会被识别并续做。
- **可回滚**：`--snapshot-out` 落盘「旧源绑定 id + 其子属性绑定 id + 新源绑定 id」；
  `rollback` 子命令按快照精确还原（先失效新绑定，再把旧绑定与其子行 `valid_to` 置回 NULL，并写审计）。
- 报告里的「生效绑定」口径 = **已确认 + 未失效**的属性绑定（与 `ontology_binding_resolver._compileBinding` 一致）。

## 6　测试

`backend/app/tests/integration/test_repair_procurement_binding_org_key.py`（真实 PG 5434 + 真实服务层，不 mock）：

| 用例 | 断言 |
|---|---|
| `test_report_detects_missing_org_key` | 两侧组织键不对齐 + 缺口含 `BINDING_MISSING_ORG_KEY` |
| `test_apply_creates_new_version_with_org_key` | 旧绑定失效、新版本含 `COM_CODE` ⇒ 对齐（父冻结规则被真实触发） |
| `test_apply_is_idempotent` | 已对齐后再跑 ⇒ 不新建版本（同一 binding id） |
| `test_rollback_restores_previous_binding` | 回滚后旧绑定与子行恢复生效 ⇒ 回到缺口原状 |
| `test_apply_fails_when_target_lacks_org_property` | 目标类无同名属性 ⇒ 明确报错（不猜、不乱绑） |

运行：`./scripts/run_local_tests.sh app/tests/integration/test_repair_procurement_binding_org_key.py -q` → **5 passed**。
本地 5433 只读试跑：报告 `orgKeyAligned=true`、`missingReasons=["BINDING_MISSING_STATUS"]`（与已知一致）。

## 7　安全审查

- 脚本默认只读；写库需显式 `--apply --allow-prod-write`；目标库名白名单由
  `scripts.kpi_metric_db_guard.assertSafeTarget` 把关（只允许 `qa_metadata` / `qa_metadata_test*`）。
- 所有写入走既有服务层：版本冻结闸门、复合键序号连续性、审计留痕、actor 长度校验全部生效。
- 不改业务数据、不改查询口径、不放宽 fail-closed；不改候选名单。
- **未发现 CRITICAL/HIGH/MEDIUM**。

## 8　部署验证

- 无迁移、无镜像重建（脚本随代码进镜像即可）。
- 生产执行（容器内运行，走生产 `.env` 的 `DATABASE_URL`）：
  1. `docker cp backend/scripts/repair_procurement_binding_org_key.py qa-backend:/app/scripts/`（应急通道；容器重建后消失 ⇒ 下次发版固化）；
  2. 只读报告 → 确认 `orgKeyAligned=false` 且 `targetOrgKey=null`；
  3. `--apply --allow-prod-write --snapshot-out /app/backups/repair_procurement_binding_org_key.json`；
  4. 复核报告 `orgKeyAligned=true`；`missingReasons` 若仍含 `BINDING_MISSING_STATUS` / `BINDING_MISSING_UNIT` ⇒ **如实登记为数据治理待办**（上游 THBI 源表缺行状态列/单位列）。
- 回滚：`python -m scripts.repair_procurement_binding_org_key --allow-prod-write rollback --snapshot-file <快照>`。

## 9　关联

- wiki：[data-permission.md](../../../wiki/data-permission.md)、[procurement-chase-delivery.md](../../../wiki/procurement-chase-delivery.md)（待补「生产组织键缺口与修复脚本」段）
- 契约/口径：`docs/nav/contract.md`（无关）；采购口径见 `Harness/changes/2026-12-22-v15-int01/deliverables/c4-contract.md`
- 关联变更：[2027-01-02-release-0102-q4v1301/runbook.md](../2027-01-02-release-0102-q4v1301/runbook.md) §10 技术债 #1
- MEMORY：[qa-system-procurement-org-key-repair-0102.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-procurement-org-key-repair-0102.md)
