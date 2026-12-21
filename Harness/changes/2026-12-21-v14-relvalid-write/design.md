# design · 关联有效期写入口

## 1. 决策

| 项 | 决定 | 理由 |
|---|---|---|
| 参数名 | `valid_from` / `valid_to`（**可选**） | 与列名一致；camelCase 序列化由 `CamelModel` 负责 |
| 不传时的行为 | 两列皆空 = **恒有效** | 存量行零改写；既有调用方零影响 |
| 更新时「传 null」 | **清空该端** | 与「不传 = 不动」区分；用 `model_fields_set` 判定 |
| 校验时机 | **写前**（应用层） | 与 DB CHECK `ck_doc_rel_valid_range` 同口径；错误可定位（422 而非 500） |
| 口径归属 | `knowledge/relation_validity.prepareRelationValidityWindow`（**纯函数**） | 写侧与读侧共用一份，不建第二套 |
| 时刻归一 | naive ⇒ UTC；非 UTC 偏移 ⇒ 转 UTC | 写入口统一处理，读侧只认 UTC |
| 候选关联 | **结构上**无有效期列 | 候选永远不参与有效期裁决（不靠约定） |
| 审计 | 复用 `AuditService`；快照**必带**窗口 before/after | 每次窗口变更可追溯 |

## 2. 与读侧的关系

写入口写入的窗口被 #274 的读侧（ONT-04 `_relationBasisStatus`）**优先**采用、**回落**文档级推导 ⇒
「写入带有效期 ⇒ 依据状态按该窗口判定；写入不带 ⇒ 恒有效/回落文档级」。

## 3. 不做什么

- 不改 `relation_access` 三入口的既有过滤语义（只增不改）；
- 不给候选表加有效期列（结构上隔离）；
- 不新增迁移（列已在 main）。
