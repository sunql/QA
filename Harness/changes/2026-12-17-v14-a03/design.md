# A03 · V1.4 —— 设计（design）

> 一句话：**把 V1.3 交付但生产不可达的「结论 ↔ 证据 ↔ 执行步骤 ↔ SQL 引用 ↔ 资产/版本」整条链接上，
> 并对每环给出可复核证据；开关默认关（上线等价旧行为）。**

---

## 1. 设计主线：一条链，六个环

```
                       ┌────────────────────────── 一次执行（executionId） ──────────────────────────┐
  ①结论 ──②绑定──③执行步骤 ──④SQL 结果引用 ──⑤资产与文档版本 ──⑥前端渲染
   │        │        │             │                │                    │
 结论正文  claim_   step_id    Evidence(SQL_     Evidence(DOCUMENT)   引用卡 / 导出件
 (wiki 页  evidence  (逐步)    QUERY)+hash      +asset/version/      +版本徽标
  或回答)  .row                          locator        授权回查入口
```

| 环 | 起点（V1.3） | 本包处置 |
|---|---|---|
| ① 结论 | 只有 wiki 页的 `knowledge_claim`（问答结论无处安放） | **迁移 0220**：`claim_evidence.claim_id` 放宽可空 ⇒ 问答结论可挂（`session_id` + `execution_id` + `step_id` 定位） |
| ② 绑定 | `bindClaimEvidence` **无生产调用方** | 新增 `evidence_binding_pipeline.bindConclusionEvidence`（**带开关**）+ 页学习链接线 |
| ③ 执行步骤 | chat 多步 `step_id` **恒 NULL**；`bindClaimEvidence` **不取**上下文 | `execution_context.stepExecutionScope` + 多步逐步包裹；`resolveBindingContext` 补缺省 |
| ④ SQL 结果引用 | SQL 证据**已**在生产落库（`business_db_pool`） | **只补步骤号**（③）；结论↔SQL 绑定走 ②（问答结论） |
| ⑤ 资产与文档版本 | `persistDocumentEvidence` **无生产调用方** | 新增 `document_citation_evidence`：文档问答的引用 ⇒ 文档型证据（资产/版本/片段/原件指针/定位符） |
| ⑥ 前端渲染 | doc_qa **有**引用渲染（`DocumentQaCitationList`）；wiki_qa 有；主 chat **后端不发**引用事件 | **只核验 + 登记缺口**（主 chat 无引用可渲染 ⇒ 非「丢弃」） |

---

## 2. 开关（三档，**默认 legacy = 上线等价旧行为**）

单点真源：`backend/app/services/binding_modes.py`（**零重依赖** —— 导出渲染层
刻意不依赖 ORM）。

```
V14_A03_BINDING_MODE            = legacy | shadow | candidate     （总闸，默认 legacy）
V14_A03_BINDING_MODE_CHAT       = 同上（逐入口覆盖，优先于总闸）
V14_A03_BINDING_MODE_DOC_QA     = 同上
V14_A03_BINDING_MODE_WIKI       = 同上
```

| 档 | 行为 |
|---|---|
| `legacy` | **不写**任何绑定行、不写文档证据、导出件不带引用块 ⇒ 与 V1.3 **逐字一致** |
| `shadow` | 算出「本该绑什么」记进**执行上下文的证据收集器**（`v14_a03.binding.shadow`），**不写库** ⇒ 可在不落库的前提下核对接线是否正确 |
| `candidate` | 真写：绑定行 / 文档证据 / 导出件引用块 |

未知取值 ⇒ `legacy`（安全默认：宁可不绑，不可乱绑）。

**为什么导出件引用块与绑定共用一把开关**：导出件的引用块是本包新增的排版
内容（V1.3 缺口 G1），未签核前不应出现在交付件里；共用一把开关 ⇒ 只可能出现
两种状态（完全旧 / 完全新），不会出现「绑定写了但导出没写」的半开状态。

---

## 3. 迁移 0220 —— 结论 ↔ 证据绑定支持「问答结论」

**为什么必须改表**：`claim_evidence.claim_id` NOT NULL ⇒ 只能挂 wiki 结论。
问答链路（Chat / 文档问答）**没有 wiki 页行可指** ⇒ 哪怕把绑定服务接上去，
「数值结论 ↔ SQL 证据」也无处安放。

```
claim_evidence
  claim_id    UUID→ BIGINT FK knowledge_claim.id，**改为可空**
  session_id  VARCHAR(64) 可空  ← 新增
```

- `claim_id IS NOT NULL` ⇒ wiki 结论（**语义与 0211/0218 逐字一致，零变化**）；
- `claim_id IS NULL` ⇒ 问答结论，正文在 `session_message.content`，
  由 `session_id` + `execution_id` + `step_id` 定位；
- ⚠️ **NULL 不是「没有结论」** —— 读侧不得据此丢行 ⇒ `buildClaimMap` 由
  `inner join` 改 `outer join`。

**唯一约束不动**：`uq_claim_evidence_pair (claim_id, evidence_id)` 保持不变
（PostgreSQL 视 NULL 互异 ⇒ 问答结论的幂等由应用层保证：先查
`(claim_id IS NULL, evidence_id, session_id, execution_id, step_id)` 再写）。

**回退**：downgrade **不静默删数据** —— 存在 `claim_id IS NULL` 的行时
直接 `RAISE EXCEPTION`，要求人工处置。

---

## 4. 服务层设计

### 4.1 `services/binding_modes.py`（新，零重依赖）

模式判定的**单一真源**。被三处消费：结论绑定、导出件引用块、文档问答证据落库。
导出渲染层（`pdf_export_service`）的模块约定是「不接触 DB / ORM / FastAPI」
⇒ 模式判定必须能脱离 ORM 单独 import ⇒ 单独成文件。

### 4.2 `services/evidence_binding_pipeline.py`（新）

```python
bindConclusionEvidence(session, *, evidenceId, role, scope,
                       claimId=None, sessionId=None,
                       executionId=None, stepId=None, autoCommit=True) -> BindingOutcome
```

- `claimId` 非空 ⇒ wiki 结论（`bindClaimEvidence`）；
- `claimId` 为空 ⇒ 问答结论（`bindExecutionEvidence`）；
- 三档开关；**绑定失败不抛异常**（返回 `applied=False` + 原因码）——
  绑定是「事后可查」的旁路能力，**不得把主链路带崩**。

### 4.3 `services/claim_evidence_service.py`（改）

| 改动 | 理由 |
|---|---|
| `bindClaimEvidence` 增 `autoCommit` | 页学习链要「删旧 + 插新 + 写绑定」**同事务**（V1.3 的 docstring 承诺过，实现里 `commit` 把事务切断了） |
| `bindClaimEvidence` 缺省执行号/步骤号从上下文取 | 起点问题 ②：docstring 夸大、实现恒 `None` ⇒ **补齐实现** |
| 新增 `bindExecutionEvidence` | 问答结论绑定（`claim_id` 为 NULL） |
| `bindExecutionEvidence` 幂等键含 `step_id` | 多步互不覆盖（第二步不得被第一步的绑定顶掉） |
| `buildClaimMap` 改外连接 + 增 `claimKind` / `sessionId` | 否则问答结论那几行**整行丢掉** |

### 4.4 `services/document_citation_evidence.py`（新）

文档问答的引用 ⇒ 文档型证据：

| 环节 | 口径 |
|---|---|
| 资产键 | `citation.document_id`；**缺失即未知**（不拿文档名当键） |
| 版本 | `citation.versionId`（camelCase 优先）；非正整数 ⇒ `None` |
| 片段 | `citation.blockIds[0]`（可空） |
| 原件指针 | `document_version.source_key`（**快照**）；版本未知 ⇒ `None` |
| 定位符 | `resolveLocatorForBlocks`（**DB 真值**）优先，引用帧自带的页码/章节/段号兜底 |
| 内容哈希 | `sha256(chunk_text)` |

⚠️ **定位符取不到就是取不到** —— 块命中不了 ⇒ 定位符只有页码/章节/段号；
**绝不回落「第一页」**。

### 4.5 `services/execution_context.py`（改）：`stepExecutionScope`

```python
with stepExecutionScope(stepId):   # 只改 stepId，执行号不变
    ...
```

chat 多步 / 流式多步的每一步执行期间把**步骤号**放进统一执行上下文 ⇒
`evidence_record_service.peekStepId()` 读到真值 ⇒ SQL / 指标证据落 `step_id`。

### 4.6 `services/learning/claim_extractor.py`（改）：页学习链接线

抽取落库时顺带写「结论 ↔ 证据」绑定（角色 `DERIVED_FROM`：同页 + 有内容哈希
⇒ 过 `bindClaimEvidence` 的伪造校验）；**不 commit**（同事务）；
本轮抽取有**自己的执行号**（作用域内，不污染调用方上下文）。

⇒ 「结论 ↔ 证据」在生产上**第一次**有了写入方。

---

## 5. 导出件设计（A03.03）

### 5.1 缺口 G1 的实质

`session_history_service.buildExportPayload` **已经 select 了**
`SessionMessage.citations`（可见性复核要用），但 `_turnFromRows` **没把它放进**
`ChatExportTurn` ⇒ 导出 PDF 里**一条引用都没有**（没有序号、没有版本、没有
回查入口）。

### 5.2 补法

- `ChatExportTurn.citations`（新增，可空）⇒ `_turnFromRows` 填
  `asst.citations`（**只保留有 `document_id` 的** —— 没有资产键的引用回查不了，
  印进 PDF 只会给打不开的号）；
- `services/export_citation_lines.py`（新，纯函数）⇒ 引用行：

```
[1] 合同与送货表（DOC-A03-0001） · 版本 7 · 回查：/api/v1/documents/DOC-A03-0001/source?versionId=7（需授权）
[2] 合同与送货表（DOC-A03-0001） · 版本未知（该引用无版本维度，不得以当前版本顶替） · 回查：/api/v1/documents/DOC-A03-0001/source（需授权）
```

- `pdf_export_service` 加「引用」块（`candidate` 档才输出）。

### 5.3 「禁止长期公开地址」

回查入口是**站内相对路径**（`/api/v1/documents/...`），**不是公开 URL**：
读者必须回到系统内、带自己的身份重新走「登录 + 密级闸 + 数据权限复核」。
导出件里**不产生任何长期公开地址**（全仓无预签名机制；唯一公开地址是数据
质量报告分享，**1–30 天**过期且可吊销）。

### 5.4 「交付前复核当前权限」

**已有**（本包核验，未改）：`POST /sessions/{id}/export.pdf` 走
`assertSessionOwnership` → `revalidateSessionDataAccess` → `buildExportPayload`
（`_hiddenAssistantIds` 把**失权轮次**整轮隔离：正文换中性占位、SQL/图/用量清空、
**引用不落进导出件**）→ `recheckExportDelivery`（交付前再复核一次）。
⇒ **撤权后导出不交付失权原文**。

---

## 6. 撤权后四类面（A03.04）

| 面 | 通道 | 撤权后 | 判定 |
|---|---|---|---|
| 历史 | `GET /sessions/{id}/messages` | 该轮**隔离**（正文中性占位、引用置空） | 已有证据，本包补测 |
| 导出 | `POST /sessions/{id}/export.pdf` | 同上（不交付失权轮次） | 已有证据，本包补测 |
| 预览 / 原件 | `GET /documents/{key}/source\|preview` | **403**（密级闸，先于任何字节/缓存读） | 已有证据，本包补测 |
| **缩略图** | —— | **本仓无独立缩略图通道**（grep 零命中） | **登记缺口 G2**（V1.3 已登记，本包复认） |

### 6.1 「缺依赖 / 原件缺失」的明确原因

`GET /api/v1/evidences/{id}/target` 增 `reason` 原因码（加性字段）：

| reason | 含义 |
|---|---|
| `RESOLVED` | 可定位 |
| `NO_VERSION_DIMENSION` | 无版本维度 ⇒ **不得以当前版本顶替** |
| `NOT_DOCUMENT_EVIDENCE` | 不是文档型证据（SQL / 指标没有原件） |
| `NO_ASSET` | 未绑定资产 |
| `VERSION_ROW_MISSING` | **缺依赖**：版本行已清理 / 不属于该文档 |
| `ORIGINAL_POINTER_MISSING` | 版本行在，但原件指针缺失或不可解析 |

⚠️ 「原件对象在对象存储里被删」**不在该端点判定**（存储故障与「对象不存在」
不可区分 ⇒ 会把基础设施故障误报成 404）；该情形在**取件**端点
（`GET /documents/{key}/source?versionId=`）如实返回 404
（`MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND`）。

---

## 7. 版本维度的诚实结论（v1 vs v2）

| 检索档 | chunk 带版本？ | 证据层能否钉住版本 | 「换版后旧回答不跳最新」 |
|---|---|---|---|
| **v1**（**当前默认**，`DOCUMENT_VECTOR_COLLECTION` 默认 `v1`） | **否** | **否**（`version_id` 恒 NULL） | **不成立** —— 诚实结论是「版本未知」：回查端点返回 `status="no_version"`，前端显式标橙色「版本未知」徽标，**绝不回落当前版本** |
| **v2** | 是 | **是** | **成立** —— 证据钉住那一版；换版后回查仍指旧版（原件指针快照） |

⇒ 「切 v2」属 B01 / B03 域，**本包不越界**；本包把 v2 路径**接好并测到**。

---

## 8. 明确不做

- 不改权限判定、不改撤权屏障、不改检索语义；
- 不动唯一约束 `uq_claim_evidence_pair`；
- 不改 `Evidence.claim_id`（旧单 FK 兼容双读保留）；
- 不代 G1 / G2 签署、不做 G3 联调、不部署生产；
- 不改主 chat 的 `MessageItem`（**后端根本不发引用事件** ⇒ 无引用可渲染）。
