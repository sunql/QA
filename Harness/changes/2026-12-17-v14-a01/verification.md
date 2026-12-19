# A01 · V1.4 统一检索与业务域隔离 —— 验证记录

- **日期**：2026-12-18
- **代码 commit**：`bce8d644`（基线 `926c6a24`）
- **环境别名**：`local-isolated:qa_metadata_test_v14a01@localhost:5434`（**专属可销毁**；测试库 SSOT 在 5434）
  + Neo4j `bolt://localhost:7688`（独立实例）+ Milvus 共享实例库名 `qa_v14a01`
  （**本包零向量写入**：召回为替身）
- **业务源**：**未连**（采购样例只读；Oracle 本机无实例）
- **生产**：**未部署 / 未外发 / 未代签**
- **命令**：统一走 `backend/run_a01_tests.sh`（内含隔离环境变量 + `/tmp/qa_pytest_lock.py`
  fcntl 排他锁 ⇒ **同机串行**）

## 1. 命令与退出码

| # | 命令（`backend/` 下） | 结果 | 退出码 |
|---|---|---|---|
| 1 | `./run_a01_tests.sh -q app/tests/unit/test_knowledge_document_search.py app/tests/unit/test_chat_document_context.py app/tests/unit/test_knowledge_unified_service.py app/tests/unit/test_knowledge_budget.py app/tests/unit/test_p103_t02_reference_loss_baseline.py app/tests/unit/test_v13_a01_entry_adapter.py app/tests/unit/test_v13_a01_entry_cases.py app/tests/unit/test_v13_a01_review_fixes.py app/tests/unit/test_v13_a01_route_diff.py app/tests/unit/test_v14_a01_entry_consumption.py app/tests/unit/test_v14_a01_role_boundary.py` | **133 passed** | **0** |
| 2 | `./run_a01_tests.sh -q app/tests/unit/test_agent_tools_procurement.py app/tests/unit/test_agent_tools_procurement_policy.py app/tests/unit/test_document_clearance_admin.py app/tests/unit/test_agent_tool_layer_contract.py app/tests/unit/test_knowledge_document_search.py app/tests/unit/test_chat_document_context.py app/tests/unit/test_chat_usage_cost.py` | **90 passed** | **0** |
| 3 | `./run_a01_tests.sh -q app/tests/unit/test_test_db_url_guard.py app/tests/unit/test_no_production_host_in_tests.py app/tests/unit/test_pg_support_guard.py`（守卫 R1–R4 / 生产主机 / PG 支撑） | **29 passed** | **0** |
| 4 | `./run_a01_tests.sh -q app/tests/unit/test_v14_d01_asset_key_dialects.py app/tests/unit/test_v14_d01_identity_inventory.py app/tests/integration/test_v14_d01_role_snapshot.py`（**复用** D01 的支撑模块 ⇒ 回归） | **43 passed** | **0** |
| 5 | `uv run ruff check <本包 11 个文件>` | **All checks passed** | **0** |
| 6 | `git diff --check` | 无行尾空白 | **0** |
| 7 | `python -m alembic upgrade head`（`DATABASE_URL` = `qa_metadata_test_v14a01`） | 升级到 **0218** | **0** |
| 8 | `python -m scripts.v14_a01_route_diff --cases app/tests/fixtures/v14_a01_entry_cases.json --out-dir ../Harness/changes/2026-12-17-v14-a01 --commit $(git rev-parse HEAD)` | 用例 9 个；对照行 **54** 行；召回行 **54** 行；D07 样本 **6** 行 | **0** |

⚠️ **全量 unit 套件未跑**（仓内已知 IO 挂起，不作门禁）⇒ 用**定向套件**（命令 #1–#4）。
⚠️ **覆盖率本轮未给出**（执行体不跑全量覆盖率）⇒ 由 CI 分片给出，门槛 80% 不变。
⚠️ 本包**未 push** ⇒ CI 全量门禁与覆盖率由合并后 CI 给出。

## 2. §3 执行清单逐项结论

| 任务项 | 结论 | 关键证据 |
|---|---|---|
| **A01.01** 入口清单 / 开关 / 身份与组织来源 | **完成（已有证据 + 仅补测）** | `entry-map.csv`（3 行 × 12 列，**实测**消费度）；身份全部**服务端取**（`CurrentUser` / `AgentToolContext.user` ⇒ `ctx.actor` 还原） |
| **A01.01** 未指定业务对象时的服务端授权上限 | **完成，但结论是「有密级/版本上限、**无组织上限**」** | 上限：密级闸 + 目录状态闸 + P0-02 指针闸 + 域闸（仅本体路）；**缺口**：文档层无组织维度（`role-boundary.md` §3） |
| **A01.01**「业务入口是否真正消费返回值」 | **完成（确证缺陷 → 最小修改）** | 缺陷 D1–D4（`tasks.md` §2）；`test_v14_a01_entry_consumption.py` **12 例** + 源码级 AST 守卫 |
| **A01.02** 两个组织的同名对象 + 两份同名文档 | **完成（仅补测）** | `test_v14_a01_role_boundary.py`（9 例，真实 PG）；复用 D01 世界 |
| **A01.02** 路由前候选 / 授权后命中 / 重排 / 模型输入摘要 | **完成（新增测量）** | `route-diff.csv` 的 `candidatesBeforeAuth` / `hitsAfterAuth` / `ranking` + `rankingScores` / `modelInputDigest` |
| **A01.02** 中文名称 / 企业键 / 同名歧义的排序（**先确认评分规则再改**） | **完成（规则已确认；**评分未改**）** | 评分规则 = **RRF（K=60）**，只用名次不用分值（`fusion.py:29-30,126-128`）；实测分数 0.016393 / 0.016129 / 0.015873 = 1/61、1/62、1/63 ⇒ 规则吻合。⚠️ 中文名 / 企业键 / 同名歧义属**不同语义空间**（对象名 vs 对象 code vs 文档关联键）⇒ 检索链里**不相交** ⇒ **本包不改评分**（混排会引入不可解释的排序） |
| **A01.03** 权限异常**直接停止** | **完成（已有证据 + 复跑）** | `entry_adapter.py:300-304`（`KnowledgeScopeError` ⇒ `_failClosed`，**不回落旧路径**）；V1.3 用例 `test_scopeFailureIsFailClosed` 在命令 #1 内复跑通过 |
| **A01.03** 普通超时 ⇒ 同一范围内输出有依据的结果并**标不完整** | **完成（确证缺陷 → 最小修改）** | 实测 `RB-TIMEOUT-PARTIAL`：内部 `TIMEOUT`、`incomplete=1`、**文档路 3 条证据照常交付**、Chat 注入块 sha256 长度 **126 → 224 字节**（标记进模型输入）、Agent/API 对外 `INCOMPLETE`；命中里**无任何非语料 ref** ⇒ 无伪造引用 |
| **A01.03** 旧路径无法证明等价授权 ⇒ **不降级** | **完成（已有证据）** | 同「权限异常直接停止」 |
| **A01.04** 实际命中证据 + 权限版本交给 A02 | **完成（需修改 → 新增）** | `entry_retrieval_port.py`（实现 A02 的 `RetrievalPort`）；`four-return-contract.md` 含 `policyVersion` 字段说明与「隔离库为 0、须生产侧重取」的显式标注 |
| **A01.04** 向 D07 提供**仅文档失权**的可回放样本 | **完成（需修改 → 新增）** | `d07-replay-sample.jsonl` **6 行**（3 入口 × 2 路径），字段集按总控 §4；6/6 **PASS**（失权文档命中 0 条） |
| **A01.04** 对象层失权的可回放样本 | **外部待验（当前不可表达）** | 文档表无组织 / 数据源维度 ⇒ 「撤权 ⇒ 文档不可检索」在文档链上不可表达 ⇒ 交 D02 / D03 / C02 |

## 3. 验收矩阵逐行判定（任务书 §4）

| 用例 | 条件与动作 | 判定依据 | **本轮判定** | 证据 |
|---|---|---|---|---|
| **A01-C01** | 无对象过滤且仅授权组织 A | 三个入口均没有 B 的片段、标题、统计和引用 | **BLOCKED**（域层与资产层 PASS；**文档层结构性不满足**） | 域层：`test_businessDomainGateIsolatesByPrimaryOrg`（点名别组织域的对象 ⇒ 空结果）PASS；资产层：`test_crossOrgSubjectSeesNothingOnOtherDatasource`（A 的主体在 B 的源上可见集合为空）PASS；**文档层**：`test_sameNamedDocumentsAreIndistinguishableInDocumentLayer`（两份跨组织同名文档**都**返回）⇒ **缺口 G1/G2** ⇒ 交 D02 / D03 / C02（接口需求见 `role-boundary.md` §4） |
| **A01-C02** | 高分候选均无权且低位有可见项 | 预算内扩召有结果，耗尽明确标记 | **PASS** | V1.3 用例 `C01-ONLY-4TH`（旧路径 topK=3 取不到第 4 条；统一路径扩召命中 `DOC-4`）+ 预算封顶标记（`BudgetPlan.budgetExhausted` + `incompleteReason`）⇒ 命令 #1 复跑通过；本包 `route-diff.csv` 对照行可见旧/新路径差异 |
| **A01-C03** | 权限服务异常与普通超时分别注入 | 前者不得重试宽权限路径，后者无伪造引用 | **PASS** | 权限异常：`test_scopeFailureIsFailClosed`（断言旧路径**不被调用**）；普通超时：实测 `RB-TIMEOUT-PARTIAL`（3 条**真实**证据交付、`TIMEOUT` 标出、`incomplete=1`、命中里无非语料 ref） |
| **A01-C04** | 企业键命中与中文同名 | 记录实际分数和排序，不能越过可见域 | **PASS**（记录项）+ **PASS**（不越界） | 分数与排序：`route-diff.csv` 的 `ranking` + `rankingScores`（如 `V14DOC_A@1:0.01639344262295082`）；不越界：`test_businessDomainGateIsolatesByPrimaryOrg`（可见域外 ⇒ 空结果）+ `test_invisibleEntityKeysYieldEmptyNotEverything`（V1.3 复跑） |

⚠️ **A01-C01 判 BLOCKED 的理由**（不是「跑不到」，是**结构性不可满足**）：
文档表**没有**组织 / 数据源维度（`document_catalog` 全列无 org / datasource；
`document_entity_relation.entity_key` 只到本体 / 业务对象语义键）⇒ 跨组织同名文档
在检索层**不可分辨**。⇒ 这是**归属包**（D02 / D03 / C02）的 schema 边界，
A01（独占检索）**只取证 + 固化现状 + 交接口需求**，不越界改 schema。

## 4. 角色边界结论（W1 优先项）

| 层 | 跨组织同名是否隔离 | 证据 |
|---|---|---|
| **资产 / 授权层** | ✅ **隔离成立** | 跨组织同名的资产键**只差 `database` 段**（owner / name 完全相同）：A 的键全含 `:THBI:`、B 的全含 `:THBI2:` ⇒ **裸名比对不足以隔离**，必须带 `database` 段（`test_sameNamedObjectsHaveDifferentAssetKeys`） |
| **授权集的作用域** | ✅ **隔离成立** | `resolveEffectiveAssets` 按 `datasource_id` 收窄 ⇒ A 的主体在 B 的源上**可见集合为空**（`test_crossOrgSubjectSeesNothingOnOtherDatasource`） |
| **域层（业务域）** | ✅ **隔离成立** | 域按**主组织**推导可见性 ⇒ 点名别组织域的对象 ⇒ 空结果（`test_businessDomainGateIsolatesByPrimaryOrg`） |
| **召回候选层** | ⚠️ **纵深不足** | `filterClassesByAssetKeys` 解析出 `database` 段却**丢弃** ⇒ 比对退化为 `(owner, name)`（`test_recallLayerDropsDatabaseSegment` 固化现状）；该层自述**不是安全边界** |
| **执行层** | ✅ **隔离成立** | `EffectiveAssetAccess.allowsAsset` 按**整串**比较 ⇒ `database` 段参与判定（`test_executionLayerComparesWholeAssetKey`） |
| **文档检索层** | ❌ **不隔离（缺口）** | 文档表**无组织 / 数据源维度**；密级闸**只按密级**放行（不读 `user.departments`）⇒ 零授权主体仍拿得到 L1 文档（`test_noneProfileSubjectStillSeesDocumentsInDocumentLayer` 固化现状） |

## 5. 入口「是否真正消费返回值」逐入口核对表

| 入口 | 调用点 | 开关 | 身份来源 | 组织来源 | 消费 `outcome` | 消费 `incomplete` | 消费 `conflicts` | 消费 `message` | 对外载体 | 判定 |
|---|---|---|---|---|---|---|---|---|---|---|
| **Chat** | `chat_document_context.buildDocumentContextResult`（`chat_service.py:467` / `chat_stream_query.py:484` 经 `buildDocumentContext`） | `CHAT_DOC_CONTEXT_UNIFIED`（叠加 `CHAT_DOC_CONTEXT`） | 服务端 `CurrentUser`（白名单按 `userId`） | `CurrentUser.departments` | 间接（→ 不完整标记 / 冲突行） | ✅ **是**（注入块追加标记） | ✅ 是 | ❌ 否 | **注入块**（prompt 内部） | **已消费**（V1.3 之前**否**） |
| **Agent** | `agent_tools_procurement.policyComplianceHandler` / `procurementPolicySearchHandler` / `contractDocumentSearchHandler` | `AGENT_PROCUREMENT_UNIFIED` | `AgentToolContext.user` ⇒ 缺失时按 `ctx.actor` 还原（还原不到 ⇒ **不检索**） | 同上 | ✅ 是（`retrievalStatus`） | ✅ **是**（`retrievalIncomplete`） | ✅ 是（`conflicts`，V1.3 已有） | ❌ 否 | `ToolResult.data` + `answer` 话术 | **已消费**（V1.3 之前**否**） |
| **API** | `procurement_knowledge_documents.searchProcurementKnowledgeDocuments` | `PROCUREMENT_DOCUMENTS_UNIFIED` | `Depends(getCurrentUser)` | 同上 | ✅ 是（`X-Retrieval-Status`） | ✅ **是**（`X-Retrieval-Incomplete`） | ❌ 否 | ❌ 否 | **响应头**（**体不变**） | **已消费**（V1.3 之前**否**） |

⚠️ **Chat 入口没有状态 token**（对外形态是自然语言注入块）⇒ `publicStatus` 列记 `PROMPT`；
「消费度」按「注入块里带上了状态语义」判定（`test_v14_a01_entry_consumption.py`）。
⚠️ **Agent 工具不接 `entityKeys`**（工具契约里没有该参数）⇒ Agent 入口**不做对象收窄**
（实测 `X02-EMPTY-AUTH`：Agent 命中 1 条，API 命中 0 条）⇒ **既有行为，不是本包引入**；
登记给 A02 / A05 评估是否需要给工具补对象收窄。

## 6. 复跑命令（全部可重跑）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v14-a01/backend

# 1) 建库 + 迁移（一次）
export DATABASE_URL="postgresql+asyncpg://qa_user:<密码>@localhost:5434/qa_metadata_test_v14a01"
export TEST_DATABASE_URL="$DATABASE_URL"
export SECRET_KEY="v14a01-local-only-not-a-production-secret"
.venv/bin/python -m alembic upgrade head

# 2) 定向套件（A01.01/02/03/04 的全部断言）
./run_a01_tests.sh -q app/tests/unit/test_knowledge_document_search.py \
  app/tests/unit/test_chat_document_context.py app/tests/unit/test_knowledge_unified_service.py \
  app/tests/unit/test_knowledge_budget.py app/tests/unit/test_p103_t02_reference_loss_baseline.py \
  app/tests/unit/test_v13_a01_entry_adapter.py app/tests/unit/test_v13_a01_entry_cases.py \
  app/tests/unit/test_v13_a01_review_fixes.py app/tests/unit/test_v13_a01_route_diff.py \
  app/tests/unit/test_v14_a01_entry_consumption.py app/tests/unit/test_v14_a01_role_boundary.py

# 3) 对照测量 + 专项产出
.venv/bin/python -m scripts.v14_a01_route_diff \
  --cases app/tests/fixtures/v14_a01_entry_cases.json \
  --out-dir ../Harness/changes/2026-12-17-v14-a01 --commit "$(git rev-parse HEAD)"

# 4) 守卫
./run_a01_tests.sh -q app/tests/unit/test_test_db_url_guard.py \
  app/tests/unit/test_no_production_host_in_tests.py app/tests/unit/test_pg_support_guard.py
```

## 7. 未执行项（原因 + 复跑命令）

| 项 | 原因 | 复跑命令 / 条件 |
|---|---|---|
| 真实向量召回质量（Recall@10 ≥ 90% / @5 ≥ 95%） | 需 **B01 的已发布有效版本语料**；本轮**替身召回**（`retrievalMode=stub`）⇒ **不得**当真实召回率验收 | 同 §6 命令 #3（换成真实召回实现后同口径重跑） |
| 生产 `policyVersion` | 隔离库 `permission_policy_version` **无行** ⇒ 实测 **0**（**0 = 无基线行，不表示版本未变**） | 生产侧读 `permission_policy_version`（步骤见 D01 归档 `production-schedule-identity-steps.md`） |
| Oracle 真实源 | 本机无实例（1521 未监听） | 同上（D01 已给三方言只读步骤） |
| 前端冒烟 | 本包**零前端改动** | — |
| 生产部署 / 业务签核 | 任务书禁止 | — |
| 文档层组织维度的修复与复验 | **跨包**（D02 / D03 / C02 的 schema 边界） | 绑定落地后：把 `test_v14_a01_role_boundary.py` 的两条固化现状用例改成断言隔离，并复跑 §6 命令 #2 |
