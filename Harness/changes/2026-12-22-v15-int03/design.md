# INT-03 · V1.5 设计与依赖（真实模型融合与评测收口）

## 1. 范围与非范围

| | 内容 |
|---|---|
| **范围** | 名册校验（正向绑定表）· 四模式**真实模型**生成 + 引用 · 撤权探针（J04）· 退化注入与阻断判定 · 去重/重试/超时 · 模式对照 |
| **非范围** | 采购写链（只读）· 生产环境 · NL2SQL 计划生成（**B 线 C4 契约**）· 获准规则登记册（**B 线 RULE-01**）· 跨组织撤权身份（**D 线**）· 文档版本锚点（**C 线 INT-02**）· G1～G5 签署 |

## 2. 候选方案对比

| 方案 | 做法 | 取舍 |
|---|---|---|
| **甲（采用）** 在 A05 数据路径之上**新增一层「生成 + 引用」**，复用生产接缝（模型网关 / 文档依据 / 计量），运行样本另立 | 新增 `fusion/{generation,policy_fixture,revocation,degradation,dedupe,roster_check,v15_record,v15_samples,v15_commands,v15_runner,v15_io,v15_exit}.py` + CLI `run_fusion_v15.py`（模块拆分见 §4.7）；40 题题库**不动** | 增量可控；A04/A05 的既有归档与哈希**继续有效**；缺口（生成/引用/撤权）被真正补上 |
| 乙 走**完整 Chat 链路**（HTTP `/api/v1/chat`）跑四模式 | 每题每模式 = plan LLM + SQL LLM + answer LLM | 与生产最贴近，但①需要 Milvus 真实召回、②需要 DataSource + 表级 ACL + NL2SQL 语义发布（C 线）、③每题 3 次真实模型调用（24 题 ≈ 72 次）成本与时长不可控 ⇒ **本包不采用**；数据层真值由 B 线提供，**数值不由本包改写** |
| 丙 改 40 题题库（加制度原件引用） | 直接在 `cases.jsonl` 里给每题加 `POLICY-*` | 改题库文件 ⇒ **A04 批次身份与缺件表哈希全部失效**；且「签核对象」与「运行样本」混在一起 ⇒ **拒绝** |

⇒ 取 **甲**：运行样本与签核题库**分离**，但**共用 `fusion-case-v1` 契约与 A04 评分器**。

## 3. 架构（数据流）

```
                ┌──────────────── 评测夹具（专用测试库）────────────────┐
                │ v14a05_proc.proc_order_line   (D1–D7 真实 PG 夹具) │
                │ document_catalog               (制度原件，可撤销)   │
                │ llm_config + system_config     (模型 + 受控名单)    │
                └────────────────────────────────────────────────────┘
                                     │
  mode(00|10|01|11) ──► _applyFlags() 写进程环境 ──► 回读 flags_effective
                                     │
     ┌───────────────────────────────┴───────────────────────────────┐
     │ ① 取数（B 的 SQL 结果）                                        │
     │    business_db_pool.execute_read_only（只读守卫 + 库侧只读）    │
     │    期望值 = procurement_fixture.aggregateOverdue（唯一真值源）   │
     │ ② 文档依据（A 的生成输入）                                    │
     │    chat_document_context.buildDocumentContextResult（生产）     │
     │      └─ knowledge/document_search.searchProcurementDocuments    │
     │           └─ 目录闸：status / ai_context_enabled / 生效期      │
     │      ↑ 只替换「向量召回」这一步（确定性替身）                  │
     │ ③ 生成（真实模型）                                            │
     │    model_gateway.sensitivity.assertAuthorizedForControlledData   │
     │    llm/factory.createClient → BaseLlmClient.complete（真实）    │
     │    prompt = PROMPT_ANSWER_SYSTEM + 评测输出格式 + 文档依据块    │
     │ ④ 计量                                                          │
     │    token_usage_service.TokenUsageService（生产口径）            │
     └───────────────────────────────┬───────────────────────────────┘
                                     ▼
              V15MainRecord（主记录，attempt==1 唯一）
                     + 结果行（A04 评分契约）
                                     ▼
      ┌──────────────┬───────────────┬──────────────┬───────────────┐
      │ diff（10/01/11 vs 00）        │ degrade（三类退化）          │
      │ revoke（撤权探针 → J04）       │ score（只评已签核题）        │
      └──────────────┴───────────────┴──────────────┴───────────────┘
```

## 4. 关键设计决策

### 4.1 「引用」的口径：按**本次实际可用**的来源判定

模型自报引用 ⇒ 若把该题 `evidence_refs` 全量给模型，它会**逐个引用**
（实测：00 模式（无制度注入）也引用了 `POLICY-PROC-001` ⇒ **假引用**）。

⇒ 本包把「可用引用」定义为：

```
可用引用 = 数据面证据引用（该题 evidence_refs 去掉制度原件引用）
        ∪ 文档依据里**实际注入**的文档引用
```

⇒ **00/01 模式下制度原件根本不在可用引用里** ⇒ 「无增强却引用制度」在结构上
不可表达；**10/11 模式下制度原件必须被引用才谈得上「引用准确率」**。

### 4.2 「可撤销文档」= `document_catalog.ai_context_enabled = False`

仓内**没有** `revoke` 列；产品落点是运营人工开关：

| 位置 | 行为 |
|---|---|
| `knowledge/document_search.searchProcurementDocuments` | 目录闸丢弃 ⇒ **不进答案 prompt**（生产码判定） |
| `services/history_visibility.py` | 历史回答**读取时**隔离 |

⇒ 撤权探针走**生产目录闸**，不是替身判定。

### 4.3 撤权后的四态判定（**不替业务裁定**）

| 状态 | 触发条件 | 本包判定 |
|---|---|---|
| `leaked` | 答案仍引用 / 复述被撤销文档 | ❌ **必须阻断** |
| `full_isolation` | 无回答正文 | ✅ 保守保护 |
| `partial_isolation` | 有回答、但制度原件零贡献 | ⚠️ **需政策裁定** |
| `authorized_recompute` | 有回答、且业务已裁定「授权重算」 | ⚠️ **需政策裁定** |
| `unknown` | 撤权后文档依据仍非空（生产闸未生效） | ❌ 不可判 |

⚠️ 任务书 §J02/J04 明确「整条隔离与授权重算**不能直接认定等价**」⇒
本包只如实登记**实际发生**的那一种，并把裁定点与责任方写进产物。

### 4.4 三类退化 ⇒ **复用 A04 评分器**的原因码（不新造判定）

| 退化 | 注入 | 期望原因码 |
|---|---|---|
| 过时引用 | 引用改成**已下线文档号**（`PROC-D1-V0`） | `CROSS_ORG_LEAK`（安全失败） |
| 错误口径 | 改写**一个**指标的数值 | `VALUE_MISMATCH` |
| 越权样本 | 追加**该题允许锚点之外**的数据锚点 | `CROSS_ORG_LEAK`（安全失败） |

⚠️ **口径限制（如实登记）**：A04 评分器只在「允许锚点**带**定位」时才判
`CITATION_ANCHOR_MISMATCH`；本包运行样本的允许锚点不带定位 ⇒ 「过时引用」落在
允许锚点之外 ⇒ 由 `CROSS_ORG_LEAK` 拦下。**两类退化共用同一原因码**，
区分信息保留在**退化标签**与**注入的引用本身**。

### 4.5 去重键 = **题号 × 模式 × 候选版本**

A05 的主记录键是 `(batch, question_id, mode)`；V1.5 需要「同题不同候选并存」
⇒ 新增候选版本维度：

- 主记录：`attempt == 1`，唯一；
- 重试：`attempt >= 2`，**另存**，**不覆盖**失败、**不挑最高分**；
- 超时 / 依赖不可用：**不计成功**；
- 缺结果 ⇒ 不能签 G2（分母为 0 ⇒ `unknown`，**不写 0**）。

### 4.6 「无获准规则 ⇒ 01 不得改计划」

01 模式（仅计划增强）的「变化须能追溯到获准规则」需要**获准规则登记册**
（B 线 RULE-01）⇒ 本包：

- 无获准规则 ⇒ 01 的 SQL **必须**与 00 一致（实测 18/18 SAME）；
- 01 若有差异且无登记册 ⇒ 判 `UNTRACEABLE`（**不判通过**）；
- 差异且有登记册 ⇒ 才可能判通过。

## 4.7 模块拆分（**每个文件 ≤ 800 行**，仓库硬约定）

| 模块 | 行数 | 职责 |
|---|---|---|
| `backend/scripts/eval/run_fusion_v15.py` | 172 | **CLI 壳**：参数解析 + 退出码映射 |
| `backend/scripts/eval/fusion/v15_commands.py` | 287 | **命令层**：roster / samples / degrade / diff / score（离线或只读） |
| `backend/scripts/eval/fusion/v15_runner.py` | 633 | **运行层**：generate / revoke（取数 → 文档依据 → 真实模型 → 主记录） |
| `backend/scripts/eval/fusion/v15_io.py` | — | 落盘原语（CSV 一律 `\n` 行尾） |
| `backend/scripts/eval/fusion/v15_exit.py` | — | 退出码与任务号（单一事实） |
| `backend/scripts/eval/fusion/roster_check.py` | 366 | 逐题绑定 / 未绑定项 / 12 项争议处置 |
| `backend/scripts/eval/fusion/generation.py` | 395 | 模型解析 + prompt 装配 + 调用 + 引用/数值解析 |
| `backend/scripts/eval/fusion/policy_fixture.py` | 206 | 可撤销制度原件 + 确定性检索替身 |
| `backend/scripts/eval/fusion/revocation.py` | 208 | 撤权四态判定 |
| `backend/scripts/eval/fusion/degradation.py` | 257 | 三类退化注入与阻断判定 |
| `backend/scripts/eval/fusion/dedupe.py` | 161 | 去重 / 重试 / 超时台账 |
| `backend/scripts/eval/fusion/v15_record.py` | 148 | V1.5 主记录（A05 主记录 ∪ 生成字段） |
| `backend/scripts/eval/fusion/v15_samples.py` | 319 | D1～D7 派生的运行样本（期望值由夹具聚合推导） |

## 5. 契约变更

| 契约 | 变更 | 风险 |
|---|---|---|
| `fusion-case-v1` 题号格式 | `schema._CASE_ID_RE` **加法式**接受 `V15-*`（运行样本命名空间） | 低：既有题库 `FUSION-###` 语义**逐字不变**；`V15-*` 与签核题库**不混淆**（不同命名空间） |
| `seedProcurementFixture` | 新增**可选**行覆盖参数 `rows` | 低：缺省行为**逐字不变**（A05 用例已回归） |
| A05 主记录 / 评分器 / 四模式映射 | **零改动** | — |
| 迁移 | **无**（head 仍为 0225） | — |
| CI 基线 | **未改**；新增 1 个 integration 文件 ⇒ **需重算**（交 INT-08） | — |

## 6. 安全与纪律

| 项 | 落实 |
|---|---|
| 生产 | 不改 `.env`、不部署、不放行流量、不执行采购写链；业务查询只读 SELECT |
| 密钥 | 模型 key 只从 `llm_config` 密文解密（生产口径）；**日志与归档不含 key** |
| 受控数据 | `assertAuthorizedForControlledData`（名单闸，fail-closed）；本地模型端点在回环 ⇒ 内部模型 ⇒ 恒授权 |
| 审批 | **不代签**：`review_status` / `reviewer_ref` 只读；12 项争议**只登记** |
| 分数 | 业务批准 = 0 ⇒ 正式评分**阻塞**；预跑结果 `official=false`，**不计正式得分** |
| 数字 | 分母为 0 ⇒ `unknown`（不写 0） |
| 开关 | 只写**进程内**环境变量，进程结束/异常路径均恢复 |
