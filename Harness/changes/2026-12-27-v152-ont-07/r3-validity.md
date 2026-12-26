# R3 · 有效期统一裁决（C2 承接 C1 INT-02）

- **日期**：2026-12-27 · **状态**：**未签认 ⇒ 沿用现行左闭右开；仅交 `boundary-matrix.csv`，旧 C02/C09 原两项保持待验**
- **原裁决材料**：`Harness/changes/2026-12-27-v152-int-02/boundary-decision.md`
- **唯一判定入口**：`backend/app/services/knowledge/relation_validity.py`（`VALIDITY_END_IS_INCLUSIVE=False`）
  + `backend/app/services/knowledge/validity_time.py`（业务时区 / 请求时点解析）
- **对照表（交付 B1 / B3 / A3）**：`boundary-matrix.csv`
- **机器可读证据**：`boundary-matrix.csv` 由真实 PG 集成测试
  `backend/app/tests/integration/test_v152_ont_07_validity.py`
  （`V152_C2_EVIDENCE_DIR` 置为本归档目录时写出）实测生成。

## 1. 现行口径（未签认，不改历史）

| 项 | 口径 |
|---|---|
| 关联窗口 | **左闭右开** `[valid_from, valid_to)`；`valid_from == now` 生效，`valid_to == now` **已过期** |
| 无起点 / 无终点 | `valid_from IS NULL` = 立即生效；`valid_to IS NULL` = 长期有效；两列皆空 = 恒有效（存量行零改写） |
| 文档级 | 只有 `effective_date`（DATE 起点左闭：`effective_date <= 业务日` 生效；`>` 剔除）；`status` 须 ACTIVE；无结束时刻列 |
| 时区 / 精度 | 比较一律**绝对 UTC 时刻**；请求 `validityAt` 的 naive ISO 按签署业务时区 **Asia/Shanghai（固定 UTC+8，无夏令时）** 解释并归一到 UTC；秒级边界用相邻 1 秒样本验证；响应回显 UTC ISO 时刻 |
| 重叠 / 接续 | 同一 `(documentId, entityType, entityKey, relationType)` 重叠窗口拒绝（写 API 与草稿预检均 `RELATION_VALIDITY_OVERLAP`）；接续 `[t1,t2)` + `[t2,t3)` 允许共存 |
| 草稿 | `DOCUMENT_RELATION` 草稿（改窗口）未发布 ⇒ 五面仍按生效表旧窗口（草稿不生效） |
| 未传 `validityAt` | 默认（`KNOWLEDGE_RELATION_VALIDITY_ENTRIES` 为空）保持旧行为：不启用关联有效期过滤（逐面 `legacy_*` 列单列） |

## 2. `boundary-matrix.csv` 读取方式

**五个面（同一版本 / 同一生效快照 / 同一业务时点）**：

| 面 | 实际入口（本包实测） | 结果列 |
|---|---|---|
| 画布 | `GET /api/v1/ontology/canvas/classes/{code}?validityAt=…` | `canvas_knowledge_present` / `canvas_validity_at_echo` |
| 查询 | `POST /api/v1/procurement/knowledge/documents/search`（`validityAt` + `effectiveAt=业务日`） | `query_entity_keys_hit` / `query_related_entities_contains` |
| 推荐（对象知识正式依据） | `GET /api/v1/object-knowledge/workbench/{code}/knowledge?validityAt=…` | `recommendation_formal_present` / `recommendation_basis_status` / `recommendation_effective`（`basisStatus == VERIFIED`） |
| 问答 | `chat_document_context.buildDocumentContextResult(validityAt=…, effectiveAt=业务日)`（真实 PG + 注入检索命中） | `qa_context_has_document` / `qa_related_entities_contains` |
| 引用（证据附带对象） | 同一问答证据的 `related_entities`（与查询证据同源 `buildDocumentEvidence`） | `citation_related_entities_contains` |

- `expected_relation_state`：`EFFECTIVE` / `EXPIRED` / `NOT_YET_EFFECTIVE` / `REJECTED` / `ALLOWED`；
- `all_surfaces_consistent`：五面**有效可见性**是否全部等于期望（`true` 表示一致）；
- `legacy_canvas_present` / `legacy_query_hit`：**不传 `validityAt`** 的旧行为（与启用时点分开记录，
  不作为新口径通过依据）；
- `version_scope = current_effective_same_snapshot`：同一 DB 生效快照（草稿不参与）；
- `evidence_node`：产生该行的真实 PG 测试节点。

⚠️ **「推荐」面说明**：仓内当前没有独立「关联推荐」服务消费 `document_entity_relation` 有效期窗口；
唯一按有效期给出推荐/依据状态的是对象知识面板的 `formal[].basisStatus`（`VERIFIED` /
`NOT_YET_EFFECTIVE` / `EXPIRED`）。若后续 C4/推荐面消费文档关联，必须复用同一 `validityAt` 口径。

## 3. 覆盖项

| 要求 | 矩阵样本 |
|---|---|
| 起点前 / 起点 / 终点前 / 终点 / 终点后 | `BOUND_BEFORE_START` / `BOUND_START` / `BOUND_BEFORE_END` / `BOUND_END` / `BOUND_AFTER_END` |
| 无截止 | `UNBOUNDED_NO_WINDOW`（两列皆空）、`OPEN_ENDED_NO_VALID_TO`（仅有起点） |
| 时区转换 | `TZ_NAIVE_START_SHANGHAI`（19:00 → 11:00Z 生效）、`TZ_NAIVE_END_SHANGHAI`（21:00 → 13:00Z 过期）、`TZ_OFFSET_START_PLUS08`（显式 +08:00 等价） |
| 文档级生效日 / 状态 | `DOC_BEFORE_EFFECTIVE_DATE`（业务日早于生效日 → 五面均不可用）、`DOC_ON_EFFECTIVE_DATE`、`DOC_STATUS_EXPIRED` |
| 重叠 / 接续 | `OVERLAP_REJECTED`（写 API `409 RELATION_VALIDITY_OVERLAP`；草稿预检同码）、`ADJACENT_ALLOWED`（`201`） |
| 草稿不生效 | `DRAFT_PENDING_NOT_EFFECTIVE`（草稿拟把 `validTo` 改为起点，未发布 ⇒ 五面仍按旧窗口有效） |
| 画布实现 | 画布节点详情新增可选 `validityAt`；启用时复用 `resolveEffectiveRelations(validityAt)`（含未决候选排除）与文档级闸（`ACTIVE` / `ai_context_enabled` / `effective_date <= businessDate`）；未传且开关未列 ⇒ 旧行为 |

## 4. 交接与待签

- **交 B1 / B3 / A3**：本文件 + `boundary-matrix.csv`（B1 作为查询时点口径对照；B3 三库边界以此为准；
  A3 真实回答对照同一边界）。
- **交 C3 / C4**：稳定关系键与回读样本见 `relation-keys.md` / `relation-keys.samples.json`；
  有效期消费本表，不在导入器 / 候选适配里重定。
- **未签认处置**：不改 `VALIDITY_END_IS_INCLUSIVE`、不改历史数据；旧 C02/C09 原两项
  （「关联含终点 / 文档右开」）保持**待验**；若业务与技术签认统一左闭右开 ⇒ 引用本矩阵与签认；
  若改右闭 ⇒ 先按 `boundary-decision.md §4` 列历史影响与恢复计划，再统一调整公共判定 / 查询 / 缓存
  并重跑本矩阵。

## 5. 复跑

```bash
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
V152_C2_EVIDENCE_DIR='/…/Harness/changes/2026-12-27-v152-ont-07' \
  .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v152_ont_07_validity.py
```
