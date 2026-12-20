# A03 · V1.4 —— 基线与起点（baseline）

> 分支 `feat/v14-a03`（基点 `fedbee6e` = A02 #260 合入 main 后）· 本包提交见 `summary.md`
> 专用测试库 `qa_metadata_test_v14a03`（alembic head **0220**）· Milvus 逻辑库 `qa_v14a03`
> Neo4j `bolt://localhost:7688`（`qa-neo4j-test`）

---

## 1. 起点事实（不是猜测，是本包开跑前实测/固化）

### 1.1 V1.3 #234 交付了什么

| 产物 | 位置 |
|---|---|
| 迁移 0218（证据信封 + 绑定执行号） | `backend/alembic/versions/0218_evidence_envelope_binding.py` |
| 结论↔证据服务 | `backend/app/services/claim_evidence_service.py` |
| 文档证据信封 + 定位符 | `backend/app/services/document_evidence_service.py` |
| SQL / 指标证据落库 | `backend/app/services/evidence_record_service.py` |
| 回查目标解析 | `backend/app/services/citation_target_service.py` |
| 回查端点 | `backend/app/api/v1/evidences.py::getEvidenceTarget` |
| 七组结构样例 | `backend/app/tests/integration/test_p103_v13_a03_samples.py` + `locator-check.csv` |

### 1.2 ★ 起点最关键的一条：整套机制**生产上一环都没接上**

来源：`Harness/changes/2026-12-17-v14-a03/binding-chain-map.md`（本包开跑前由前一轮
探查固化，本包**直接复用**，未重复探索）。

| 符号 | 起点生产调用方 |
|---|---|
| `bindClaimEvidence` | **无**（仅 `test_p103_v13_a03_claim_map.py`） |
| `buildClaimMap` | **无** |
| `persistDocumentEvidence` | **无**（仅 `test_p103_v13_a03_evidence_envelope.py`） |
| `resolveLocatorForBlocks` | **无** |
| `GET /api/v1/evidences/{id}/target` | 前端**零引用** |

⇒ **A03.01 的实质工作 = 把这条链接上**（不是重做机制）。

### 1.3 起点另外三条真问题（同样来自绑定链地图 §8）

1. **chat 多步证据 `step_id` 恒 NULL**（只有 Agent 编排 runner 会设 `stepId`）；
2. **`bindClaimEvidence` 的 docstring 夸大**（写着「缺省时从当前执行上下文取」，
   实现默认恒 `None`）；
3. **证据 payload 存完整 SQL 原文，但 `params` 恒 `{}`、结果行不存**（只存 hash）
   ⇒ 参数化查询的参数值不进证据（敏感值不泄漏，可复核性打折）。

### 1.4 起点登记的三个缺口（V1.3 归档 `tasks.md` §5）

| 编号 | 缺口 | 本包归属 |
|---|---|---|
| **G1** | 导出 PDF **整体丢弃引用**（`ChatExportTurn` 无 `citations` 字段） | **A03.03 本包处理** |
| **G2** | 「撤权后**截图**不可读」未单独取证（本仓**无独立缩略图通道**） | **A03.04 本包登记** |
| **G3** | 采购知识检索证据无文档版本（`sourceRef` 只有 `documentId`） | 不越界（P1-09/A04 题库链） |
| **G4** | **v1 检索态（当前默认）引用无版本维度** | **A03.02 本包如实判定**（见 `verification.md` §4） |

### 1.5 起点环境事实（实测）

| 项 | 值 | 取证 |
|---|---|---|
| `DOCUMENT_VECTOR_COLLECTION` 默认 | **v1** | `backend/app/config.py:88-89`（默认 `"v1"`） |
| v1 检索返回字段 | **无** `version_id` / `parse_run_id` / `block_ids` | `backend/app/services/rag_service.py:488` |
| v2 检索返回字段 | 含 `version_id` / `parse_run_id` / `block_ids` | 同上 |
| 主 chat 是否发 `citations` 事件 | **否**（只有 `rag_qa_service`=doc_qa、`wiki_qa_service`=wiki_qa 发） | `grep EVENT_QA_CITATIONS` |
| 本仓是否有缩略图端点 | **无**（`thumbnail` 在 backend/frontend 零命中） | grep |
| 本仓是否有预签名公开地址 | **无**（`presign`/`signed_url` 零命中）；唯一公开地址是数据质量报告分享（**1–30 天**过期、可吊销） | grep + `backend/app/services/evaluation_report_share_service.py` |

---

## 2. 上游交接物（全部已在 main，本包**复用**不改写）

| 来源 | 内容 | 本包用法 |
|---|---|---|
| #234（V1.3 A03） | 迁移 0218、`claim-map.jsonl` / `locator-check.csv` / `coverage-denominator.json` | 结构样例**只作回归**；列与契约直接复用 |
| #256（P1-05） | 关系准入统一 + 关联摘要展示侧收窄 | **别改回**（本包未触及） |
| #241（C01） | A05 原文真值 `Harness/changes/2026-12-17-v14-c01/a05-truth/a05_page_region_truth.json`（32 份，逐份 sha256） | **外部待验**（需真实语料授权） |
| #242（B04） | Excel 锚点（`colStart/colEnd`、`headerRows/headerPaths`、`imageSha256`、锚点 `7/one_cell/F13`） | A03.02 的 Excel 锚点口径对齐 |
| #235（D05） | 跨进程撤权 + `_Gate` 屏障夹具 | A03.04 撤权取证沿用同一判定 |
| #260（A02） | `retrieval_port_binding.py` + `execution_context.py`（`executionId` / `stepId`） | **同一把 `executionId`**；A03 的绑定与证据用它 |
| #259（D10） | `frontend/src/tests/DocumentQaCitation.test.tsx:107` 注释仍写「302 丢参」 | 本包**已修正文案**（断言不变） |

---

## 3. 本包不复用的（明确不越界）

- 公共发布 / 版本指针（B01）、Office 适配器（B02）、PDF 解析（C01）；
- 权限判定与撤权屏障（D 线）、采购知识检索的证据版本（P1-09 / A04）；
- 生产部署与放行；G1/G2 签署；G3 联调。
