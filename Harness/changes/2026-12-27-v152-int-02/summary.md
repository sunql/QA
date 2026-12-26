# V1.5.2 INT-02 · 统一草稿、投影及版本恢复 —— 结论

- **包**：C1 · INT-02（V1.5.2 · C 知识与本体 · 第 1 批 · P0）
- **日期**：2026-12-27
- **worktree / 分支**：`.worktrees/v152-c1` / `feat/v152-c1`
- **基线**：`origin/main = 31f910ee`（未 rebase / 未 merge / 未 checkout main）
- **状态**：**已实现 + 已本地提交**；**未 push / 未开 PR / 未合并 / 未部署**；**未放行生产**；**未代签 G1～G5**
- **迁移**：**占用 `0233`**（`down_revision="0232"`，末尾追加；**未重复新增 0226、未修改已执行迁移**）
- **代码提交**：010944bd
- **归档提交**：`docs(int02)` 提交（随本归档）

## 1. 做了什么（一句话）

在 0226 草稿隔离基础上增量收口：**分清 `DOCUMENT_RELATION`（文档知识关联）与语义连线（`SEMANTIC_RELATION` = 本体类×类语义关系）**；在**唯一草稿服务**补语义关系增删改（端点引用/陈旧修订校验）、**批次撤销**、**统一预检**与旧写入口守卫；把 **GRAPH / VECTOR 投影接到既有同步执行器**，按 `(release_id, target)` 记账并记录 `source_digest` / `object_keys`，断开不报成功、失败可重放且不重复；交付 `draft-contract.json`、`boundary-decision.md`、`projection.csv`。

## 2. 关键设计口径

1. **草稿不写生效表**（沿用 0226）：语义关系/文档关联草稿发布前 `ontology_relation` / `document_entity_relation` 不变；旧写入口（属性/类/关联/语义关系）有未发布草稿时 409 `DRAFT_BLOCKS_DIRECT_WRITE`。
2. **审批绑定 `candidate_digest`、并发/陈旧 `base_digest`、基线 `base_release_id`**（沿用 0226）；语义关系新增 UPDATE/DELETE 同样受 `DRAFT_BASE_STALE` 约束。
3. **批次撤销 = 整批 `draftKey` 置 `REVOKED`**（保留行/审计；不影响其他 draftKey；已发布 ⇒ 409 `DRAFT_ALREADY_PUBLISHED`；幂等）。
4. **统一预检**协议 `v152-int02/1.0`：`POST /api/v1/knowledge-drafts/preflight`（零写入）；与画布/模板同码族（`UNKNOWN_CLASS` / `SELF_RELATION` / `INVALID_RELATION_TYPE` / `DUPLICATE_CODE` / `STALE_REVISION` / `RELATION_VALIDITY_OVERLAP` 等）。
5. **投影四目标**：`DOCUMENT_RELATION` / `SEMANTIC_RELATION` / `GRAPH` / `VECTOR`；发布后关系类即落库，图/向量 `PENDING` 可重放；执行器不可用 ⇒ `PENDING + lastError`（不报成功）；`(release_id,target)` 唯一。
6. **边界口径（C02/C09）**：主线 `VALIDITY_END_IS_INCLUSIVE=False`（左闭右开）；原断言「关联右闭 / 文档右开」与主线互斥 ⇒ **未改数据、未记通过**，`boundary-decision.md` 列边界样本与历史影响，**待业务+技术签认**。

## 3. 交付物清单

| 类别 | 路径 |
|---|---|
| 迁移 | `backend/alembic/versions/0233_v152_int02_semantic.py`（**占用 0233**） |
| 领域模型 | `backend/app/domain/knowledge_draft_models.py`（`release_id`、`source_digest`、`object_keys`、CHECK 扩） |
| 草稿服务 | `backend/app/services/knowledge/draft_semantic_relation.py`（新增）<br>`backend/app/services/knowledge/draft_preflight.py`（新增）<br>`backend/app/services/knowledge/draft_change_service.py`（`revokeDraft` / 语义关系 / 守卫 / 投影记账）<br>`backend/app/services/knowledge/draft_manifest.py`（`SEMANTIC_RELATION` 类型）<br>`backend/app/services/knowledge/release_projection_service.py`（执行器接线 / 可重放 / 元数据） |
| API / Schema | `backend/app/api/v1/knowledge_drafts.py`（`/preflight`、`/revoke`、投影字段）<br>`backend/app/schemas/knowledge_draft.py` |
| 旧写入口守卫 | `backend/app/services/ontology_service.py`（create/delete semantic relation 草稿守卫） |
| 消息 | `backend/app/services/messages_zh.py` |
| 测试 | `backend/app/tests/integration/_v152_int02_support.py`（helper，非 test_）<br>`backend/app/tests/integration/test_v152_int02_semantic_draft.py`（新增 7 例）<br>`backend/app/tests/integration/test_v152_int02_projection.py`（新增 5 例）<br>`backend/app/tests/integration/test_v15_int02_draft.py`（既有 +1 目标断言 / 投影注入复位）<br>`backend/app/tests/unit/test_v15_int02_draft.py`（+4 语义关系纯逻辑例） |
| 下游交接物 | `Harness/changes/2026-12-27-v152-int-02/draft-contract.json`<br>`.../boundary-decision.md`<br>`.../projection.csv`（测试真实生成） |
| 归档 | `Harness/changes/2026-12-27-v152-int-02/`（六件套 + README + tools） |

## 4. 验收 C01–C09 结论

| 编号 | 结论 | 摘要 |
|---|---|---|
| C01 | ✅ 通过 | 草稿隔离/旧写入口守卫已有证据复用；新增语义关系旧写入口守卫（创建/删除均 409） |
| C02 | ⚠️ **待签认** | 左闭右开已实测（开始前/起点/终点/重叠/接续/空终点）；原断言差异见 `boundary-decision.md`；未签前不改历史数据、不记通过 |
| C03 | ✅ 通过 | 审批摘要绑定与陈旧拒绝已有测试；影响面未知不激活复用 ONT-03 |
| C04 | ✅ 通过 | 并发唯一成功既有；本包补 GRAPH/VECTOR 接线、断开不报成功、失败→补偿→OK、真实 Neo4j/Milvus 执行器幂等重放 |
| C05 | ⚠️ **待联** | PDF 页区 / Excel 单元格 / 撤权原件属既有批次 + A 线；本包引用既有证据（拒绝终态保留、删除清理）不重复建设 |
| C06 | ⚠️ **部分** | 0233 迁移演练实跑（存量零改写、旧库升级、downgrade 响亮失败）；J04 样本引用 A 线（`2026-12-22-v15-int03`），不代签 |
| C07 | ✅ 通过 | 非 admin 403（草稿/撤销/语义关系）、未知投影目标 422、执行器不可用不报成功 |
| C08 | ✅ 通过 | 回退保留 4 个历史版本、不恢复撤权事实、投影重放；开关关闭写面 404 但现版本保留；已发布批次禁止撤销 |
| C09 | ⚠️ **待签认** | 同 C02；文档无结束列（仅 `effective_date` 起点左闭）；草稿不改生效摘要由 C01 覆盖 |

**测试结论**：基线：INT-02 既有 35 passed + 真实 Milvus 13 passed（含 `version_id=0` 缺归属行负例）；改动后：既有 39 passed + 新增 12 passed（真实 Neo4j 7688 / Milvus 19530 未跳过）+ 最终合并回归 **714 passed，退出码 0**（631.89s，无 skip/无失败）；迁移 0233 演练 exit 0；`ruff`（本包文件）与 `git diff --check` 通过。

## 5. 已复用 / 实际修改 / 剩余阻塞 / 判定

**已复用**：0226 草稿隔离与审批/发布状态机、`decideBaseline`、`assessReleaseImpact`、`relation_validity`（唯一有效期口径）、`OntologyService.syncMissingGraph` / `syncMissingClassEmbeddings`、既有文档关系读写与删除清理、A 线 J04 素材（引用）。
**实际修改**：见 §3 清单。
**剩余阻塞 / 待验（含复跑条件）**：

| 项 | 归属 / 复跑条件 |
|---|---|
| C02/C09 边界口径签认 | 业务（采购/生产）+ 技术负责人签署 `boundary-decision.md`；签认后更新结论（若取右闭仅改 `VALIDITY_END_IS_INCLUSIVE` 一处） |
| C05 原件级页区/单元格与撤权 | A 线 INT-03 + 既有批次（批 4a/5d/2b-iii）交付后联调；本包不重复建设 |
| 下游 C2 / C3 / C4 入口接线 | 各自批次消费 `draft-contract.json`（画布 `CREATE_RELATION` / 导入 apply / 建模 RELATION 采纳）；待接收回执 |
| B1 查询时点 `validityAt` 传入 | B 线 INT-01；本包只提供关联有效期口径与边界证据 |
| D1 权限矩阵 / 发布权限 | D 线 INT-07（`/semantic/releases/{id}/rollback` 仍只 getCurrentUser；本包登记不改） |
| 生产迁移与生产数据 | `unknown`（本批不放行生产，未连生产库）；发布负责人安排独立恢复库演练 |
| 同批新建类作语义关系端点 | 不支持：类草稿只进语义快照、不写治理表；需先发布类草稿（契约已注明）；下游若需一步到位另立需求 |
| 关系表随 manifest 回滚 | `ontology_relation` / `document_entity_relation` 不在 manifest ⇒ manifest 回滚不自动撤销关系变更（已登记限制；重放按 release 绑定草稿项） |

**判定**：
- **可合并**：是（隔离环境全绿；迁移单头 `0233`；合并后需按 §7 重算 CI 基线）
- **可联调**：是（契约/样例/拒绝样例已交付；下游未接，实机联调待 C2/C3/C4 等接收回执）
- **可验收**：本包范围内部分可验收；C02/C09 待签认、C05 待联、C06 部分 ⇒ **不签正式通过 / 不代签 G1～G5**
- **可启用**：否（开关默认关；生产未放行、未部署）

## 6. 下游交接（T07）

| 接收方 | 交付物 | 关键口径 |
|---|---|---|
| B1 | `draft-contract.json`、`boundary-decision.md` | `validityAt` 调用方传；`RELATION_VALIDITY_TIMEZONE="Asia/Shanghai"` 仅口径；当前主线左闭右开；C02/C09 待签认 |
| A1 | 同上 + `projection.csv` | 发布号 `semantic_release.id/version`；投影 `(release,target)` 唯一、`sourceDigest`/`objectKeys` 对账；回退不恢复撤权 |
| C2（ONT-07） | `draft-contract.json` §consumerMapping | `CREATE_RELATION → SEMANTIC_RELATION/CREATE`（`sourceClassName=sourceCode`,`targetClassName=targetCode`）；`/preflight`、`/revoke` |
| C3（ONT-09） | 同上 | `relations` 模板 → `SEMANTIC_RELATION/CREATE`；一次导入 = 一个 `draftKey`；批次撤销按 `draftKey`；确认前先预检 |
| C4（ONT-08） | 同上 | `RELATION` 候选映射 `sourceClass→sourceClassName`、`targetClass→targetClassName`；`RULE` 仍交 B2 |
| D1 | 同上 + `rollback.md` | 写面 admin；回退/投影重放/撤销审计可查；J04 引用 A 线 |

**接收回执**：本轮协作方未就绪/未回复 ⇒ 实机联调与回执保留 `待联`（任务书 §2：协作方暂未就绪时先完成独立验证）。
**PR #308 只读核对**：`OPEN`，head `505e7d03183d762f4661e9b6ff17ff870eb3cc75`，`MERGEABLE`；本分支未重做。

## 7. 测试跳过 / 未跑（单列）与 CI 基线

**未跑 / 跳过（单列）**：

| 项 | 原因 | 复跑条件 |
|---|---|---|
| 全量 `unit` / 全量 `integration` | `Harness/rules/测试规范.md` 禁止本地全量当门禁 | CI 分片执行 |
| 生产迁移 / 生产权限演练 | 本批不放行生产 | 发布负责人安排独立恢复库 |
| 真实模型召回质量 / J04 原件级撤权 | 属 A 线 + 既有批次 | 上游交付后引用同版证据 |
| 图 / 向量真实执行器 | 本环境隔离 Neo4j(7688)/Milvus(19530) 可用，**未跳过**；依赖不可达时按既有约定 `skip` 并登记待验 | 起隔离实例后复跑（`tools/run_v152_int02_checks.sh`） |

**CI 基线（交 B5）**：
- **未修改** `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`。
- **本包新增 integration 测试文件（2 个，合并后需统一重算基线）**：
  - `backend/app/tests/integration/test_v152_int02_semantic_draft.py`（新增 7 例）
  - `backend/app/tests/integration/test_v152_int02_projection.py`（新增 5 例）
  - 另：`backend/app/tests/integration/_v152_int02_support.py`（helper，非 `test_*.py`，不进收集/分片）
- `unit/` 未新增文件（既有 `test_v15_int02_draft.py` +4 例）⇒ 哈希分片不轮转；用例计数变化随本批合并后统一重算。
- **迁移编号**：**占用 `0233`**（`down_revision=0232`）；若他线同占按合入顺序重排。

## 8. 纪律自查

| 项 | 状态 |
|---|---|
| 未改 `baseline.csv` | ✅ |
| 迁移末尾追加、未重复 0226 / 未改已执行迁移 | ✅（占用 0233） |
| 未触碰生产 / 未连业务源 | ✅ |
| 未代签 G1～G5 / 未 push / 未开 PR / 未合并 | ✅ |
| 先保存实际请求与失败响应、不以模拟成功替代外部证据 | ✅（真实 PG + 全 API 链路；真实 Neo4j/Milvus 隔离实例实跑；断开/无执行器断言非成功） |
| 无删除历史版本 / 关闭测试 / 用 `skip` 规避 | ✅（仅依赖不可达按既有约定 skip 并登记） |
| 未改其他线契约（B/A/D 只登记） | ✅ |
| 未知写 `unknown` | ✅（生产数字未知） |
