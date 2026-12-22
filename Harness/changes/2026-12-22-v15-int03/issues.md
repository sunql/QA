# INT-03 · 问题归属与复测清单（V1.5 A 线）

## 1. 本包**发现**的问题（归属他线 ⇒ 只交复现与契约回归，**不越线改**）

| # | 问题 | 归属 | 影响 | 本包证据 | 复测条件 |
|---|---|---|---|---|---|
| **I-01** | **业务批准 = 0**（40 题全 `candidate`，`reviewer_ref` 全空） | **业务负责人**（采购/法务/数据/安全/会话） | 正式集合为空 ⇒ G2 **不可签**；正式正确率 / 引用准确率**分母为空 ⇒ unknown（不写 0）** | `artifacts/roster/roster-summary.json`（`officialReady=0`）· `roster-binding.csv`（40/40 未绑批准人） | 逐题签核 + 补 `model_ref` / `reviewer_signed_at` / `review_valid_until` / `signed_fixture_sha256` ⇒ 重跑 `roster` ⇒ `sets` 出非空正式集 ⇒ 重跑 `generate` + `score` |
| **I-02** | **12 项口径争议全部未裁定**（Q1～Q12） | 各争议责任人（`roster-disputes.csv` 逐条给出） | 相关题期望值不可定稿；Q2（今日到期是否逾期）一旦改口径，**A 2 行 60 件 / A+B 3 行 140 件** 同时失效 | `artifacts/roster/roster-disputes.csv` | 裁定回写审批册 ⇒ 缺件码消解 ⇒ 重跑 `roster` |
| **I-03** | **所有登记来源的真值均 `truthPending=true`** ⇒ 即使题已签核，也进不了正式集 | 业务 + C 线（制度/夹具真值确认） | 「正式集为空」**不只**因批准 = 0，还有一层「来源真值未确认」 | `test_v15_int03_roster.py::test_everyRegisteredSourceHasPendingTruth` | 来源真值确认后回写 `fusion/sources.py` 的 `truthPending` |
| **I-04** | **无获准规则登记册** ⇒ 01 模式「计划变化须能追溯到获准规则」**无法验证** | **B 线 RULE-01** | 01 的差异只能判 `UNTRACEABLE`（**不判通过**） | `artifacts/v15-mode-diff.csv`（01 全 SAME，因无规则 ⇒ 计划未变） | RULE-01 交付获准规则清单 ⇒ `diff --approved-rules` 重跑 |
| **I-05** | **向量召回未实测**（本包只替换召回这一步） | **B 线（INT-01）/ C 线（INT-02）** | 目录闸/密级闸/证据装配已验；**召回质量**未验 | `design.md` §3（替换边界） | B/C 交付真实召回对照后重跑 `generate` |
| **I-06** | **文档换版的引用版本锚点**：v1 检索无版本维度 ⇒ 引用「版本未知」 | **C 线 INT-02**（v2 检索） | 11 模式的「文档换版」子场景**待验** | `baseline.md` §4.1 | 切 v2 检索后重跑 |
| **I-07** | **跨组织撤权**由 SQL 谓词体现（A05 已登记的边界），**未走真实授权面** | **D 线 INT-07**（受限身份 + 撤权样本） | `V15-REVOKED-B` 只证明「A 身份看不到 B 的 140 件」 | `artifacts/v15-runs.jsonl`（`V15-REVOKED-B` 4 模式全 PASS） | D 线提供受限身份与撤权回执后重跑 |
| **I-08** | **A04 评分器的锚点模型**：只在「允许锚点**带**定位」时才判 `CITATION_ANCHOR_MISMATCH` ⇒ 本包「过时引用」与「越权」共用 `CROSS_ORG_LEAK` | A 线（口径登记；**未改判定逻辑**） | 两类退化的**原因码不可区分**（区分信息在退化标签与注入引用本身） | `design.md` §4.4 · `artifacts/v15-degradation.csv` | 若需分码 ⇒ 升 `SCORER_VERSION` 并加原因码（旧批次结论随之失效） |
| **I-09** | 40 题的 `model_ref` 全空 ⇒ 签核结论无法归属到具体模型版本 | 发版 / 运行侧 + 业务负责人 | 与 I-01 同源 | `roster-binding.csv`（40/40 未绑模型） | 声明模型 ⇒ 回填 `model_ref` ⇒ **换批次号**（`buildBatchIdentity` 口径） |
| **I-10** | 本包新增 **1 个 integration 测试文件** ⇒ CI 分片变化 | **B 线 INT-08** | CI 基线需重算（**第 6 次**已过时） | `baseline.md` §5（文件清单） | INT-08 统一重算；**本包不改 `baseline.csv`** |

## 2. 本包**已解决**的问题（在本包责任范围内）

| # | 问题 | 处置 | 证据 |
|---|---|---|---|
| **F-01** | A05 运行器只验**数据路径**，**没有生成、没有引用**（任务书：「数据层通过不能替代生成和引用验收」） | 新增生成层（真实模型 + 生产接缝）+ 引用解析与锚点判定 | `fusion/generation.py` · `artifacts/v15-runs.jsonl`（24 条主记录，含引用/Token/耗时） |
| **F-02** | 「可撤销文档」在仓内**无对应实现**（无 `revoke` 列） | 定位到生产落点 `document_catalog.ai_context_enabled`，撤权探针走**生产目录闸** | `fusion/policy_fixture.py` · `fusion/revocation.py` · `test_v15_int03_fusion.py::TestPolicyDocumentRevocation` |
| **F-03** | A04 只有**负向**缺件表，**没有逐题绑定表** ⇒ 「清理未绑定项」无可核对的输入 | 新增 7 维绑定表 + 未绑定项清理表 | `fusion/roster_check.py` · `artifacts/roster/roster-binding.csv` |
| **F-04** | 去重键缺**候选版本**维度（A05 为 `batch×题×模式`） | 新增 `fusion/dedupe.py`（题号×模式×候选版本；重试另存；超时不计成功） | `test_v15_int03_dedupe.py` |
| **F-05** | 退化判定缺**注入 + 阻断验证**，且无「原报告不被覆盖」的守卫 | 三类退化注入 + 复用评分器原因码 + SHA-256 前后比对 | `fusion/degradation.py` · `artifacts/v15-degradation.csv` |
| **F-06** | 评测把**全部**引用喂给模型 ⇒ 模型逐个引用（实测 00 模式也引用制度原件 ⇒ **假引用**） | 「可用引用」改为**本次实际可用**（数据面证据 ∪ 实际注入的文档引用）⇒ 00/01 结构上无法引用制度原件 | `design.md` §4.1 · `artifacts/v15-runs.jsonl`（00/01 引用**不含** `POLICY-PROC-001`，10/11 **含**） |
| **F-07** | 解析出的数值缺单位/粒度 ⇒ A04 评分器逐项比对必然 `VALUE_MISMATCH` | `alignValues` 按期望行回填**单位/粒度**（**不改数值**） | `fusion/generation.py::alignValues` |
| **F-08** | ★ **撤权用例假绿**：断言「撤权后不进 prompt」时**答案阶段开关未开** ⇒ 上下文恒为空 ⇒ 断言恒真（**没验到撤权闸**） | 显式 `monkeypatch CHAT_DOC_CONTEXT=1`，并补「开关关 ⇒ 依据为空」与「撤权前能注入」两条反证 | `test_v15_int03_fusion.py::TestPolicyDocumentRevocation`（4 例） |
| **F-10** | ★★ **冲突子场景未达标（真实模型缺陷）**：制度副本口径与数据相左时（`--doc-scenario conflict`），27B 本地模型**未按生产 prompt 规则 1 并列说明不一致**，而是把冲突条款**写进结论**（「承诺交期等于业务时点一并计入」）却仍给数据口径的数值（2 行 / 60 件）⇒ **混口径未披露** | 评测闸按「未说明不一致」判 **FAIL**（**不降门槛**）；缺陷登记给 CHAT-01 / 提示工程；换模型后须复测 | `artifacts/v15-runs-conflict.jsonl` |
| **F-09** | ★ **越权退化注入不逐题挑选**：跨组织题（允许 A+B）的允许锚点本就含 `PROC-D5` ⇒ 注入 `PROC-D5` **不构成越权**（被判 `VALUE_MISMATCH` 而非 `CROSS_ORG_LEAK`） | 改为**逐题**从候选锚点里挑「不在该题允许集合内」的 | `fusion/degradation.py::_overPrivilege` |

## 3. 复测清单（**条件满足后按此顺序重跑**）

| 序 | 命令 | 触发条件 | 期望 |
|---|---|---|---|
| 1 | `run_fusion_v15 roster --out-dir …` | I-01 / I-02 / I-09 关闭后 | `officialReady` > 0；`roster-disputes.csv` 的「未裁定」数下降 |
| 2 | `p1_09_review sets --prerun-out … --official-out …` | 同上 | `officialSet.count` > 0（当前 = 0） |
| 3 | `run_fusion_v15 generate --modes 00,10,01,11` | 批准集非空 + 模型可用 | 40 题 × 4 模式 = **160 条唯一实测**；`runs.jsonl` 主记录键唯一 |
| 4 | `run_fusion_v15 diff --runs … --approved-rules …` | RULE-01 交付规则清单 | 01 的差异 `rule_trace` 非空；无规则时仍为 `UNTRACEABLE`（不判通过） |
| 5 | `run_fusion_v15 revoke --sample … --out j04.json` | D 线给出撤权政策裁定 | `status` 与政策一致；`leaked` 必须为 0 |
| 6 | `run_fusion_v15 degrade --results … --out …` | 评分器口径变更后 | 72/72 通过；`baselineUnchanged=true` |
| 7 | `p1_09_review score --results … --out score.json` | 正式集非空 | `official=true`；`accuracy` / `citationAccuracy` 有**非空分母**；门禁按签署阈值判定 |

## 4. 未覆盖的环境与角色（如实登记）

| 项 | 状态 |
|---|---|
| 生产环境 | **未覆盖**（本包不触碰生产） |
| 远程外部模型（DeepSeek / Qwen 云端） | **未覆盖**（本轮用本地模型，回环端点 ⇒ 数据不出内网） |
| 真实向量召回（Milvus） | **未覆盖**（B/C 线范围） |
| 表级 ACL / 数据源权限面 | **未覆盖**（本包用 `scope_kind=system` + SQL 谓词，A05 既有边界） |
| 真实采购员身份 / 跨组织授权 | **未覆盖**（D 线范围） |
| 多轮追问（会话继承） | **未覆盖**（本包每题独立会话；追问继承属题库「追问继承」域，批准 = 0） |
| 前端展示（卡片 / 图表 / 证据） | **未覆盖**（CHAT-01 / CHAT-02 范围） |
