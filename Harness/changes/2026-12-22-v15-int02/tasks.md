# V1.5 INT-02 · 开发任务（实施清单）

> 状态：**已实施**（本地分支 `feat/v15-int02`，**未 push / 未开 PR / 未合并**）。
> 每项标注**实际改动文件**与**验证节点**。

## T01 · 建立差异表

- [x] 盘点对象 / 属性 / 关系 / 指标 / 映射的增删改、导入、AI 采纳及旧 API；
      对每个入口登记「有草稿 / 无草稿 / 审批绑定 / 权限」⇒ `design.md §1`。
- [x] 冻结样本与比较基线：基线 = `00fd8735`；测试库 = `qa_metadata_test_v15c`；
      迁移基线 = `0225`。
- [x] 记录初始失败 / 已通过节点 ⇒ `verification.md §0`（基线 60 passed）。

**实际改动**：`Harness/changes/2026-12-22-v15-int02/design.md` §1。

## T02 · 盘点 updateField、旧 API、导入及候选采纳，隔离草稿

- [x] **草稿层**（新）：`knowledge_draft_change` 表 + `draft_change_service` +
      `draft_manifest`（纯变换）+ `knowledge_drafts` 路由（开关
      `ENABLE_KNOWLEDGE_DRAFT`，**默认关**）。
- [x] **直写守卫**：目标上有未发布草稿 ⇒ 直写 409
      （`object_workbench_service.updateField`、`ontology_service.updateProperty`
      / `updateClass`、`document_service.createRelation` / `updateRelation` /
      `deleteRelation`）。
- [x] 「编辑属性后直接读取生效对象」的输入与断言固定 ⇒
      `test_草稿不影响生效属性与生效快照` + `test_旧写入口不能绕行未发布草稿`
      + `test_没有草稿时旧写入口行为不变`。

**实际改动**：
`backend/app/domain/knowledge_draft_models.py`、
`backend/app/services/knowledge/draft_change_service.py`、
`backend/app/services/knowledge/draft_manifest.py`、
`backend/app/api/v1/knowledge_drafts.py`、
`backend/app/schemas/knowledge_draft.py`、
`backend/app/services/object_workbench_service.py`、
`backend/app/services/ontology_service.py`、
`backend/app/services/document_service.py`、
`backend/app/config.py`、`backend/app/main.py`、`backend/app/tests/_testapp.py`。

## T03 · 为关联定义生效时点和区间约束

- [x] 区间口径**定稿为左闭右开**（`VALIDITY_END_IS_INCLUSIVE = False`）
      ⇒ 与文档级口径一致 ⇒ #274 登记的「两侧不一致」差异消除。
- [x] **冲突区间拒绝**：写入口（`document_service`）+ 草稿发布前
      （`draft_change_service`）两处判定 ⇒ 409 `RELATION_VALIDITY_OVERLAP`。
- [x] **迁移 0226 放宽唯一索引** ⇒ 同一三元组可并存**多个不重叠区间**；
      存量不变量由部分唯一索引 `uq_doc_rel_unbounded` 保住。
- [x] **签署时区**：`RELATION_VALIDITY_TIMEZONE = "Asia/Shanghai"`（仅口径说明，
      比较一律用绝对时刻）。
- [x] 「开始前、起点、结束时、重叠区间」的输入与断言固定 ⇒
      `test_关联有效期按查询时点判定` + `test_关联区间重叠被拒绝`
      + 单元用例 11 条。

**实际改动**：
`backend/app/services/knowledge/relation_validity.py`、
`backend/app/services/document_service.py`、
`backend/app/domain/models.py`（索引）、
`backend/alembic/versions/0226_v15_int02_draft_and_projection.py`。

## T04 · 绑定审批基线和摘要，检查依赖影响

- [x] **审批绑定候选摘要**（`candidate_digest`）：审批时写入候选内容摘要 ⇒
      审批后改载荷 ⇒ 发布 409 `DRAFT_APPROVAL_STALE`。
- [x] **草稿指向发布基线**（`base_release_id`）：发布时与当前 ACTIVE 比对 ⇒
      漂移 ⇒ 409 `DRAFT_BASELINE_DRIFTED`（复用 ONT-03 的 `decideBaseline`）。
- [x] **影响未知 / 不完整 ⇒ 不激活**：复用 `assessReleaseImpact`
      （`blocksActivation` ⇒ 409），**不改**判定逻辑。
- [x] 「审批后改字段、影响服务不可用」的输入与断言固定 ⇒
      `test_审批后改载荷则旧批准失效` + `test_未审批的草稿不能发布`。

**实际改动**：`backend/app/services/knowledge/draft_change_service.py`。

## T05 · 成组发布并按版本刷新缓存和投影

- [x] **成组发布**：一次事务内「占住草稿」⇒ 两个并发发布**只有一个**成功
      （`APPROVED → PUBLISHING` + 行锁）。
- [x] **切换原子**：复用 `semantic_release_service` 的
      DRAFT → VALIDATED → ACTIVE（旧 ACTIVE 同事务归档）⇒ 切换失败**不留半生效**。
- [x] **投影按版本核对 + 可重放**：`release_projection_state` 表
      （`release_id` + `target` + `manifest_hash` + `status` + `attempts` + `last_error`）
      ⇒ 失败记 `FAILED`、可重放、按 `manifest_hash` 幂等。
- [x] **恢复指针**：成组发布的回执带 `previousReleaseId`；既有副本式 `rollback`
      保留历史版本（不删）。
- [x] 「并发发布和图同步中断」的输入与断言固定 ⇒
      `test_两个并发发布只有一个成功` + `test_投影失败可重放且不重复`。

**实际改动**：
`backend/app/services/knowledge/release_projection_service.py`、
`backend/app/services/knowledge/draft_change_service.py`、
`backend/app/domain/knowledge_draft_models.py`。

## T06 · 用真实授权原件验证版本、定位和清理

- [x] **本包范围内**：文档关联的**版本**（有效期窗口）与**失效清理**
      （投影重放幂等、删除后不留孤儿）已覆盖。
- [ ] **PDF 页码及区域 / Excel 工作表与单元格** ⇒ **非本包主责**：
      属既有批次（批 4a 图谱试点 / 批 5d 页内高亮 / 批 2b-iii 作业指导书）
      与 A 线（INT-03 撤权样本）⇒ **引用既有证据，不重复建设**，
      在 `summary.md §未覆盖` 登记。

## T07 · 跨模块联验

- [x] **旧数据升级演练**：`0225 → 0226 → 0225 → 0226` 实跑（`verification.md §3`）。
- [x] **恢复前后对账**：版本号 / 状态 / 授权 / 业务结果对账（`verification.md §4`）。
- [x] **业务键与有效关联可对账**：存量关联行**零改写**（两列皆空 ⇒ 恒有效），
      唯一索引降级但**存量不变量由部分唯一索引保住** ⇒ 对账结论见
      `verification.md §3`。
- [x] **历史不越权**：`DRAFT_BLOCKS_DIRECT_WRITE` / 409 负例（不扩权）。
- [ ] **J04 素材**：撤权样本属 A 线（INT-03）⇒ 本包**不代签**，
      在 `summary.md §接口需求` 交接。

## T08 · 恢复和交付

- [x] **暂停发布**：发布路径的任一环节失败 ⇒ 草稿项退回 `APPROVED`（可重试），
      **不删历史**。
- [x] **恢复前一完整发布指针**：成组发布回执带 `previousReleaseId`；
      既有 `rollback`（副本式）可恢复到任一历史版本。
- [x] **重放投影**：`POST /api/v1/knowledge-drafts/releases/{id}/projections/replay`。
- [x] **禁止删除历史版本**：本包**没有任何**删除 `semantic_release` 行的代码路径；
      回退一律走副本式。
- [x] 对照恢复前后版本 / 权限 / 业务结果 / 审计 ⇒ `verification.md §4`。
- [x] 归档六件套齐备。

## 明确**不做**（越线 / 待裁决）

| 项 | 处置 |
|---|---|
| `POST /api/v1/semantic/releases/{id}/activate` 的**发布权限**（当前只挂 `getCurrentUser`） | **D 线**归属 ⇒ 只登记，**不改**（`summary.md §接口需求`） |
| `ontology/joins`、`ontology/relations`、`entity-mappings`、`datasources/import` 的**维护权限** | **D 线**归属 ⇒ 只登记 |
| 检索侧**不传 `validityAt`** ⇒ 过期关联仍进 `related_entities` / `entityKeys` | **B 线**（查询时点）⇒ 交接口需求 |
| 文档关联的**自动转正**（高置信抽取直写生效表） | 本包的后续 ⇒ 登记 |
| LLM 直写生效属性（`data_quality_generate`） | 本包的后续（ONT-08 消费草稿层）⇒ 登记 |
| CI `baseline.csv` | **不改** ⇒ 交 B 线 INT-08 统一重算 |
