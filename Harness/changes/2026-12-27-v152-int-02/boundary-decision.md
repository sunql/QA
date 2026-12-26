# V1.5.2 INT-02 · 有效期边界裁决（C02 / C09 原断言差异）

**状态**：**待业务与技术负责人签认（未签认前不改历史数据，不把两个互斥口径同时记通过）**
**当前主线代码口径**：`backend/app/services/knowledge/relation_validity.py::VALIDITY_END_IS_INCLUSIVE = False`（左闭右开 `[validFrom, validTo)`，关联不含终点）
**引用迁移**：`0225_relation_validity_window.py`（加 `valid_from` / `valid_to` 两列，可空，存量行零改写）；`0226`（放宽唯一索引为部分唯一，存量不变量由 `uq_doc_rel_unbounded` 保住）
**本包动作**：**只列边界样本与历史影响、给出建议**；**未改** `VALIDITY_END_IS_INCLUSIVE`，**未改**历史数据，**未**把 C02/C09 同时记通过。

## 1. 原断言差异（任务书 §4「原断言差异」）

| 编号 | 原版对照文本（摘要） | 当前主线实际 | 判定 |
|---|---|---|---|
| C02 | 按签署时区**区分**「关联右闭」与「文档右开」 | 关联已定稿**左闭右开**（`VALIDITY_END_IS_INCLUSIVE=False`）；文档级口径亦**不含终点**（见 §2） | **不一致 ⇒ 须签认统一口径** |
| C09 | 同一结束瞬间：**现行关联含终点**，文档排除终点 | 现行关联**不含**终点（`valid_to == moment ⇒ EXPIRED`）；文档 `effective_date > effectiveAt` 剔除（起点左闭，无「结束瞬间」列） | **不一致 ⇒ 须签认统一口径** |

> 主控任务书原文：「当前主线 VALIDITY_END_IS_INCLUSIVE=False，关联与文档均不含终点。先列出边界样本和历史影响，建议统一左闭右开，由业务和技术负责人签认，未签前不改历史数据、不把两个互斥口径同时记通过。」

## 2. 当前主线两侧口径（取证）

### 2.1 关联侧（`document_entity_relation.valid_from / valid_to`）

唯一判定入口：`app/services/knowledge/relation_validity.py`

| 条件 | 判定 |
|---|---|
| `valid_from IS NULL` | 立即生效（无起点） |
| `valid_to IS NULL` | 长期有效（无终点） |
| 两列皆空 | **恒有效**（= 0225 之前存量行语义 ⇒ 零改写） |
| `valid_from > now` | `NOT_YET_EFFECTIVE` |
| `valid_to <= now`（当前 `VALIDITY_END_IS_INCLUSIVE=False`） | `EXPIRED`（**终点那一瞬间已过期**） |
| 其余 | `EFFECTIVE` |
| 比较基准 | **绝对 UTC 时刻**（naive 视作 UTC）；签署业务时区常量 `RELATION_VALIDITY_TIMEZONE = "Asia/Shanghai"` 仅作口径说明，**不参与比较** |
| 冲突 | 同一 `(documentId, entityType, entityKey, relationType)` 区间不得重叠 ⇒ 409 `RELATION_VALIDITY_OVERLAP`；接续 `[t1,t2)` + `[t2,t3)` 允许共存 |

### 2.2 文档侧（`document_catalog.effective_date`）

`app/services/knowledge/document_search.py::filterDocumentHits`

```python
if effectiveAt is not None and catalog.effective_date is not None and catalog.effective_date > effectiveAt:
    continue  # 未来生效 ⇒ 剔除；生效期未知 ⇒ 保留
```

- 文档**只有生效起点** `effective_date`（DATE），**没有结束时刻列**；
- `effective_date == effectiveAt` ⇒ **保留**（起点左闭）；
- 文档失效由 `catalog.status`（`ACTIVE` / `EXPIRED` / `ARCHIVED`）控制，而非时间终点；
- 原断言「文档右开 / 排除终点」在当前主线**无对应的文档结束列可构造** ⇒ 只能以「未来生效排除」验证起点左闭。

## 3. 边界样本（同一业务时点 `2026-12-01T00:00:00Z`）

关联窗口样本：`validFrom = 2026-06-01T00:00:00Z`，`validTo = 2026-12-01T00:00:00Z`；文档样本：`effective_date = 2026-06-01`（无结束列）。

| 样本 | 查询时点（UTC） | 关联判定（当前主线） | 文档判定（当前主线） | 说明 |
|---|---|---|---|---|
| 开始前 | 2026-05-31T23:59:59Z | 不生效（`NOT_YET_EFFECTIVE`） | 未来生效 ⇒ **剔除** | 两侧一致（均未开始） |
| 起点 | 2026-06-01T00:00:00Z | **生效**（左闭） | `effective_date == effectiveAt` ⇒ **保留** | 两侧一致（左闭） |
| 区间内 | 2026-09-01T00:00:00Z | 生效 | 保留 | 一致 |
| 结束时（终点瞬间） | 2026-12-01T00:00:00Z | **已过期**（`EXPIRED`，右开，不含终点） | 主线无结束列；`status=ACTIVE` 且起点已过 ⇒ **保留** | **口径不可直接同刻对照**；原断言要求「关联含终点、文档排除终点」与当前主线互斥 |
| 终点之后 | 2026-12-01T00:00:01Z | 已过期 | 保留（仍只有起点） | 文档无终点概念 |
| 重叠区间 | 新增 `[2026-03-01, 2026-09-01)` | **409 `RELATION_VALIDITY_OVERLAP`** | 不适用 | 重叠拒绝 |
| 接续区间 | 新增 `[2026-12-01, 2027-06-01)` | 允许（不属于重叠） | 不适用 | 左闭右开的直接推论 |
| 空终点 | `validTo = NULL` | **长期有效** | 不适用 | 存量行语义 |
| 两列皆空 | 无期限 | **恒有效** | — | 存量行零改写 |

> 读侧证据：`backend/app/tests/integration/test_v15_int02_draft.py::test_关联有效期按查询时点判定` / `test_关联区间重叠被拒绝` 与 `backend/app/tests/unit/test_v15_int02_draft.py` 的边界/重叠单测（均在隔离 PG 实跑）；文档侧起点口径有既有单测 `backend/app/tests/unit/test_knowledge_document_search.py::test_filterByEffectiveDateKeepsUnknown`（未来生效剔除、生效期未知保留）。

## 4. 历史影响评估

| 项 | 结论 |
|---|---|
| 存量关联行 | 0225 前所有行 `valid_from/valid_to` 均 NULL ⇒ **恒有效** ⇒ 口径变化**无影响**；本包**未 UPDATE 任何历史行** |
| 带显式 `valid_to` 的行 | 仅 0225 写入口（`POST/PUT /api/v1/documents/relations` 带窗口）创建；变更只影响 `valid_to == 查询时点` **那一个瞬间**：V1.4 右闭（仍有效）→ V1.5 左闭右开（已过期） |
| 冲突判定 | 右闭 → 左闭右开后，接续区间 `[t1,t2)`+`[t2,t3)` 由「冲突」变为「允许共存」（0226 放宽唯一索引已支持） |
| 文档侧 | `filterDocumentHits` 未改动；无历史数据改写 |
| 生产数据 | **本批不放行生产**；生产实际带窗口行数 = `unknown`（未连接生产库） |

## 5. 建议与签认

**建议**：**两侧统一左闭右开 `[from, to)`**（关联终点不含；文档只有起点、无结束列，保持起点左闭；若未来文档引入结束列，同取右开）。理由：与 V1.5 计划 §6、任务书 §2.2 一致；`RELATION_VALIDITY_TIMEZONE = "Asia/Shanghai"` 作为签署业务时区仅用于整点换算与对外说明，比较统一用绝对 UTC 时刻；现有 #274 右闭口径只差一个瞬间，主线常量已钉在一处。

**签认栏（待签，未签前 C02 / C09 记「待签认」，不记通过）**：

| 角色 | 结论（同意统一左闭右开 / 其他） | 签字 | 日期 |
|---|---|---|---|
| 业务负责人（采购 / 生产） | 待填 | 待填 | 待填 |
| 技术负责人（C/B 线） | 待填 | 待填 | 待填 |

**未签认时的处置**：
1. 不改 `VALIDITY_END_IS_INCLUSIVE`；不改历史数据；
2. 不把「关联右闭 / 文档右开」与「统一左闭右开」同时记通过；
3. C02 / C09 在本包交付结论中保留 **待签认（代码现状=统一左闭右开，证据已列）**；
4. 若签认为「关联右闭」⇒ 只改 `VALIDITY_END_IS_INCLUSIVE = True` 一处 + 更新对应边界单测/集成断言（已有常量开关），并需单独批准数据口径变更。
