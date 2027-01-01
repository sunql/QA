# Q4-D05 · design ｜ L2 建模、规则与发布实测

**任务**：Q4-D05 ｜ **日期**：2027-01-01 ｜ **候选**：`e09012c1`

## 1　目标

按 D03 用例集（14 行归 D05 + 3 行归 A05）与 R18 原合同逐行实测 L2.01–L2.05，
产出逐行 actual/expected、真实 ID、证据与状态；交付下游 A05/D06/D08 所需的
「实际激活的规则 / 语义 / 来源版本与证据」；L2.06（3 行）不提前填 PASS。

## 2　环境与身份方案

- **隔离库**：5434 `qa_metadata_test_q4d05`。起点为空库（alembic 0235），从 5433 只读
  `pg_dump` 克隆得到真实存量数据（含真实候选 #1-#16、真实用户/角色、真实文档与解析块、
  真实本体/语义发布、真实业务规则 #1、真实 llm_config）。
- **API 链路**：`app.tests._testapp.buildTestApp` + `httpx.ASGITransport`（完整路由/依赖/服务/真实 PG），
  身份用 `X-User-Id`（stub，依赖层按 DB 加载 roles）注入真实 DB 账号：
  admin（建模/治理）、sunql（审批）、platuser（发布）、demo_procurement（普通用户）、l2_reader（≥L2 密级）。
- **许可与授权前提**（用户 2027-01-01）：签字默认 sunql；授权都通过 admin 授权；首批业务规则已发布。
- **真实模型**：使用克隆库 `llm_config#1 deepseek-chat` 的真实端点（prompt 版本为代码内
  `ont08-modeling-v4`）；失败重试用不可达/超时的 active 配置（#3/#9）制造真实 FAILED 记录。

## 3　14 行执行设计

| 行 | 设计 | 关键断言 |
|---|---|---|
| L2.01 #1 | admin POST `/ontology-modeling/runs`（source 1，真实表集）先失败后重试 | 失败可重试；run/prompt=ont08-modeling-v4/model/candidates/sourceRefs；admin 可跟踪 |
| L2.01 #2 | 普通用户同 body POST + GET runs/candidates/run/candidate | 403；响应无候选/来源；零写入；前端提示源码+单测 |
| L2.02 #3 | 真实候选按类/属性/关系 accept/modify/reject/merge/term + 重复 accept | 双向可查；重复不增单；DRAFT；生效表与 ACTIVE 不变 |
| L2.02 #4 | 真实 v4 RULE 候选 #55 → `from-candidate/55` | 201 `draftRef=rule:PO_TOTAL_QTY_CHECK@1`；候选 ACCEPTED；不自动审批/发布；重复 409 |
| L2.02 #5 | 真候选 #16（definition 为自然语言）→ `from-candidate/16` | 422 INVALID（真素材）；MISSING 无素材 → 待验+缺口（不合成） |
| L2.02 #6 | admin accept/modify RULE #55/#16；普通用户同请求 | 409 `ONT08_EDIT_NOT_DRAFTABLE` 零写入；普通 403 |
| L2.02 #7 | 契约结果登记 | 未使用合成候选；缺口/责任人/补验条件落盘 |
| L2.03 #8 | 画布 validate/drafts（CREATE_RELATION），draftKey 故意 `ont08-` 前缀；普通用户写 | 合法入口落正确 key；sourceType=null 不按键前缀推断；403 零写入；ACTIVE 不变 |
| L2.03 #9 | 合法模板（同批 2 类 + 1 关系）preview/apply/重复/换键/独立样本/缺行/审批发布/导出往返 | TEMPLATE_IMPORT+previewDigest+baseReleaseId 反查；幂等零重复；缺行不删；发布只改快照；独立样本不覆写同键 |
| L2.03 #10 | preflight 合法 PROPERTY / STALE_REVISION / 跨批占用 CROSS_DOMAIN_REFERENCE / 重复行 / JOIN 模板 apply / revoke / 普通用户 403 | 冲突码正确零写入；草稿可撤销；JOIN 设计边界引用 R15 C1-review 书面结论 |
| L2.04 #11 | C5 真实草稿键（#34 暴露缺陷；#35 修改后接受）审批（绑定摘要）+ 发布 | ACTIVE 不变直到发布；四投影分列；四视图同键 `class:PurchaseOrderLine`；来源反查一致 |
| L2.04 #12 | 规则四眼/顺序/仅 PUBLISHED 可执行（evaluate 404 / 目录不可选）；绑定隔离应用（有规则/无规则对照）查询 D1-D7 | D2 DUE_TODAY 不逾期、D1 OVERDUE；对照不变；manifest rules.items 锁定 v1 |
| L2.05 #13 | 同身份 l2_reader 起/终点读 PDF(288)/XLSX(375) blocks 与版本、画布节点；管理员读旧/发布/恢复版行键 | locators/versions 一致；无重复关系；缓存读新；旧↔发布↔恢复可核对 |
| L2.05 #14 | v1 快照回滚拒绝负例；v2 基线两批发布：#27/#28 → 回滚到 #27 副本 #29；跨批回滚拒绝；重放投影两次 | 副本式保留历史；不覆盖后续批次；重放两次 attempts 1→2 OK 无重复；R3 未签历史断言待验 |

## 4　规则链设计（L2.02 / L2.04）

```
真实 v4 候选 #55 ──from-candidate──► rule:PO_TOTAL_QTY_CHECK@1 DRAFT
   │ approve(sunql≠created_by admin) → APPROVED（evaluate 404 / 目录不可选）
   │ publish(platuser) → PUBLISHED effective 2027-01-01..2028-01-01 digest 0e18e02f…
   └ 绑定隔离应用 manifest rules.items [{code,version:1}] → 查询 D1–D7 规则求值参与筛选
正式已批准规则：PROCUREMENT_LINE_JUDGEMENT v1（5433 #1，digest d51192c9…，四眼 sunql，发布 platuser）
演练回滚：PO_TOTAL_QTY_CHECK v1(retire→v2→rollback→v1 PUBLISHED, v2 ARCHIVED)（仅隔离库）
```

## 5　回滚演练设计（L2.05 #14）

1. 保留负例：v1 schema 发布 #25/#1 回滚 → 409（manifest schemaVersion v1≠v2）；
   非直接前驱 #23 回滚 → 409 `ROLLBACK_BLOCKED_BY_NEWER_RELEASE`；
2. v2 基线：`activate #23`（克隆库 v2 VALIDATED 全局快照）；
3. 两批发布：`q4d05-r14c-c`(类 A) → #27，`q4d05-r14c-d`(类 B) → #28（base=#27）；
4. 回滚到直接前驱 #27 生成副本 #29（`v2027-d05-rb-14`，manifestHash 与 #27 逐字相同，
   #28 归档，治理差异回滚：类 B 软删，类 A 保留）；
5. 重放投影两次（仅 `DOCUMENT_RELATION`/`SEMANTIC_RELATION`，不触发共享 Neo4j/Milvus）；
6. 终点同身份复读与版本行键/引用/版本/缓存核对（L2.05 #13）。

## 6　缺陷与缺口处置

- **缺陷登记**：`deliverables/defect-ont08-objecttype-preflight-gap.md`（候选 objectType 预检放行、
  发布 422；不改产品代码）；
- **缺口登记**：`deliverables/l2-02-missing-definition-gap.md`（缺 definition 真实候选不可得）；
- **不代签**：L2.06 3 行留 A05；R3 未签保留「历史有效期断言待验」；GRAPH/VECTOR 真实投影重放待隔离实例。
