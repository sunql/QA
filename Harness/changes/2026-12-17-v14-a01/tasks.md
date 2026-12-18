# A01 · V1.4 统一检索与业务域隔离 —— 任务清单与逐项登记

- **日期**：2026-12-18
- **代码 commit**：`bce8d644`
- **基线**：`926c6a24`

## 0. 登记口径

| 标记 | 含义 |
|---|---|
| **已有证据** | 基线里已有可复核的证据 ⇒ **只引用，不重跑** |
| **仅补测** | 实现已在，缺证据 ⇒ **只补测试** |
| **需修改** | **确证缺陷** ⇒ 先写失败用例 / 现状用例，再做**最小修改** |
| **外部待验** | 依赖别的包 / 生产环境 / 业务签核 ⇒ **本包不代做**，登记复跑条件 |

---

## 1. §3 执行清单逐项登记

### A01.01 —— 列出 Chat / Agent / API 的调用点、开关、用户与组织来源；核实未指定业务对象时仍有服务端授权上限

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| 三个入口的调用点、开关、身份来源 | **已有证据 + 仅补测** | 基线 `Harness/changes/2026-12-16-v13-a01-p1-02/entry-map.csv`（15 行）已列；本包**升级**为带**实测消费度**的 `entry-map.csv`（3 行，12 列，由 `scripts/v14_a01_route_diff.py` **实测**产出） |
| 组织来源（`CurrentUser.departments`） | **已有证据** | `app/services/knowledge/permission.py:181-199`（`resolveAllowedOrgCodes`）+ `:84-109`（`deriveVisibleDomains` / `narrowDomainsByOrgs`）⇒ 域可见性按**主组织**推导 |
| 「未指定业务对象时仍有服务端授权上限」 | **已有证据（部分）** | 服务端上限存在：① 文档级密级闸（`document_clearance.buildClearanceFilter`）；② 目录状态闸（`DocumentCatalog.status`）；③ P0-02 有效版本指针闸；④ 域闸（**仅本体路**，`unified_retrieval.py:434-443` 的 HIGH-2 整改）。⚠️ **但**「组织授权上限」在**文档层不存在**（见 §3 A01.02 与专项 `role-boundary.md`）⇒ 结论是**「有密级与版本上限，无组织上限」** |
| **「业务入口是否真正消费返回值」逐入口核对** | **需修改** | 基线三个入口都只取 `evidence` ⇒ **确证缺陷**。本包：① `publicStatusOf` 单一词表；② 三入口各自承载；③ **源码级守卫**（AST）防回退。详见 §2 |

### A01.02 —— 建两个组织的同名对象、两份文档及同义名称；记录路由前候选、授权后命中、重排和模型输入摘要；比较中文名称、企业键、同名歧义的排序，先确认评分规则再改

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| 两个组织的同名对象 | **仅补测** | 复用 D01 的 `seedSnapshotWorld`（两数据源 `THBI`/`THBI2` × 两组织 × 三档位）⇒ `app/tests/_v14_a01_support.py`；用例 `test_sameNamedObjectsHaveDifferentAssetKeys` / `test_crossOrgSubjectSeesNothingOnOtherDatasource` |
| 两份同名文档 | **仅补测** | `V14DOC_A` / `V14DOC_B`：**文档名完全相同** + **关联业务对象完全相同**（`PO:PO001`）⇒ 同名歧义的最强形态 |
| 同义名称 | **仅补测（口径已确认）** | 中文名走**对象名**（`BusinessObject.name`，如「采购订单」）；企业键走**对象 code**（`PO` / `SUPPLIER`）；文档关联走 `entity_type`（= 业务对象 code）+ `entity_key`（= 实例键 / 企业编码）。⇒ 三者是**不同语义空间**，检索链里**不相交** ⇒ 排序**不混用**（见下） |
| 记录**路由前候选 → 授权后命中 → 重排 → 模型输入摘要** | **需修改（新增测量）** | `route-diff.csv` 的四列：`candidatesBeforeAuth` / `hitsAfterAuth` / `ranking` / `modelInputDigest`。⚠️ 模型输入摘要**只留 sha256 指纹 + 长度** ⇒ 归档不含业务正文 |
| 比较中文名称 / 企业键 / 同名歧义的排序，**先确认评分规则再改** | **已有证据（本包不改评分）** | 评分规则在 `services/knowledge/fusion.py`（`stableKey` 含 `release_id` / `release_version` ⇒ 不同版本不互相覆盖；融合分只用于排序/解释）。⇒ **本包不动评分**：中文名 / 企业键不在同一排序空间（前者是对象名，后者是对象 code），混排会引入不可解释的排序 ⇒ 只记录、只取证 |
| 同名歧义的隔离结论 | **外部待验（缺口）** | 文档层**无组织 / 数据源维度** ⇒ 跨组织同名文档**不可分辨**（`test_sameNamedDocumentsAreIndistinguishableInDocumentLayer` **固化现状**）。⇒ 交 **D02 / D03 / C02**（接口需求见专项 `role-boundary.md` §4） |

### A01.03 —— 核实权限异常直接停止；普通超时只允许在同一范围内输出有依据的结果并标不完整；旧路径无法证明等价授权则不降级

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| 权限异常**直接停止**（不重试宽权限路径） | **已有证据** | `entry_adapter.py:300-304`：`KnowledgeScopeError` ⇒ `_failClosed`（空 + 降级，**不回落旧路径**）；`unified_retrieval._resolveScope` 把解析异常统一转成 `KnowledgeScopeError` ⇒ **fail-closed**（回落旧口径 = 跳过域级授权 = fail-open） |
| 普通超时 ⇒ **同一范围内**输出有依据的结果 | **已有证据 + 仅补测** | `unified_retrieval._expandLoop`：扩召超时 ⇒ **已取到的证据照常交付**、状态标 `TIMEOUT`；实测（`RB-TIMEOUT-PARTIAL`）文档路 3 条证据**全部交付**，内部状态 `TIMEOUT` |
| 普通超时 ⇒ **标不完整** | **需修改** | 基线三个入口**都不消费** `incomplete` ⇒ 模型把故障读成「库里就这些」。本包最小修改：三处承载（注入块 / 工具 data / 响应头）⇒ 实测注入块长度 126→224 字节（标记进模型输入） |
| 旧路径无法证明等价授权 ⇒ **不降级** | **已有证据** | 同上（`KnowledgeScopeError` ⇒ fail-closed，不回落）。⚠️ 其他异常仍回落旧路径（`entry_adapter.py:305-319`）—— 那是「编排层挂了」的降级，**不是**授权不可解析 |

### A01.04 —— 把实际命中证据和权限版本交给 A02；向 D07 提供仅文档失权的可回放样本

| 子项 | 登记 | 证据 / 落点 |
|---|---|---|
| 实际命中证据交给 A02 | **需修改（新增）** | `entry_retrieval_port.py`：`EntryRetrievalPort`（实现 A02 的 `RetrievalPort` 协议）+ `toRetrievalResult()`（逐字段对齐）+ `summarizeOutcome()`（脱敏摘要）。⚠️ A02 的 `RetrievalPort` 协议在基线里**无任何生产实现** ⇒ 两阶段取证协调器不可达 ⇒ 本包补上实现（**不改 A02 的文件**） |
| **权限版本**交给 A02 | **已有证据 + 仅补测** | 权限版本在 D01 的快照里（`role-snapshot.json` 每格 `policyVersion`）。⚠️ 隔离库实测 **0**（`permission_policy_version` 无行）⇒ **0 表示「无基线行」，不表示「版本未变」** ⇒ **不得**据此推断生产版本（须生产侧读）。本包把 `policyVersion` 写进四返回契约的字段说明，交 A02 时**显式带上「隔离库为 0，需生产侧重取」** |
| 向 D07 提供**仅文档失权**的可回放样本 | **需修改（新增）** | `d07-replay-sample.jsonl`（6 行：3 入口 × 2 路径），字段集按总控 §4：`task_id / case_id / commit / environment / fixture_hash / expected / observed / status / evidence / owner`。⚠️ **「仅文档失权」在文档链上只有一种表达**：`ai_context_enabled=false`（运营在文档中心关掉 ⇒ 不参与检索）⇒ 样本按此构造 |
| 对象层失权的可回放样本 | **外部待验（不可表达）** | 文档表**没有**组织 / 数据源维度 ⇒ 「某组织被撤权 ⇒ 该组织的文档不再可检索」在文档链上**不可表达** ⇒ 交 D02 / D03 / C02（绑定落地后才可补样本） |

---

## 2. 确证缺陷清单（先写失败用例 / 现状用例，再最小修改）

| # | 缺陷 | 证据（基线） | 处置 | 验证 |
|---|---|---|---|---|
| **D1** | 三个业务入口**只取 `evidence`** ⇒「查不动」与「查不到」对外不可区分 ⇒ 违反 A01.03「标不完整」 | `chat_document_context.py`（旧 `formatDocumentContext(list(retrieval.evidence), retrieval.conflicts)`）；`agent_tools_procurement.py:490`（旧）；`procurement_knowledge_documents.py:73`（旧 `return list(retrieval.evidence)`） | 最小修改：① `publicStatusOf`；② 三处承载 | `test_v14_a01_entry_consumption.py`（12 例）+ 源码级 AST 守卫 |
| **D2** | A02 的 `RetrievalPort` 协议**无生产实现** ⇒ 两阶段取证协调器在生产链路**不可达** | `grep -rn "RetrievalPort\|TwoPhaseRetrievalCoordinator" app/` 只命中 `app/services/retrieval_execution_port.py` 与 `app/tests/unit/test_v13_a02_execution_context.py` | 新增 A01 侧实现（**不改 A02 文件**） | `entry_retrieval_port.py` + A02 侧消费说明（专项 `four-return-contract.md`） |
| **D3** | API 入口**丢弃全部状态** ⇒ 调用方无法区分「超时」与「无命中」 | 同 D1 第 3 条 | 响应头（**体不变**） | `test_apiEntryExposesRetrievalStatusHeader` |
| **D4** | Chat 入口**不向模型标不完整** | 同 D1 第 1 条 | 注入块追加标记（默认态逐字不变） | `test_chatEntryMarksIncompleteResult` + `test_chatEntryLegacyPathIsUnchanged` |

## 3. 已确证的**跨包缺口**（本包只取证 + 固化现状 + 交接口需求）

| # | 缺口 | 归属 | 本包动作 |
|---|---|---|---|
| **G1** | 文档表**无组织 / 数据源维度** ⇒ 跨组织同名文档在检索层**不可分辨** | D02 / D03 / C02 | 固化现状用例 + 接口需求（`role-boundary.md` §4） |
| **G2** | 文档密级闸**只按密级**放行（不读 `user.departments`）⇒ 零授权主体仍拿得到 L1 文档 | 同上 | 固化现状用例 |
| **G3** | 召回候选层丢弃资产键的 `database` 段 ⇒ 纵深不足（边界在执行层） | D01（既有设计） | 固化现状用例 + 登记（**本包不改**） |
| **G4** | 「四返回」中的**拒绝（DENIED）在入口层不可达**（入口恒含文档路 ⇒ 域闸只作用本体路） | — （本包**已登记**） | 在契约里显式写明：入口层「拒绝」表现为 `DEGRADED`（域可见性不可判定），**DENIED 只在纯本体路出现**；对外一律 `NOT_VISIBLE` |

## 4. 未执行项（原因 + 复跑命令）

| 项 | 原因 | 复跑命令 |
|---|---|---|
| 真实向量召回质量（Recall@10 / @5） | 真实语料需 **B01 的已发布有效版本**；本包用替身召回 | `cd backend && .venv/bin/python -m scripts.v14_a01_route_diff --cases app/tests/fixtures/v14_a01_entry_cases.json --out-dir <dir> --commit $(git rev-parse HEAD)`（换成真实召回实现后同口径重跑） |
| 生产 `policyVersion` | 隔离库 `permission_policy_version` 无行 ⇒ 实测 0（**不等于**生产版本） | 生产侧读 `permission_policy_version`（D01 已给只读步骤） |
| Oracle 真实源 | 本机无实例（1521 未监听） | 见 D01 归档 `production-schedule-identity-steps.md` |
| 前端改动 | 本包**零前端改动** | — |
| 生产部署 | 任务书禁止 | — |
