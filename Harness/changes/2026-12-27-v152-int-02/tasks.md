# V1.5.2 INT-02 · 任务与验收映射

## 分步实施

### INT-02.T01 · 建立差异表

- [x] 记录 HEAD（`31f910ee`）、开关（`ENABLE_KNOWLEDGE_DRAFT` 默认关 / 测试开、`ENABLE_SEMANTIC_RELEASE`）、隔离环境（5434 专用库、Neo4j 7688、Milvus 逻辑库 `qa_v152_c1`）、迁移头（`0232 → 0233`）、依赖、角色与前 PR #308 状态 ⇒ `baseline.md`
- [x] 对照 §4 C01–C09 逐行标记已满足 / 缺能力 / 缺证据 / 被阻塞，附来源 => `baseline.md` 差异表
- [x] 基线实跑：原有 INT-02 35 passed；真实 Milvus 13 passed（含 `version_id=0` 缺归属行负例）

### INT-02.Δ · 草稿与真实投影

- [x] 查清语义关系（`ontology_relation`）与知识关联（`document_entity_relation`）数据类型差异 ⇒ `design.md §2`、`boundary-decision.md`
- [x] 扩展同一草稿服务：`SEMANTIC_RELATION` 类型（端点引用校验 / 增删改 / 陈旧修订）、批次撤销 `revoke`、统一预检 `preflight`、旧写入口守卫 ⇒ `draft_manifest.py` / `draft_semantic_relation.py` / `draft_change_service.py` / `draft_preflight.py`
- [x] 给三个消费方同一预检结果（`POST /api/v1/knowledge-drafts/preflight`，协议 `v152-int02/1.0`）⇒ `draft-contract.json`
- [x] 接现有同步执行器，按版本记账：GRAPH → `OntologyService.syncMissingGraph`；VECTOR → `OntologyService.syncMissingClassEmbeddings`；状态按 `(release_id, target)` 唯一，记录 `source_digest` / `object_keys`
- [x] 先保存实际请求和失败响应（测试断言 + 证据 CSV；未用模拟成功替代外部证据）

### INT-02.T02 · 定位断点并先交样例

- [x] 列出 `draft_manifest` 已支持类型：`PROPERTY` / `CLASS` / `DOCUMENT_RELATION` + 本包新增 `SEMANTIC_RELATION`
- [x] 区分 `DOCUMENT_RELATION` 与语义连线 ⇒ `draft-contract.json` / `boundary-decision.md`
- [x] 五类样例（创建 / 修改 / 删除 / 陈旧修订 / 无权）写入 `draft-contract.json.samples`
- [x] 核原右闭断言变更影响 ⇒ `boundary-decision.md`（边界样本、历史影响、建议、待签认）
- [x] 交代协议版本与当前可用范围（`draft-contract.json.currentUsableScope`）

### INT-02.T03 · 增量接入

- [x] 唯一草稿服务补语义关系与批次撤销，校验端点引用 / 版本（`base_digest`）/ 审批摘要（`candidate_digest`）/ 权限（写面 admin）
- [x] 真实图、向量同步复用既有执行器，以发布号和目标记录幂等状态
- [x] 先写能暴露差异的断言，再提交最小修复（`test_v152_int02_semantic_draft.py`）
- [x] 上游缺陷只交复现和消费端契约测试（下游 C2/C3/C4 适配层未在本包修改）

### INT-02.T04 · 异常与恢复

- [x] 分别断开 GRAPH、VECTOR：校验无执行器不报成功（`PENDING` + `lastError`）
- [x] 补偿后按对象键和源摘要对账（`source_digest` / `object_keys`，`projection.csv`）
- [x] 回退发布并重查被撤原件；与 B5 异常版本行不能激活（`test_p0_02_v13_real_milvus.py::test_b0102_legacy_row_without_version_is_not_published` 实跑）
- [x] 保存执行前、拒绝时和恢复后可核查记录（`verification.md`）

### INT-02.T05 · 完整走查

- [x] 三入口编辑同一对象（C1 侧：同一 draftKey 混入 CLASS/PROPERTY/SEMANTIC_RELATION/DOCUMENT_RELATION 四类项 ⇒ 同一审批、同一发布；当前问答/生效快照不变）⇒ `test_v152_int02_projection.py::test_三入口同一草稿组经同一审批发布`
- [x] 审批后再改、双人并发发布（既有 C03/C04 证据 + 本包复用）
- [x] 断开一个投影后恢复并重复重放，再恢复上一版 ⇒ `test_v152_int02_projection.py::test_投影执行器接线断开恢复与对账`、`test_v152_int02_projection.py::test_回退保留历史与撤权事实并重放投影`
- [x] 涉及页面：**本包无界面任务**（无前端改动）⇒ 以命令、原始摘要、退出码交付

### INT-02.T06 · 执行场景回归

| 编号 | 处置 | 本包结论 | 证据路径 |
|---|---|---|---|
| C01 | 联 | ✅ 通过（复用 + 语义关系守卫补测） | `test_v15_int02_draft.py` 三条草稿隔离/直写守卫用例；`test_v152_int02_semantic_draft.py::test_语义关系旧写入口不能绕行草稿` |
| C02 | 验 | ⚠️ **待签认**（代码现状统一左闭右开；原断言差异已列表） | `boundary-decision.md`；`test_关联有效期按查询时点判定` / `test_关联区间重叠被拒绝`；单测 8 条边界/重叠 |
| C03 | 复 | ✅ 通过（复用） | `test_审批后改载荷则旧批准失效` / `test_未审批的草稿不能发布`；ONT-03 影响面单测 |
| C04 | 改 | ✅ 通过（本包补投影接线、断开/恢复/重放、并发既有） | `test_两个并发发布只有一个成功`；`test_v152_int02_projection.py::test_投影执行器接线断开恢复与对账`；`test_v152_int02_projection.py::test_真实图投影执行器可重放幂等`；`test_v152_int02_projection.py::test_真实向量投影执行器可重放幂等` |
| C05 | 联 | ⚠️ **待联**（页区/单元格属既有批次与 A 线；本包引用既有证据不重复建设） | `test_document_relation_extraction.py::test_reject_marks_terminal_and_blocks_rereview`；`test_delete_document_relations.py`；批 4a/5d/2b-iii 归档 |
| C06 | 联 | ⚠️ **部分**（0233 迁移演练通过；J04 样本引 A 线，不代签） | `verification.md §迁移演练`；`Harness/changes/2026-12-22-v15-int03/artifacts/j04-sample.json`（引用） |
| C07 | 复 | ✅ 通过（补测） | `test_v152_int02_semantic_draft.py::test_语义关系端点与权限拒绝样例`；`test_非管理员不能建草稿`；`test_未知投影目标被拒绝`；断开执行器 `PENDING` 不报成功 |
| C08 | 联 | ✅ 通过（本包补测） | `test_v152_int02_projection.py::test_回退保留历史与撤权事实并重放投影`；`test_v152_int02_semantic_draft.py::test_批次撤销保留其他草稿且不删历史` |
| C09 | 验 | ⚠️ **待签认**（同 C02；草稿不改生效摘要已有 C01 结构保证） | `boundary-decision.md`；`test_草稿不影响生效属性与生效快照` |

**本轮增量退出条件**：三入口保存均经同一审批（✅ C1 侧契约测试）、旧版不污染（✅ 快照隔离 + 历史保留）、投影失败可重放且恢复不恢复旧权限（✅ FAILED→重放→OK；回退不动撤权事实；下游真实 UI 走查留待 C2/C3/C4/D）。

### INT-02.T07 · 跨包联验

- [x] 交付 `draft-contract.json`、`boundary-decision.md`、`projection.csv`（见 `summary.md §下游交接`）
- [x] 独立验证完成；B1/A1/C2/C3/C4/D1 实机联调等待接收回执（协作方未就绪项保留 `待联`，不伪造回执）

### INT-02.T08 · 回退与移交

- [x] 单次激活（发布原子切换；旧 ACTIVE 同事务归档）
- [x] 投影滞后有提示（发布回执 `PENDING`；`GET projections` 含 `status/attempts/lastError`）或拒绝（未知目标 422）
- [x] 重放不重复（同 `(release,target)` 一行；执行器幂等；`test_投影执行器接线断开恢复与对账`）
- [x] 关联和文档候选右开（代码现状左闭右开）；原 C02/C09 变更**须签核**（`boundary-decision.md` 未签）
- [x] 保留历史并回退指针，不恢复授权（副本式 rollback；撤权事实保留测试）
- [x] 暂停发布（关 `ENABLE_KNOWLEDGE_DRAFT` ⇒ 写面 404；已发布版本与回退指针保留）并重放投影；禁止删除历史版本（无删除 `semantic_release` 路径）
- [x] 回退操作见 `rollback.md`

### 明确**不做**（越线 / 待下游）

| 项 | 处置 |
|---|---|
| C2 画布 `CREATE_RELATION` 放开与 UI | C2 批次消费本契约；本包不改 C2 适配层 |
| C3 导入 apply 替换 `ONT09_DRAFT_WRITE_PENDING_INT02` | C3 批次消费本契约 |
| C4 建模 `RELATION` 候选采纳放开 | C4 批次消费本契约 |
| B1 检索侧传 `validityAt` / 多入口时点 | B 线（INT-01） |
| D1 发布/维护权限矩阵 | D 线（INT-07） |
| C05 PDF 页区 / Excel 单元格 / J04 撤权原件 | 既有批次 + A 线；引用不重做 |
| 生产迁移/启用 | 本批不放行；未连生产 |
