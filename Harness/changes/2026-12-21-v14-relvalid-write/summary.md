# 变更：关联有效期窗口写入口（V1.4 关系有效期缺口 · 补做线）

- **日期**：2026-12-21　｜　**分支**：`feat/v14-relvalid-write`（**未 push / 未开 PR / 未合并 / 未部署**）
- **基线 HEAD**：`2fed8ffd`（最新 main；含 #274 关系有效期包，迁移 head = `0225`）
- **上游归档**：`Harness/changes/2026-12-21-v14-ont04-relvalidity/`（读侧与列语义，**已合入 main**）
- **迁移**：**无**（复用已在 main 的 `0225_relation_validity_window.py`；本包只补**写入口**）
- **关闭的缺口**：#274 归档 §真实阻塞第 1 条 —— 「**写入口未做 ⇒ 现有写入路径不填这两列 ⇒ 新关联恒为『无期限约束』**」

## 1. 一句话结论

给 `POST/PUT /api/v1/documents/relations` 补上**可选**的有效期窗口参数：写前按 DB CHECK 同口径校验（终点必须**晚于**起点 ⇒ 422）、审计留痕（before/after 含窗口）、读侧判定随之变化；**不传 = 无期限约束 = 恒有效 = 既有行为逐条不变**；**候选关联结构上不参与有效期裁决**。

## 2. 写入路径盘点（recon）

| 路径 | 是否带有效期 | 处置 |
|---|---|---|
| `POST /api/v1/documents/relations`（`createRelation`） | **可带**（新增可选字段） | 写前校验 + 落库 + 审计 |
| `PUT /api/v1/documents/relations/{id}`（`updateRelation`） | **可带 / 可改 / 可清空** | 区分「没传」与「显式 null」 |
| `document_entity_relation_candidate`（**候选表**） | **结构上没有有效期列** | 候选永远不参与有效期裁决（结构保证，非约定） |

## 3. 契约变化（**加性**，既有调用方零影响）

| DTO | 变化 | 语义 |
|---|---|---|
| `DocEntityRelationCreate` | 新增 `valid_from` / `valid_to`（**均可空、可选**） | 不传 ⇒ 两列皆空 = 恒有效（既有行为逐条一致） |
| `DocEntityRelationUpdate` | 新增 `valid_from` / `valid_to`（均可空） | **不传** ⇒ 不动窗口；**显式传 `null`** ⇒ 清空该端（退回无期限约束）；⚠️ 与其它可选字段不同（`entity_type` 传 null = 不改），service 层按 `model_fields_set` 区分 |
| `DocEntityRelationRead` | 新增 `valid_from` / `valid_to` 输出 | 读回窗口 |

naive 时刻（JSON 不带时区偏移）按 **UTC** 归一；非 UTC 偏移转 UTC。

## 4. 实现要点

| 文件 | 要点 |
|---|---|
| `services/knowledge/relation_validity.py` | 新增 `RelationValidityWindow`（不可变）+ `prepareRelationValidityWindow`（**纯函数**：归一 + 自洽校验）⇒ **写侧与读侧共用同一份口径**，不建第二套 |
| `services/document_service.py` | `_prepareRelationWindow`（不自洽 ⇒ `ValidationError` 422，**先校验后写入**）；`_relationWindowUpdates`（区分没传/显式 null，按**改后**完整窗口校验）；`_relationSnapshot`（审计 before/after **必带**窗口）；`_relationIntegrityError`（DB IntegrityError → 领域异常：唯一冲突 409，其它 422 + 日志） |
| `api/v1/documents.py` | `createRelation` 传 `actor=user`（供审计） |
| `domain/schemas.py` | 三个 DTO 的字段与 docstring |
| `services/messages_zh.py` | `MSG_DOCUMENT_REL_VALID_RANGE` |

## 5. 测试

- **新增** `backend/app/tests/unit/test_v14_relvalid_write.py`（9 例，纯函数：两空=无期限、只起点、只终点、有序窗口、逆序被拒、**相等被拒（与 DB CHECK 同口径）**、naive 归一 UTC、非 UTC 偏移转 UTC、DTO 区分「没传 vs 显式 null」）
- **新增** `backend/app/tests/integration/test_v14_relvalid_write.py`（7 例）：带窗口创建并落审计 / 不带窗口 = 无期限 / 逆序窗口被拒 / **改窗口后读侧依据状态随之变化** / 可清空回无期限 / 按改后窗口校验 / **候选不参与正式判断**（并验证候选表**结构上**无有效期列）
- 复跑：本包 2 套件 **16 passed**；受影响既有（关系有效期包 + ONT-04 三套件 + ORM/CHECK/schema 漂移三守卫 + 两态表 + 路由守卫/装配）**132 passed**
- 环境：PG `qa_metadata_test_v14relwrite`@5434、Neo4j 7688、Milvus 死端口、pytest 带锁串行；ruff **无新增告警**（`documents.py` 66 = 基线 66，其余 0）；`git diff --check` 干净

## 6. 真实阻塞（如实登记）

1. **生产未验**：生产 THBI 绑定、真实业务语料下的依据状态 **unknown**；
2. **术语/口径类治理**（见 `2026-12-21-v14-batch47-handover/blockers.md` E1–E6）不在本包范围；
3. G1/G2/G3 **未签署**；未部署生产 / 未放行流量；
4. **有效期终点边界**仍差一瞬间（本包右闭 vs 文档级左闭右开）⇒ 由常量 `VALIDITY_END_IS_INCLUSIVE` 钉在一处，待 D02/D03 确认后对齐。
