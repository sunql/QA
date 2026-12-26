# C2 · ONT-07 稳定关系键与回读样本（交 C3 / C4）

- **协议版本**：`v152-int02/1.0`（草稿 / 投影契约）；对象键契约 `backend/app/services/ontology_object_key.py`
- **日期 / 环境**：2026-12-27 · 真实 PostgreSQL `qa_metadata_test_v152_c2@5434` + 完整 ASGI API 链路
- **原始样本**：`relation-keys.samples.json`（`tools/capture_relation_keys.py` 生成）
- **角色**：admin（`ENABLE_KNOWLEDGE_DRAFT=true` 抓取草稿往返；只读面同时可用）

## 1. 键族总表（跨环境稳定：只用编码 / 三元组，不用数据库 id）

| 族 | 键形状 | 出处 | 用途 |
|---|---|---|---|
| 类 | `class:<className>` | `ontology_object_key.classObjectKey` | 四视图同源定位；草稿 / 模板编码一致 |
| 属性 | `property:<className>.<propertyName>` | `propertyObjectKey` | 节点详情 / 草稿项定位 |
| 继承边 | `inheritance:<childClassName>` | `inheritanceObjectKey` | 一个类至多一条继承边 |
| 物理映射边 | `join:<joinKey>` | `joinObjectKey` | `ontology_join.join_key` 稳定键 |
| **语义关系（画布边）** | `relation:<sourceClassName>#<relationType>#<targetClassName>` | `relationObjectKey` | 画布 / 列表 / 卡片 / 树 / 推翻草稿的**同一把键** |
| **语义关系（C1 投影对账）** | `semantic_relation:<sourceClassName>-><targetClassName>:<relationType>` | `draft_semantic_relation.semanticRelationObjectKey` | 发布投影 `objectKeys` / `sourceDigest` 对账 |
| 文档知识关联（身份） | `(documentId, entityType, entityKey, relationType)` | `knowledge/relation_keys.py`（四元组；`document_entity_relation` 当前**无来源列**） | 关联有效期 / 复核 / 盘点 |
| 文档关联（C1 投影 CREATE） | `document_relation:<documentId>:<entityType>:<entityKey>:<relationType>` | `release_projection_service.relationObjectKeys` | 草稿 / 发布对账 |
| 文档关联（C1 投影 UPDATE/DELETE） | `document_relation:#<relationId>` | 同上 | 既有行变更 / 删除对账 |

⚠️ **两个语义关系键不可互换**：画布边键 `relation:A#TYPE#B`（前端高亮 / 选中）与 C1 投影键
`semantic_relation:A->B:TYPE`（发布回执 / 投影状态）；三者（含文档关联四元组）都按
`(source, type, target)` 稳定编码，**不使用数据库 id / 显示名**（同名不同编码可区分）。

⚠️ **同批新类依赖 R4（C3）**：语义关系端点必须是**已发布 / 已存在活类**；同批新建的类
不能在同一个 `SEMANTIC_RELATION` 草稿里直接作为端点（C1 `draft-contract.json` 已注明
"sameBatchNewClass"）。C3 / C4 请先用已发布类关系验证，再消费 C3 的 R4 同批端点能力。

## 2. 回读样本（真实 API）

`relation-keys.samples.json` 包含：

1. `keyFormats`：由真实函数（`ontology_object_key` / `semanticRelationObjectKey` /
   `relationObjectKeys`）计算出的键模板（同一份实现，不是另抄一份字符串）；
2. `readback.graph`：`GET /api/v1/ontology/canvas` 的真实响应字段摘录 ——
   - `relationEdgeKeys`：`relation:SUPPLIER#SUPPLIES#PURCHASE_ORDER`
   - `sampleRelationEdge`：含 `sourceKey` / `targetKey` / `relationType` / `label`
   - `inheritanceEdgeKeys`（若有继承）
3. `readback.canvasClassDetailWithValidityAt`：`GET /api/v1/ontology/canvas/classes/SUPPLIER?validityAt=...`
   - `objectKey` = `class:SUPPLIER`
   - `validityAt` 回显 UTC 时刻
   - `knowledge[]`：文档关联行（`documentId` / `title` / `documentType` / `relationType`），
     按与查询 / 问答 / 引用相同的有效期口径收窄
   - `properties[].objectKey` = `property:SUPPLIER.<prop>`
4. `readback.draftCreateAndReopen`：
   - `POST /api/v1/ontology/canvas/drafts`（`CREATE_RELATION` `PURCHASE_ORDER -[CONTAINS]-> SUPPLIER`）→ 201 item `SEMANTIC_RELATION/CREATE`
   - `GET /api/v1/knowledge-drafts/ont07-relation-key-sample` → 结构一致的草稿项（含 payload 三元组）

## 3. 给 C3 / C4 的消费口径

- **C3（ONT-09 导入 / 恢复）**：模板 `relations[]` 映射 `SEMANTIC_RELATION/CREATE` 时，端点
  用 `className`（= 画布 `class:<code>` 的 `<code>`）、类型用 `ClassRelationType` 白名单；
  同一批次关系键按 `relation:<source>#<type>#<target>` 去重 / 回读，投影对账用 C1 的
  `semantic_relation:<source>-><target>:<type>`；同三元组重复 ⇒ `DUPLICATE_CODE`。
  文档关联键按四元组 + 窗口 `[validFrom, validTo)`，有效期口径消费 R3（见 `boundary-matrix.csv`），
  **不要在导入器里另定一套**。
- **C4（ONT-08 建模采纳）**：`RELATION` 候选映射
  `{sourceClass→sourceClassName, targetClass→targetClassName, relationType}` →
  `SEMANTIC_RELATION/CREATE`；画布读回按 `relation:<source>#<type>#<target>` 定位同一对象；
  同批新类关系等 C3 的 R4，不抢先建。
- **拒绝样例**：重复三元组 / 自环 / 非法类型 / 未知类 / 陈旧修订 / 目标不存在 ⇒
  见 `canvas-roundtrip.md §2.2`。

## 4. 复跑

```bash
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c2' \
  .venv/bin/python ../Harness/changes/2026-12-27-v152-ont-07/tools/capture_relation_keys.py \
  ../Harness/changes/2026-12-27-v152-ont-07/relation-keys.samples.json
```

接收方回执：**待联**（本轮协作方未回复；独立验证样本已交付）。
