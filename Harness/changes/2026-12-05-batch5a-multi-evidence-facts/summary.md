# 变更：2026-12-05-batch5a-multi-evidence-facts

- **日期**：2026-12-05 ~ 2026-12-06
- **作者**：Claude / 5 任务批次（每任务独立审查 + 修复轮；T6 控制器执行端到端）
- **Phase**：交付 4 设计原意 —— 多证据 / 撤回语义
- **状态**：**done**（5 任务收口；真栈冒烟 + A5 回归回填）
- **关联变更**：[批 4a 图谱试点](../2026-12-05-batch4a-graph-pilot/summary.md)（本批替换其文档私有 Clause 模型）
- **迁移版本**：**0195**（`contract_clause_candidate.contract_no`）
- **设计稿**：`docs/superpowers/specs/2026-12-05-batch5a-multi-evidence-facts-design.md`
- **计划**：`docs/superpowers/plans/2026-12-05-batch5a-multi-evidence-facts.md`
- **分支**：`feat/batch5a-multi-evidence-facts`

---

## 1. 需求

V0.1 设计稿 §5「业务事实可用独立节点挂多个证据，带文档版本及图谱批次引用」「支持多份文档证明同一
事实。发布及撤回按证据范围处理，保留其他文档的有效证据」+ §7 交付 4「同一关系有多份证据时，撤回
一份只移除对应证据」。批 4a 的 Clause 节点 key 含 `document_id`（文档私有），无法表达共享事实。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 图谱白名单 + 事实读写原语（证据边/计数/撤回） | done 审查通过（修复轮 1） | `697e0f63` + `17079a33` |
| 2 | `contract_no` 列（0195）+ 事实键回落 + 抽取字段（终审去 cp 回落） | done 审查通过（修复轮 1） | `f53d3668` + `b795af0c` |
| 3 | 入图改造（Fact + EVIDENCED_BY） | done 审查通过（修复轮 1） | `e0381e16` + `08e75307` |
| 4 | 撤回语义（先撤证据再删锚点） | done 审查通过（Approved） | `bcbbc7de` |
| 5 | GRAPH 路事实+证据聚合（逐证据 ACL） | done 审查通过（修复轮 1） | `c8465d76` + `6e67a8bb` |
| 6 | 端到端验证 + A5 + 文档收口 | done | 本 commit |
| — | **终审修复波**（引用字段隔离/补偿竞态/去 cp 回落/边属性端到端） | done 复审 CLEARED | `079ba0c0` |

## 3. 关键实现

### 3.1 事实模型

`Contract(key=document_id) -[EVIDENCED_BY {documentId, versionId, pageNumber, blockIds,
evidenceHash, title/clauseType/amount/date/counterparty}]-> Fact(key=factKey, factType,
name, clauseType, amount, date, counterparty, evidenceCount)`。

- Fact 与业务实体白名单物理分离（`FACT_LABELS`/`FACT_RELATION_TYPES`）。
- `Fact(key)` 唯一约束（`ensureFactKeyConstraint`，幂等）。
- 证据边按 `(documentId, versionId)` 唯一：同文档多版本各留证据，旧版晚确认不回写新版。
- 计数只在边新建时 +1（`ON CREATE`）；事实属性 `ON CREATE SET`（后续发布不改写）。

### 3.2 事实键

`{contractScope}#{clauseNo}`；scope 两级回落：规范合同编号（小写/去空白与 `_`/`/`→`-`/保留连字符）
→ `doc-{document_id}`（文档私有）。**不再**用 `cp-{sha256(counterparty|documentType)}` 作跨文档回落
（同供应商多份独立合同会被误并；缺合同编号直接文档私有）。无 clauseNo ⇒ 文档私有 +
`o{candidate.id}`（同文档不同条款不同键）。

### 3.3 撤回与补偿

- 删文档：**先** `deleteEvidenceByDocument`（删该文档全部版本证据边、逐边 −1、归零删 Fact）**再**
  `deleteContractNodes`（顺序红线）。
- 发布补偿：commit/中途失败只删本次新增的边（`getFactEvidence`/`deleteFactEvidence`），预存在边绝不删；
  事实本次新建时也**必须实时复查 `evidenceCount`**，仅在无任何证据时删事实——写前快照可能 stale，
  并发文档提交的兄弟证据不得被连带删除。

### 3.4 GRAPH 路

读 `listFacts` → `matchTerms` 打分 → **逐证据 ACL**（catalog 缺失/密级越界/`ai_context_enabled` 非 True
⇒ 丢弃）→ 事实无任何可访问证据则不产出（fail-closed）→ `sourceRef.object="Fact"`、recordKey=事实键、
documentId/page 取选中可访问证据；title/snippet 取该证据边属性（防跨密级泄漏；仅**整条边无任何
文档内容属性**的真 legacy 边才回落事实节点，逐字段缺失一律不回落地隐藏文档的值）；
`factType=="clause"` 过滤。

## 4. 已知限制

- 事实**属性冲突只 warning、不仲裁**；同名事实的 canonical 属性取首个创建者。
- 匹配词（name/clauseType/counterparty）仍取事实节点（首建文档）；高密级文档独有的词可能影响匹配
  （引用内容已按选中证据隔离，但「是否命中」仍可能受其影响）⇒ 后续可改为按可访问证据词匹配。
- 合同级共享事实、事实版本、双向检索、图谱批次表（`graphBatchId`）均不做。
- 旧 Clause 读/删原语与 `HAS_CLAUSE` 白名单仍在（`deleteClauseNodes` 已无生产调用方），待清理。
- `neo4j_client.py` 1406 行（既有文件拆分债），本批新增 ~260 行。
- 数值 versionId 排序无对抗测试（代码正确，10 vs 9 未覆盖）。

## 5. 影响面

| 层 | 变化 |
|---|---|
| DB | 迁移 0195（contract_no 列，无回填） |
| 图谱 | Fact 节点 + EVIDENCED_BY 证据边（替换 Clause 节点模型）；撤回/补偿语义 |
| 后端 | 新原语；入图/复核/删文档/GRAPH 路改造 |
| 抽取 | prompt v2 增 `contractNo`（可空 ≤64） |
| 前端 | 无改动 |

## 6. 硬验收项

- 两文档同事实 ⇒ 1 Fact + 2 证据边；同文档同版本重复发布不重复计数
- 事实键两级回落（合同编号 / 文档私有）+ 无条款号用 ordinal 区分
- 撤一份 ⇒ 只删该文档证据、事实与兄弟证据保留；撤最后一份 ⇒ 事实删除；幂等不为负
- 发布补偿只回滚本次边/事实；既有事实属性不被改写
- GRAPH 路逐证据 ACL fail-closed；引用锚点/标题取可访问证据；隐藏文档 id 不泄漏
- A5 不退步

## 7. 测试汇总

| 套件 | 结果 |
|---|---|
| 5a 新增/改造（原语/事实键/入图/撤回/桥接/复核/抽取） | 全绿（各任务报告逐项） |
| 5a 回归（9 文件） | **143 passed + 2 既有基线红** |
| GRAPH 路/复核专项 | 52 + 回归 75 |
| ruff（改动文件） | 新代码 0；7 项均为 `document_service.py` 既有债（含既有 F821） |

## 8. 部署验证（真栈冒烟，2026-12-06）

重建后端镜像 + 迁移 0195；两份同合同号（HT-2026-1205-001）合同 PDF：
- 抽取均得 `contractNo=HT-2026-1205-001`，共同条款 2.3；
- 复核各确认 2.3 ⇒ 图里 **1 个 Fact**（`ht-2026-1205-001#2.3`）+ **2 条证据边**（A ver100 / B ver101，
  count=2，页 1）；
- 删 A ⇒ count=1，仅剩 B 证据，事实保留；删 B ⇒ 事实删除，DB 行 0；
- **A5（v2 + `--corpus-only`）**：0.9877 / 1.0 / 0.9839 / 1.0 / 1.0，逐项等于基线。
（注：本地 oMLX embedding 服务曾停止导致首次 A5 失败，启动后重跑通过。）

**终审修复后复验（2026-12-06）**：重建镜像后第二对同合同号（HT-2026-1206-001）合同：
复核 2.3 各确认 ⇒ 1 Fact + 2 证据边（count=2，边属性 title/amount 均随证据携带）→ 删两份文档 ⇒
事实删除、`facts=0`；A5 重跑逐项等于基线。

## 9. 关联

- 设计：`docs/superpowers/specs/2026-12-05-batch5a-multi-evidence-facts-design.md`
- 计划：`docs/superpowers/plans/2026-12-05-batch5a-multi-evidence-facts.md`
- 管线 wiki：`Harness/wiki/document-pipeline.md`「多证据 / 撤回语义」节
- 4a 挂账：`Harness/changes/2026-12-05-batch4a-graph-pilot/summary.md` §4
