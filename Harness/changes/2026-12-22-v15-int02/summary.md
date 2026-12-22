# V1.5 INT-02 · 草稿隔离、关系有效期与发布恢复 —— 结论

- **包**：INT-02（V1.5 · C 线 · 知识与本体 · **主责包**）
- **日期**：2026-12-22
- **分支 / 工作区**：`feat/v15-int02` / `.worktrees/v15-c`
- **基线 HEAD**：`00fd8735`（= 派单时的实际 main；任务书写的 `58b3d15c` 已过期）
- **状态**：**已实现 + 已本地提交**；**未 push / 未开 PR / 未合并 / 未部署**；
  **未放行生产**；**未代签 G1～G5**。

## 1. 做了什么（一句话）

**给「本体 / 属性 / 关联」的工作副本加了一层草稿**：编辑草稿期间**生效对象、
生效快照、向量索引、图投影一个字都不变**；发布时**成组原子切换**
（基线绑定 + 候选摘要绑定 + 影响面 fail-closed + 并发唯一成功）；
切换后**投影按版本记账、失败可重放**；关联有效期区间**定稿左闭右开**
并**拒绝冲突区间**。

## 2. 关键设计（三条不可让步的口径）

1. **草稿不写生效表** ⇒ 隔离是**结构性的**，不是约定；
2. **草稿指向发布基线** ⇒ 基线漂移 ⇒ 拒绝（旧批准不得覆盖新基线）；
3. **修订号只用于并发控制**（`base_digest`）⇒ 版本身份由
   `semantic_release.version` 承担；**候选摘要**（`candidate_digest`）是
   **审批绑定** ⇒ 审批后改动 ⇒ 旧批准失效。

## 3. 交付物清单

| 类别 | 路径 |
|---|---|
| 迁移 | `backend/alembic/versions/0226_v15_int02_draft_and_projection.py` |
| 领域模型 | `backend/app/domain/knowledge_draft_models.py` |
| 服务 | `backend/app/services/knowledge/draft_change_service.py`（草稿 + 发布编排）<br>`backend/app/services/knowledge/draft_manifest.py`（纯快照变换）<br>`backend/app/services/knowledge/release_projection_service.py`（投影记账 + 重放）<br>`backend/app/services/knowledge/relation_validity.py`（**唯一**有效期口径：左闭右开 + 重叠判定 + 时区） |
| API | `backend/app/api/v1/knowledge_drafts.py`、`backend/app/schemas/knowledge_draft.py` |
| 既有文件改动 | `backend/app/config.py`（开关 `ENABLE_KNOWLEDGE_DRAFT`，**默认关**）<br>`backend/app/main.py` / `backend/app/tests/_testapp.py`（挂载，**两处都要挂**）<br>`backend/app/domain/models.py`（关联索引 + 新模型注册）<br>`backend/app/services/messages_zh.py`（消息常量）<br>`backend/app/services/object_workbench_service.py`、`backend/app/services/ontology_service.py`、`backend/app/services/document_service.py`（直写守卫 + 区间冲突拒绝） |
| 测试 | `backend/app/tests/unit/test_v15_int02_draft.py`（22 条）<br>`backend/app/tests/integration/test_v15_int02_draft.py`（13 条） |
| 归档 | `Harness/changes/2026-12-22-v15-int02/`（六件套 + `tools/migration_drill.sh`） |

## 4. 六条关键验收的结论

见 `verification.md §2` 的逐条举证表。摘要：

| 验收 | 结论 | 证据 |
|---|---|---|
| 编辑草稿期间**原问答结果不变** | ✅ | 生效属性行 + ACTIVE 快照**逐字未变**；问答读的是 ACTIVE 快照 ⇒ 结果不变（端到端真实模型回放属 A 线 INT-03） |
| **两个并发发布只能一个成功** | ✅ | 并发 publish ⇒ `[200, 409]`；生效版本**恰好一条** |
| **生效边界前 / 中 / 后结果正确** | ✅ | 开始前不生效、起点生效、终点已过期（左闭右开）；重叠区间 409；接续区间允许共存 |
| **审批陈旧**有负例 | ✅ | 审批后改载荷 ⇒ 409 `DRAFT_APPROVAL_STALE`；未审批 ⇒ 409 `DRAFT_NOT_APPROVED`；基线漂移 ⇒ 409 |
| **图同步中断**有负例 | ✅ | 投影执行器抛错 ⇒ 记 `FAILED` + 原因；重放 ⇒ `OK`；**同 (release, target) 只有一行**（不重复） |
| **旧接口绕行**有负例 | ✅ | 目标上有草稿时 `PUT /object-workbench/{code}/fields/{id}` ⇒ 409 `DRAFT_BLOCKS_DIRECT_WRITE`；没有草稿时**行为不变**（200） |
| 回退后**当前权限不回退**、历史引用可按权查看 | ⚠️ **部分** | 回退是**副本式**（不动授权表 ⇒ 权限不回退）；「历史引用可按权查看」属 **A/D 线**（引用锚点与撤权重验），本包**只引用既有证据**，未新增验证 ⇒ 见 §5 |

## 5. 未覆盖 / 越线项（**如实登记**）

| 项 | 归属 | 说明 |
|---|---|---|
| PDF 页码及区域 / Excel 工作表与单元格的**定位与撤权样本** | A 线（INT-03）+ 既有批次（批 4a / 5d / 批 2b-iii） | 本包**不重复建设**；未新增原件级验证 ⇒ 引用既有证据，**不计入本包验收** |
| `POST /api/v1/semantic/releases/{id}/activate` 的**发布权限**（当前只挂 `getCurrentUser` ⇒ **任何登录用户可激活发布**） | **D 线** | 本包**只登记不改**（改它会动 D 线的授权契约）⇒ §6 接口需求 |
| `ontology/joins`、`ontology/relations`、`entity-mappings`、`datasources/import` 的**维护权限** | D 线 | 同上 |
| 检索侧**不传 `validityAt`** ⇒ 过期关联仍进 `related_entities` 与 `entityKeys` 过滤 | **B 线**（查询时点） | 本包**不擅自改默认**（会改回答结果）⇒ §6 接口需求 |
| 文档关联的**自动转正**（高置信抽取直写生效表） | 本包的后续 | 草稿层将来应接管 |
| LLM 直写生效属性（`data_quality_generate.apply-suggestion`） | 本包的后续（ONT-08 消费） | 草稿层已就位，接入点已登记 |
| 草稿层的**指标 / 语义关系 / 业务对象 / 映射 / 导入**面 | RULE-01 / ONT-07 / ONT-09 | 本包只做**本体 / 属性 / 关联**三个面 |
| **投影执行器**（GRAPH / VECTOR）**未接入** | 本包的后续 | 本包只提供**按版本记账 + 重放入口 + 可注入执行器**；实际刷新仍由既有同步服务（`ontology_service.syncMissingGraph` / `syncMissingClassEmbeddings`）负责 ⇒ 见 §6 |

## 6. 交出去的**接口需求**（需主控裁决 / 下游接线）

1. **给 B 线（INT-01）**：关联检索必须传 `validityAt`（查询时点）
   ⇒ `relation_access.resolveEffectiveRelations(validityAt=...)` /
   `listAuthorizedRelations(validityAt=...)` / `countAuthorizedRelations(validityAt=...)`
   **已支持**（0225 随迁），但**当前无任何生产调用方** ⇒
   不传则过期关联仍进 `related_entities` 与 `entityKeys` 过滤。
   **本包不擅自改默认**（改默认 = 改回答结果，属 B 线口径）。
2. **给 D 线（INT-07）**：发布 / 激活 / 维护权限的归属与守卫
   （`/semantic/releases/{id}/activate`、ontology joins / relations /
   entity-mappings / datasources import 当前只挂 `getCurrentUser`）。
3. **给 A 线（INT-03）**：**J04 撤权素材**由 A 线提供；本包交付
   「撤权**独立于**快照 ⇒ 回退不回退权限」的性质作为可引用证据。
4. **给 B 线（INT-08）**：**本包新增 1 个 integration 测试文件 ⇒ 需重算 CI 基线**
   （见 §7）。
5. **给 ONT-07 / ONT-08 / ONT-09**：草稿层的**单一写入口**契约
   （`draft_change_service.openDraft` + 审批绑定 + 成组发布）⇒
   画布 / AI 建议 / 模板导入都应**只生成草稿**，不得直写生效表。

## 7. CI 基线

- **未修改** `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
- **本包新增 integration 文件清单（1 个）**：
  - `backend/app/tests/integration/test_v15_int02_draft.py`
- ⇒ **需重算基线**（integration 分片按**排序后下标 mod 4** 切 ⇒ 新增文件会
  使其后所有文件归属轮转一位）⇒ 交 **B 线 INT-08** 在本批全部新增文件合并后
  **统一重算一次**（不在本包自行改分片）。
- `unit/` 分片是**路径 sha256 哈希** ⇒ 新增 unit 文件**不**移动其它文件归属
  ⇒ 不需重算。

## 8. 纪律自查

| 项 | 状态 |
|---|---|
| 未改 `baseline.csv` | ✅ |
| 未触碰生产 | ✅（无部署、无发版、无生产连接；迁移演练只跑 `qa_metadata_test_v15c`） |
| 未代签 G1～G5 | ✅ |
| 数字未知写 `unknown` | ✅（生产相关数字全部 `unknown`） |
| 未用删除历史 / 关闭测试规避问题 | ✅（回退走副本式；无 `skip`/`xfail`；未删任何用例） |
| 未修改其他线的契约 | ✅（B/A/D 线的改动全部**只登记**为接口需求） |
| 采购只读边界 | ✅（本包不连任何业务源） |
| 未 push / 未开 PR / 未合并 | ✅（仅本地 commit） |
