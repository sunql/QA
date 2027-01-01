# Q4-D05 · summary ｜ L2 建模、规则与发布实测

**状态**：**DONE_WITH_CONCERNS**
**任务**：Q4-D05（W4 ｜ D线 ｜ 授权实测 ｜ 来源 D03、L2.01–05）
**分支**：`feat/q4-d05-l2-modeling-rule-publish` ｜ **基点**：`e09012c1`（= main）｜ **日期**：2027-01-01
**环境**：隔离库 `5434/qa_metadata_test_q4d05`（5433 只读克隆）＋ ASGI 完整 API 链路 ＋ 真实 DB 身份；共享 5433 零写入
**下游**：Q4-A05（L2.06）、Q4-D06（L1）、Q4-D08（汇总）

---

## 1　一句话结论

14 行 L2 用例逐行实测：**通过 13 / 待验 1（L2.02 #5 缺 definition 真实素材，缺口已登记）/ 无失败**；
L2.06 3 行**保持待验**（归属 A05，未代签）。真实 v4 建模（失败可重试）产出合法 RULE 候选并
完成「候选→规则草稿→四眼审批→发布→绑定隔离应用→边界样本」全链路；
本体草稿「审批绑定摘要 → 发布（四投影分列）→ 副本式回滚 → 投影重放两次」全链路实测通过；
**发现并登记 1 个产品缺陷**（ONT-08 候选 `objectType` 预检放行、发布 422）与若干缺口/风险。

## 2　逐行结果（详见 `deliverables/l2-d05-actual-table.csv`）

| 行 | 用例 | 结果 | 关键真实 ID / 读数 |
|---|---|---|---|
| 1 | L2.01 admin 真实建模 v4（失败可重试/可跟踪） | 通过 | runs 2/3 FAILED → **run#4** SUCCEEDED（`ont08-modeling-v4`, deepseek-chat, 12157/2928, cost 0.025218, 13 候选全带 sourceRefs）；run#5（26 候选含 RULE #55） |
| 2 | L2.01 普通用户重试 403 无候选/来源 | 通过 | `demo_procurement` POST/GET 全 403 `PERMISSION_DENIED`；runs 4→4；UI 源码+vitest 13 passed |
| 3 | L2.02 候选分组处置/双向/重复不增单/DRAFT/生效不变 | 通过 | drafts `ont08-34/-23/-42`；#23 accept / #17 reject / #19 merge / #42 modify / #46/#24 reject / #28 term；重复 accept 409 `ONT08_CANDIDATE_NOT_PENDING`；classes/relations/releases/active 不变 |
| 4 | L2.02 真实 RULE 候选转 DRAFT | 通过 | `from-candidate/55` 201 `draftRef=rule:PO_TOTAL_QTY_CHECK@1`；候选 ACCEPTED；不自动审批/发布；重复 409 |
| 5 | L2.02 缺定义 RULE 422 `RULE_REVIEW_DEFINITION_MISSING` | **待验** | 真实 #16 为自然语言 definition → 422 `RULE_REVIEW_DEFINITION_INVALID`（真素材）；MISSING 素材未产出（不合成）→ `deliverables/l2-02-missing-definition-gap.md` |
| 6 | L2.02 RULE 普通接受/修改 409 零写入 + 普通用户 403 | 通过 | 409 `ONT08_EDIT_NOT_DRAFTABLE`；zeroWrite before==after；普通 403 |
| 7 | L2.02 无真实可消费候选契约结果 | 通过 | 未用任何合成候选；缺口/责任人/补验条件已登记 |
| 8 | L2.03 画布→C5 草稿（来源 null 不按键前缀推断） | 通过 | `ont08-canvas-d05-1` 201 DRAFT `sourceType=null/sourceRef=null`（键前缀 ont08- 不推断）；普通 403；ACTIVE 不变 |
| 9 | L2.03 模板往返/幂等/缺行不删/发布只改快照 | 通过 | preview classes+2/relations+1 base=25；draft `q4d05-tpl-9-a` TEMPLATE_IMPORT+previewDigest `1ee262b3…`；重复 created=false；partial wouldDelete=0；发布 release#26；投影 OK/OK/PENDING/PENDING；再预览 unchanged=2/1 + NO_CHANGES |
| 10 | L2.03 预检/冲突/撤销/JOIN 边界/无权 | 通过 | STALE_REVISION / CROSS_DOMAIN_REFERENCE / DUPLICATE_CODE；JOIN apply 409 `ONT09_JOIN_NOT_DRAFTABLE`；revoke 200 REVOKED；书面结论 R15 C1-review |
| 11 | L2.04 以真实草稿键批准并发布本体 | 通过 | draft `ont08-35`（候选 #35 modify→Transaction）approve 200 digest `355328e4…`（ACTIVE 仍 1）→ publish 200 **release#25** `v2027-d05-11` hash `528be5ce…`；四投影分列；四视图 `class:PurchaseOrderLine` 同键；类行 id=250 validFrom/validTo；**另：候选 #34 draft publish 422 → 缺陷登记** |
| 12 | L2.04 另一人审阅发布规则 + 绑定隔离应用 + 边界样本 | 通过 | 四眼/顺序：未审批 409、自批 409、sunql 审批 200、platuser 发布 200（`PO_TOTAL_QTY_CHECK` v1 digest `0e18e02f…`）；DRAFT/APPROVED evaluate 404、目录只列 PUBLISHED；规则 app `q4d05-isolated-procurement` 查询 A=60/2 行 D1,D6（D1 OVERDUE / D2 DUE_TODAY 不逾期 / 对照 SETTLED/MISSING_DATE/CLOSED_EXCLUDED），无规则对照同 60/2 无规则字段 |
| 13 | L2.05 同身份起/终点 PDF 页区/Excel 单元格 + 版本行键 | 通过 | `l2_reader`（restricted_access=true）：DOC-EVAL-002 catalog 288/ver 31/run 16 page=1；DOC-EVAL-047 catalog 375/ver 126/run 110 5 blocks `A1:E3` 等；起终 locators/versions 全一致；ordinary 403；恢复版#29==#27；重复边 0 |
| 14 | L2.05 副本式恢复前一版本 + 投影重放两次 | 通过（测量） | 跨批回滚 409 `ROLLBACK_BLOCKED_BY_NEWER_RELEASE`；回滚直接前驱 #27 → 副本 **#29** `v2027-d05-rb-14` hash==#27；#28 ARCHIVED、历史 14 行保留；重放两次 attempts 1→2 OK；**R3 未签 ⇒ 历史有效期断言待验**；GRAPH/VECTOR 未重放（隔离红线） |
| 15–17 | L2.06（L2 评分/反例/签署） | **待验** | 归 A05，未代签、无预填运行号 |

**汇总**：17 行中 **通过 13 / 待验 4（1 行缺口 + 3 行 A05）/ 失败 0**。

## 3　规则与语义最终状态（交下游锁定）

- **正式批准规则（5433，唯一正式集）**：`PROCUREMENT_LINE_JUDGEMENT` **v1 PUBLISHED**
  digest `d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef`，
  created_by=admin / approved_by=sunql / published_by=platuser，effective 2027-01-01..2028-01-01；
  `approved-rules.json` rules[] 1 条（已回填）。
- **隔离库演练产物（不进 5433 / 不进 approved-rules）**：
  - 规则：`PO_TOTAL_QTY_CHECK` v1（演练→回滚后 PUBLISHED，effective_to=null，digest `0e18e02f…`）、v2 ARCHIVED（`928428ba…`）、`Q4D05_ORDER_CHECK` v1 APPROVED（不发布）；
  - 语义发布：最终全局 ACTIVE **#29** `v2027-d05-rb-14` hash `f769cfe0…`（= #27 副本，schema v2）；历史 #1/#25/#26/#27/#28 全保留；
  - 应用：`q4d05-isolated-procurement`(规则) / `-norule`(对照) 均 PUBLISHED。
- **5433 零写入**：前后读数一致（`sharedUnchanged=true`）。

## 4　缺陷 / 缺口 / 风险（Concerns）

| # | 项 | 级别 | 说明 / 责任 |
|---|---|---|---|
| C1 | **产品缺陷**：ONT-08 候选 `objectType`（模型域值 ENTITY/DIM/BIZ_HEADER…）候选接受与草稿预检放行、**发布 422** | 高 | `deliverables/defect-ont08-objecttype-preflight-gap.md`；复现 `ont08-34` publish 422；责任 C1+C4（最小修复未做，按纪律登记） |
| C2 | **缺口**：缺 definition 的真实 RULE 候选不可得 ⇒ 422 `RULE_REVIEW_DEFINITION_MISSING` 未实测 | 中 | `deliverables/l2-02-missing-definition-gap.md`；责任 业务建模人员 + C 线 + 环境方；补验条件已列 |
| C3 | **R3 有效期统一裁决未签** ⇒ L2.05 #14 历史有效期断言保持待验 | 中 | `Harness/changes/2026-12-27-v152-ont-07/r3-validity.md`；不代签 |
| C4 | **GRAPH/VECTOR 真实投影重放未做**（共享 Neo4j:7688 / Milvus:19530 可达，按隔离红线未写） | 中 | 重放仅覆盖 DOCUMENT_RELATION / SEMANTIC_RELATION；真实图/向量重放待隔离实例（C1/C5） |
| C5 | **跨 schema 回滚（v1 释放 → 当前 v2）被 409 拒绝**；最终恢复演练改用克隆库 v2 基线 #23 | 中 | 契约保护（manifest schemaVersion v1≠v2）；下游若需正式回滚需在 v2 快照链上操作 |
| C6 | `POST /semantic/releases` 编译接口在克隆存量数据上 **500**：`business_object PR.header_class_id=NULL` | 中 | `logs/run_l2_05_restore_14b.log`（失败现场保留）；责任 C1/B02 + 数据 owner（补 PR 的 header 类） |
| C7 | 规则回滚把恢复版本 `effective_to` 置 **null**（`PO_TOTAL_QTY_CHECK` v1：原 2028-01-01→null） | 中 | 实现观察（`business_rule/rule_catalog_service.rollback`）；正式规则未回滚，不受影响；后续若生产回滚需书面确认有效期口径 |
| C8 | `/ontology/export` 再预览因 5433 存量类含中文非法编码（8 处，如「资产台账」）报 `INVALID_CODE` | 低-中 | 存量数据质量问题，非本包模板样本；已改用原模板再预览+NO_CHANGES 证明往返 |
| C9 | 真实模型调用为**外部 API**（`https://api.deepseek.com/v1`，2 次成功 run 合计成本 0.057029 USD；2 次失败 run 0 token） | 低 | 凭据来自克隆 `llm_config#1`；非隔离模型；已如实记录 |
| C10 | 克隆库 5433 存量含 15 个 tombstone 类（含 DWD_ARRIVAL_NOTICE 等），导致部分真实候选接受时 `UNKNOWN_CLASS` | 低 | 属库存量；已记录实际行为并用可消费候选完成 #3 |
| C11 | UI 证据为前端源码 + 组件单测（13 passed），未跑真实浏览器截图 | 低 | 真实浏览器交互待 C5 |
| C12 | 隔离库身份预处理：`platuser.must_change_password=false`（仅 5434） | 低 | 克隆账号自带 `must_change_password=true`，不改则发布人无法调用 API；已记录 |
| C13 | 隔离库业务对象/数据集/知识快照等种子数据为 D05 实测准备（真实 PG 行，非合成候选） | 低 | D1–D7 为合同固定样本链；非候选素材 |

## 5　没有做（边界）

未改产品代码/测试/CI/迁移/i18n；未写 5433；未写 Oracle/MySQL/Neo4j/Milvus；
未代签 L2.06；未 push / 未开 PR / 未合并；未修改 R18 原归档与题签/争议数据。

## 6　交付物清单

| 文件 | 内容 |
|---|---|
| `baseline.md` | 环境/分支/克隆方式/身份/起点事实/改动边界 |
| `design.md` | 环境身份方案、14 行设计、规则链与回滚演练设计、缺陷/缺口处置 |
| `tasks.md` | T1–T15 分解与执行记录、纪律 |
| `verification.md` | 命令/退出码/读数/自检/待验 |
| `rollback.md` | 回退对象、5433 零写、5434 回退点与重建、恢复演练语义、残留检查 |
| `summary.md` | 本文件 |
| `deliverables/l2-d05-actual-table.csv` | **逐行实测表 17 行 × 14 列（14 行 D05 + 3 行 A05 待验）** |
| `deliverables/l2-d05-r18-ledger-17rows.csv` | R18 风格台账副本（不修改原归档） |
| `deliverables/handoff-a05-d06-d08.md` | 实际激活规则/语义/来源版本与证据、下游约束 |
| `deliverables/l2-02-missing-definition-gap.md` | L2.02 #5 缺口（真人素材/责任/补验条件） |
| `deliverables/defect-ont08-objecttype-preflight-gap.md` | 产品缺陷（复现/影响/责任） |
| `artifacts/final-state.json` | 交付时 5433/5434 状态快照 |
| `tools/` | `q4d05_env.py` + 12 个实测/生成脚本（可复核） |
| `evidence/` | 16 个结构化证据 JSON |
| `logs/` | `requests.jsonl`（239 次 HTTP）+ 运行命令摘要 + 失败现场 + 前端单测日志 |
