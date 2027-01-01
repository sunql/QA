# Q4-D05 交接 ｜ 实际激活的规则 / 语义 / 来源版本与证据（交 A05、D06、D08）

**日期**：2027-01-01 ｜ **分支**：`feat/q4-d05-l2-modeling-rule-publish` ｜ **基点**：`e09012c1`
**环境**：隔离库 `localhost:5434 / qa_metadata_test_q4d05`（由 5433 / `qa_metadata` 只读 `pg_dump` 克隆 + 本包实测写入）；
**共享 5433 零写入**（前后逐项一致：`business_rule_set` 1 行、modeling_run 1、candidate 16、draft 0、semantic_release 9、ontology_class 249、ontology_relation 10、ai_application 7、ai_application_dataset_row 0；见 `evidence/rule_rollback_and_lock.json#sharedUnchanged=true`）。

## 1　正式生效的批准规则（下游 A05 / D06 / D08 应锁定这一条）

| 字段 | 值 |
|---|---|
| code / version | **`PROCUREMENT_LINE_JUDGEMENT` @ v1** |
| status | **`PUBLISHED`** |
| 表 / 行 | 5433 `business_rule_set` id=1（隔离库克隆同值：id=1） |
| created_by / approved_by / published_by | `admin` / **`sunql`**（四眼） / **`platuser`**（D-12 审批≠发布） |
| effective_from / effective_to | `2027-01-01` / `2028-01-01`（UTC 左闭右开；今日 2027-01-01 = 生效首日） |
| digest / approved_digest | **`d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef`** |
| R13 回填 | `Harness/changes/2026-12-27-v152-r13/approved-rules.json` `rules[]` 1 条（commit `e09012c1`） |
| 本次实测 | 默认求值 `POST /business-rules/PROCUREMENT_LINE_JUDGEMENT/evaluate`（version=1）：D1(逾期)→`OVERDUE`/命中 `overdue`；D2(当天)→`DUE_TODAY`/命中 `due-today`（**当天不逾期**）；对照 D3→`SETTLED`、D4→`MISSING_DATE`、D7→`CLOSED_EXCLUDED`；`GET /business-rules/approved` 含该条 |

**不得使用已撤销/归档版本**：隔离库内的规则演练版本 `PO_TOTAL_QTY_CHECK @ v2`
（digest `928428bac615…`）与 `Q4D05_ORDER_CHECK @ v1`（`APPROVED`，未发布）均为**演练/负例**，
**不是**正式规则，不进 5433、不进 `approved-rules.json`。

## 2　隔离库内新增（仅 D05 演练产物，不进共享 5433）

| 规则 | 状态 | digest | 说明 |
|---|---|---|---|
| `PO_TOTAL_QTY_CHECK` v1 | `PUBLISHED`（`effective_to=null`，回滚后置空） | `0e18e02fdd5b0d103d567c95c24f43dfad56613094371c2b161021ed503d8dbb` | 真实 v4 候选 #55 → DRAFT → sunql 审批 → platuser 发布 → v2 演练 → 回滚回 v1（`rule_rollback_and_lock.json`） |
| `PO_TOTAL_QTY_CHECK` v2 | `ARCHIVED` | `928428bac615fee021d92398f91de12a584e54f0941fc3b836468196a356dfe1` | 回滚演练后已撤销（默认执行不再选中） |
| `Q4D05_ORDER_CHECK` v1 | `APPROVED`（未发布） | `c067106070fe3193ecea8a4b905107221a4d315fbd9b1946ad731e88a1f9a022` | 四眼/顺序负例：创建人自批 409、APPROVED evaluate 404、目录不可选 |

## 3　隔离库语义发布（本体）最终状态（仅 D05 演练）

| 项 | 值 |
|---|---|
| 最终 ACTIVE（全局） | **`semantic_release#29`**，version `v2027-d05-rb-14`，manifestHash `f769cfe084860f898f5fbd4279497c2f58899bf89e9d19ce4ebcac32d4a1a5fb`（schema v2；= `#27` 副本） |
| 已发布/历史版本（均保留不删，共 14 行） | `#1` v-p2-d12（旧基线 v1, ARCHIVED）、`#25` v2027-d05-11（L2.04 #11，v1, ARCHIVED, 528be5ce…）、`#26` v2027-d05-9（L2.03 #9 模板，v1, ARCHIVED, f63a7f02…）、`#27` v2027-d05-14-c（v2, ARCHIVED, f769cfe0…）、`#28` v2027-d05-14-d（v2, ARCHIVED, 535e2d75…）、`#29` v2027-d05-rb-14（ACTIVE） |
| 四投影（#29 重放两次） | `DOCUMENT_RELATION` OK attempts=2；`SEMANTIC_RELATION` OK attempts=2；`GRAPH` PENDING attempts=0；`VECTOR` PENDING attempts=0（每 (release,target) 唯一；**共享 Neo4j:7688 / Milvus:19530 可达，按隔离红线未重放**） |
| 类/关系 | live 类 238（含 `PurchaseOrderLine`、`Q4D05_TPL_CLASS_A/B`、`Q4D05_R14_CLASS_A`；`Q4D05_R14_CLASS_B` 因回滚软删 validTo=2027-01-01T03:49:45.948Z）；ontology_relation 11 行、重复三元组 0 |
| 应用绑定（隔离） | `q4d05-isolated-procurement`（规则 `PROCUREMENT_LINE_JUDGEMENT@1`）与 `q4d05-isolated-procurement-norule`（无规则对照）均 PUBLISHED；查询 org A：60 件/2 行（D1、D6），规则应用带 ruleEvaluation（D2 `DUE_TODAY`、D1 `OVERDUE`），对照应用同数值无规则字段 |

## 4　真实建模来源版本（L2.01）

| run | status | model | prompt | tokens | cost(USD) | 候选 |
|---|---|---|---|---|---|---|
| 1（克隆自 5433） | SUCCEEDED | deepseek-chat | `ont08-modeling-v2` | 20540/3475 | 0.038486 | 16（#1-#16，全部 PROPOSED；**不用于顶替 v4**） |
| 2 | FAILED | Qwen3.8-27B-4bit（endpoint 宿主机不可达） | `ont08-modeling-v4` | 0/0 | 0 | 0 |
| 3 | FAILED | MiniMax-M3（120s 超时） | `ont08-modeling-v4` | 0/0 | 0 | 0 |
| 4（重试同一 scope） | SUCCEEDED | deepseek-chat | **`ont08-modeling-v4`** | 12157/2928 | 0.025218 | 13（#17-#29，全部带 sourceRefs） |
| 5 | SUCCEEDED | deepseek-chat | **`ont08-modeling-v4`** | 8276/7223 | 0.031811 | 26（#30-#55，含 RULE #55） |

- 发现源：`discovery_source#1`（`probe:THBI Oracle`，status ACTIVE，datasource 1；metadata_snapshot#7，228 表）；
- 模型配置：`llm_config#1`（`deepseek-chat`，endpoint `https://api.deepseek.com/v1`，active，凭据取自克隆密文解密）；
- 候选 #55 → 规则草稿 `rule:PO_TOTAL_QTY_CHECK@1`（L2.02 #4）；
- 候选 #35（审阅阶段修改 objectType=Transaction）→ 草稿 `ont08-35` → release #25（L2.04 #11）。

## 5　逐行实测表与证据

- 逐行实测表（17 行：14 行 D05 + 3 行 A05 待验）：`deliverables/l2-d05-actual-table.csv`
  → 结果：**通过 13 / 待验 1（L2.02 #5 缺定义素材）/ 待验 3（L2.06 归 A05）**。
- R18 风格台账副本（不修改原归档）：`deliverables/l2-d05-r18-ledger-17rows.csv`
- 缺口登记：`deliverables/l2-02-missing-definition-gap.md`
- 产品缺陷登记：`deliverables/defect-ont08-objecttype-preflight-gap.md`
- 证据 JSON：`evidence/l2_01_modeling*.json`、`l2_02_and_12_rule.json`、`l2_02_candidates*.json`、
  `l2_03_canvas_drafts.json`、`l2_03_templates*.json`、`l2_04_publish_draft*.json`、
  `l2_04_app_binding.json`、`rule_rollback_and_lock.json`、`l2_05_restore_14c.json`、
  `l2_05_restore_and_recheck.json`、`l2_05_13_final.json`
- 原始请求/响应：`logs/requests.jsonl`；运行日志：`logs/run_*.log`；前端组件单测：`logs/vitest_ontologyModelingRule.log`

## 6　给下游的约束

1. **A05（L2.06）**：本包未填任何 PASS、未预填正式运行号；正式规则集请用 5433
   `PROCUREMENT_LINE_JUDGEMENT v1`（digest `d51192c9…`）+ `approved-rules.json`（1 条）；
   缺定义素材缺口不影响正式评分（正式 28 题与 approved-rules 已回填）。
2. **D06**：L2 技术证据通过（13/14 通过 + 1 待验缺口）；引用本包 `l2-d05-actual-table.csv` 与证据路径；
   缺陷（objectType 预检/发布不一致）请并入缺陷台账。
3. **D08**：汇总时保留 R3 未签 ⇒ 历史有效期断言保持待验；共享 5433 零写入已核；隔离库演练版本
   （`PO_TOTAL_QTY_CHECK`、release #25/#26/#27/#28/#29）不得当作 5433 现状。
