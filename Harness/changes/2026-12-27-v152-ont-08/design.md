# V1.5.2 C4 · ONT-08 设计（交接字段与契约）

## 1. 候选 → 草稿 / 审阅映射（SSOT）

| 候选类型 | 去向后端 | 草稿 kind / operation | 载荷映射 |
|---|---|---|---|
| `OBJECT` | C1 草稿 | `CLASS` / `CREATE` | 候选 payload 去身份键（`className` 走草稿项身份） |
| `PROPERTY` | C1 草稿 | `PROPERTY` / `CREATE` | `className` + `propertyName` + 其余白名单字段 |
| `DESCRIPTION` | C1 草稿 | `CLASS` 或 `PROPERTY` / `UPDATE` | `description`；目标须已生效（见 §4 已知限制） |
| `METRIC_LINK` | C1 草稿 | `DOCUMENT_RELATION` / `CREATE` | `documentId` + `entityType=ONTOLOGY_METRIC` + `entityKey=metricName` + `relationType=OTHER` |
| `RELATION`（V1.5.2 新增） | C1 草稿 | `SEMANTIC_RELATION` / `CREATE` | `sourceClass`→`sourceClassName`、`targetClass`→`targetClassName`、`relationType`、可选 `description`（**不整包透传**） |
| `TERM` | 术语字典待审候选 | — | 映射目标类未生效 ⇒ **延后绑定**并写事件备注（#308 已修） |
| `RULE` | **等 B2（RULE-01）审阅契约** | — | 未合入前返回 `409 ONT08_EDIT_NOT_DRAFTABLE`（`details.pendingPackage=RULE-01`；不写草稿、不发布） |

草稿键：仍为**一候选一草稿** `draftKey = ont08-{candidateId}`（`DRAFT_KEY_PREFIX`）。
接受 / 修改只调用 `draftChangeService.openDraft`（**不调用 publish**）。

## 2. 接口契约

### 2.1 新增：按批作废候选

```
POST /api/v1/ontology-modeling/candidates/void   （admin）
{"candidateIds": [1, 2, ...], "note": "..."}      （1..200 条）
→ 200 {"voidedIds": [...], "skippedIds": [...]}
```

- 只作废 `PROPOSED` / `INVALID`；
- 已决（`ACCEPTED` / `MODIFIED` / `MERGED` / `REJECTED`）、已 `VOID`、不存在的 id ⇒ 进 `skippedIds`（**不覆盖人工决定、不重复写事件**）；
- 每条作废写 `modeling_candidate_event(action=VOID)` 保留审计；
- `VOID` 纳入 `DECIDED_STATUSES` ⇒ 同范围再提取冻结内容、不复活。

### 2.2 行为增强：候选读面按当前授权过滤

- `GET /candidates`、`GET /candidates/{id}`、`GET /candidates/{id}/events`、`POST accept|modify|merge|reject` 均以 `actor=user` 走 `filterVisibleCandidates`（表授权 + 文档状态 / 密级 / AI 上下文）；
- 不可见（或不存在）⇒ **404**（不泄露存在性 / 数量）；
- admin 表权限旁路仍生效；文档侧（过期 / 归档 / `ai_context_enabled=false` / 密级）对 admin 同样过滤。

### 2.3 提示契约 v3

`PROMPT_VERSION = "ont08-modeling-v3"`：system 提示新增 **RELATION `relationType` 白名单**，由 C1 `draft_semantic_relation.SEMANTIC_RELATION_TYPES`（= `ClassRelationType`）**同源渲染** ⇒ 模型不再发明 `ONE_TO_MANY` 之类（真实模型首轮实测问题）。

## 3. 交接字段（下游消费）

### 3.1 交 C1（INT-02）

- 协议：`v152-int02/1.0`；消费行 = `consumerMapping.C4_ONT-08_modeling.RELATION_candidate`；
- 成功样例：`POST /candidates/{id}/accept` → 200 `{draftRef: "ont08-{id}"}`；`GET /api/v1/knowledge-drafts/{draftRef}` 回读 `items[0].kind=SEMANTIC_RELATION`、`operation=CREATE`、payload 为三元组 + description；
- 拒绝样例：端点类不存在 / 未生效 ⇒ `422`，`details.code=UNKNOWN_CLASS`；自环 / 非白名单类型 / 重复三元组同理按 C1 问题码返回；
- 生效表不变：`ontology_relation` / `semantic_release` / `ontology_class` 行数在接受前后一致。

### 3.2 交 B2（RULE-01）

- 协议：**待 B2 发布**（本基线未合入）；
- 当前行为：`RULE` 候选 `accept/modify` ⇒ `409`，`details.code=ONT08_EDIT_NOT_DRAFTABLE`、`details.candidateType=RULE`、`details.pendingPackage=RULE-01`；
- B2 契约合入后复跑：`test_rule_candidate_remains_blocked_pending_b2_review_contract` 与 `test_rule_candidate_is_not_draftable`（预期改为审阅单号映射）。

### 3.3 交 A5（评测）

- 交付：`candidate-score.csv`（逐类 correct / missed / falsePositive / decided / adopted / adoptionRate / elapsedMs）与 `modeling-trace.json`；
- 口径：`proc-truth-v1`，字符串精确匹配（类名英文惯用 + 属性驼峰）；**首轮基线不是正式准确率**；未人工审阅 ⇒ `adoptionRate=null`。

## 4. 已知限制（如实登记）

1. **跨候选草稿依赖（一候选一草稿）**：同一次运行各候选各自 `draftKey` ⇒
   - `RELATION` 端点类必须**已生效**（**已发布类关系**已测：`CONTAINS` 等进入 `SEMANTIC_RELATION/CREATE` 草稿）；同批新建类未发布 ⇒ `422 UNKNOWN_CLASS` ⇒ **等 C3 的 R4（同批端点与关系恢复）**后再验同批新类关系；
   - `DESCRIPTION` 指向同批新建类 / 属性 ⇒ `409 ONT08_EDIT_NOT_DRAFTABLE`（先发布类再处置说明）；
   - 需按「类 → 发布 → 关系 / 说明」顺序处置，或对单条使用「修改后接受」补合法值。
2. **RULE 候选**：**等 B2 审阅协议**（当前 409 `ONT08_EDIT_NOT_DRAFTABLE`，`pendingPackage=RULE-01`；不静默降级）。
3. **业务时点（validityAt）**：**等 C2 的 R3（有效期统一裁决）**；本包未自定业务时点口径（建模范围文档仍按既有 `status`（EXPIRED/ARCHIVED）/ `ai_context_enabled` / 密级过滤，不消费 `validityAt`）。
4. **表级撤权**：建模端点 admin-only，admin 在表授权侧为全表旁路 ⇒ 表撤权只能由非管理员身份在服务层 `filterVisibleCandidates` 验证（真实 PG 用例）；文档级撤权（过期 / 归档 / 关 AI）可在 HTTP 全链路验证。
5. **批量作废仅后端 API**：本轮未加前端批量选择 UI（历史候选处置 / 回退由 admin API 操作）。
6. **真实浏览器走查待验**：本地无隔离前后端部署与浏览器会话（共享 `qa-frontend` 容器不用于本任务）；组件测试 + `tsc -b` + `vite build` 已绿，浏览器走查（窄屏 / 键盘 / 截图）保留待验。
7. **真实模型基线**：单次运行（固定采购三表 + 两份制度标识）；命名口径未归一（如 `property:PurchaseOrder.orderNo` vs `poNo`）会同时计漏检 + 误判；`adoptionRate` 需人工处置后才非空。本地 oMLX 端点不可用时**只签契约结果**（本次可用 ⇒ 已跑真实基线）。
8. **共享服务边界**：按 APP-02 增补版总控 §3，本包**只改候选适配**（`services/ontology_modeling/*` + `api/v1/ontology_modeling.py` + 建模前端/测试）；**未改** `draft_change_service.py` / `draft_manifest.py` / `draft_semantic_relation.py` 等共享服务（按 C2→C3→C4 复核合入）。

## 5. 安全与不可变

- 接受 / 修改 / 批量作废**只写 `modeling_*` 与知识草稿表**；不写本体生效表、不发布、不执行业务库写；
- 候选载荷 / 事件快照只带标识，无受限原文；二次授权过滤在**分页前**不可见的整条剔除（与既有 `listCandidates` 过滤后返回同口径）；
- 不可变：新增产出 `VoidOutcome` 为 frozen dataclass，前端 `splitList` 纯函数。
