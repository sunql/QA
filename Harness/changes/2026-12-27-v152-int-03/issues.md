# INT-03 · V1.5.2 A5 问题归属与复测清单（融合评测与退化裁决 · 第 3 批）

> ⚠️ 本清单**不含**任何代签；每条都写明**责任方**与**复跑条件**。
> L2 侧的异常另见 `artifacts/L2-exceptions.md`（本文件只列**评测主线**的问题）。

## 1. 本包**已解决**的问题（代码在本包内）

| # | 问题 | 修法 | 证据 |
|---|---|---|---|
| F-1 | 「批准数 = 0」只有一句话，没有逐题口径 | 新增 `fusion/v152_roster.py` ⇒ `approved-roster.csv`（40 行 × 24 列）+ 可答性分档 + 五要素去重键 | `artifacts/approved-roster.csv` |
| F-2 | 8 道采购条款题被**整体**记成「不可答」 | 新增 `contract_fixture.py` + `v152_contract_samples.py` ⇒ 013/014 **实测可答**（锚点可核 + 语料回读），015～020 **锚点不可核** | `artifacts/mode-results.csv` 的 `answerability` 列 |
| F-3 | 文档事实题**抽不出数值**（生成契约写死「数值必须来自查询结果」） | `AnswerRequest.sourceKind` + `EVAL_OUTPUT_FORMAT_DOC`（数据题格式**逐字不变**） | `app/tests/unit/test_v15_int03_generation.py::TestDocumentFactOutputContract` |
| F-4 | 「（无）」「（无可用引用）」被当成**引用编号** ⇒ 误报越权（假红） | `parseCitations`：占位 + 含中文 token 不算引用；**非法 ASCII 引用仍被解析**（安全检查未削弱） | 同上 `::TestCitationPlaceholderHandling` |
| F-5 | 文档事实题**无依据时**（增强关 / 零命中）被判「缺指标」失败 | 拒答期望模式（`denyModes`）+ 三条判据（无数值 / 无引用 / 不泄露期望值） | `artifacts/run/runs.jsonl`（模式 `00`/`01` 6/6 拒答正确） |
| F-6 | 模式对照把「基线本就无依据」的题判成「10 改了数值」（假退化） | `commandDiff` 对该情形判 `NA` 并写明「不适用」 | `artifacts/mode-diff.csv`（18 SAME / 6 NA，退出码 0） |
| F-7 | 真实运行**不可追溯**（无提示版本 / 召回结果 / 行键 / 规则命中原因） | 主记录 +6 字段；`mode-results.csv` 30 列 | `artifacts/mode-results.csv` |
| F-8 | 合同原件**没有**可撤销夹具 | `contract_fixture.py`（`document_catalog` 生产落点 + 语料锚点回读） | `app/tests/integration/test_v15_int03_fusion.py::TestContractFactQuestion` |
| F-9 | 建模「25 候选」**不可复跑**（仓外脚本、无退出码、测试不产出） | 本轮真跑复现（同一 `scopeKey`）+ 新增**可复算**的人工核实脚本 | `artifacts/ont08/`、`tools/manual_review_candidates.py` |

## 2. 本包**登记但未解决**的问题（外部阻塞 / 跨包）

| # | 问题 | 责任方 | 复跑条件 | 严重度 |
|---|---|---|---|---|
| O-1 | **业务批准 = 0** ⇒ G2「40 道批准题 × 4 模式 = 160 条」**分母为空** ⇒ **不可签** | 业务负责人（签核）+ 采购业务负责人 | 40 题按审批册第 3 节逐题签核并填 `reviewer_ref`；A5 按同一名册复跑 40×4 并重算分母 | **P0（阻断 G2）** |
| O-2 | 12 项口径争议（Q1～Q12）**全部未裁定** | 各争议责任人（法务 / 采购业务 / 安全 / 数据口径） | 裁定并回写审批册第 5 节 | **P0（阻断签核）** |
| O-3 | **规则候选进不了已存在的审阅入口**：`modeling_review.py:452` 仍返回 409「B2 审阅契约尚未合入」，而 B2 #321 **已在 HEAD 祖先链** ⇒ 提示已过期；前端亦无 RULE 专用请求 | **C4 → B2** | C4 改接 `POST /api/v1/business-rules/from-candidate/{id}`；B2 补端到端用例 | P0（L2 #1） |
| O-4 | #325 的真实 RULE 候选**未交付 payload** ⇒ 「缺 `payload.definition`」只能用合成反例 | C4（交付）+ B2（消费） | 真实候选补 payload 后复跑 `POST /from-candidate/{id}` | P1 |
| O-5 | **引用粒度**：生产引用是**文档级**，题库锚点是**页级** ⇒ G2「引用准确率 ≥95%」在这 8 题上**结构性不可达** | A03（回答引用）/ C 线 INT-02（v2 检索的版本 + 位置锚点） | 上游产出页级 / 版本级引用后重跑 | P0（阻断 G2 引用指标） |
| O-6 | **题库量纲互斥**：013 记 `0.3`（=0.3%）、014 记 `0.3`（=30%）⇒ 任何单一口径都无法同时满足 | **A04（题库 owner）** | 题库修订并升版本；A5 按新题库复跑 | P0（阻断条款题签署） |
| O-7 | `FUSION-013` 的 `breakdown={"per_day":0.003}` 与同行 `value=0.3` **差 100 倍**，且生成契约无该字段 ⇒ 永远 `VALUE_MISMATCH` | A04 | 同上 | P1 |
| O-8 | 题库 `unit="比例"` 与原文 `%` **词表不一致** ⇒ 评分器逐字比单位恒判不符 | A04 | 同上 | P1 |
| O-9 | 题库**无「模式相关期望」** ⇒ 增强关闭时的**正确拒答**被判 `ANSWER_REFUSED`（6 条） | A04 + A5 | A04 裁定「增强关闭模式是否计分」并写进契约 | P1 |
| O-10 | **换版定位**（旧版本失效）依赖 C 线 v2 检索的版本 + 位置锚点 | C 线 INT-02 | v2 检索就绪后按同一名册复跑 | P1 |
| O-11 | **无获准规则登记册** ⇒ 01 模式的计划差异只能记 `UNTRACEABLE`（**不判通过**） | B 线 RULE-01（B2） | B2 交获准规则清单；`generate --approved-rules` 传入 | P1 |
| O-12 | **跨组织撤权**未走真实授权面（评测身份是构造的 `CurrentUser`） | D1 | D1 交可撤权的隔离身份；A5 用同一身份复跑 | P1 |
| O-13 | **无 Milvus 真实向量召回**（本轮用确定性替身，只替换召回这一步） | B / C 线 | 三库对账后，用真实召回复跑同一名册 | P0（正式证据） |
| O-14 | **建模漏报分母**是真值集而非授权快照 ⇒ RELATION / RULE / METRIC_LINK 召回**恒为 0** | C4 + 业务建模人员 | 真值集扩为覆盖快照全部列 + 外键 + 规则 / 指标类的版本化名册 | P1 |
| O-15 | **驳回零真实证据**（两次真跑 `decided=0`） | 业务建模人员 + C4 | 对真实候选做人工处置并回填 `decided` / `adopted` | P1 |
| O-16 | **冲突场景**「并列说明不一致」断言从未成立（前序归档同样 6/6 FAIL ⇒ **既有缺口**） | A3（回答口径）+ A5（断言措辞） | 裁定「是否必须显式并列」；必须 ⇒ 交 A3；不必 ⇒ 调整断言（**先裁定，不得直接降门槛**） | P2 |
| O-17 | **B3 的 Oracle / MySQL 各 15 项待验**（PG 15 项保留） | B3 | B3 在三库齐备环境复跑 | P1 |
| O-18 | **双 registry 热更新**（发布 / 失效 / 回滚在各实例的结果）未在本包验证 | D 线 | D 线在两副本环境实测后回填 | P2 |

## 3. 复测清单（本包**已**跑）

| # | 用例 | 命令 | 退出码 | 结果 |
|---|---|---|---|---|
| R-1 | 生成层单测 | `pytest -q app/tests/unit/test_v15_int03_generation.py` | 0 | 39 passed |
| R-2 | 名册单测 | `pytest -q app/tests/unit/test_v15_int03_roster.py` | 0 | 36 passed |
| R-3 | 融合集成测试（真实 PG） | `pytest -q app/tests/integration/test_v15_int03_fusion.py` | 0 | 18 passed, 1 skipped（既有 15 + 新增 4；skipped=真实模型档未配 `V15_INT03_MODEL_*`） |
| R-4 | 四模式真实模型跑 | `run_fusion_v15 generate --sample-set all --modes 00,10,01,11` | 1 | 32 条；PASS 30 / FAIL 2（`FUSION-014` 模式 10/11，**量纲冲突**，非模型缺陷） |
| R-5 | 冲突场景 | `… --doc-scenario conflict --modes 10` | 1 | 6 数据题 FAIL（**既有缺口**）+ `FUSION-014` 口径冲突 FAIL = 7；`FUSION-013` PASS |
| R-6 | 无命中场景 | `… --doc-scenario no-hit --modes 10` | 0 | 8/8（合同题正确拒答） |
| R-7 | 撤权探针（制度 / 合同） | `run_fusion_v15 revoke` | 0 | `partial_isolation` ×2，**无泄露** |
| R-8 | 模式对照 | `run_fusion_v15 diff` | 0 | 18 SAME / 6 NA（**无假退化**） |
| R-9 | 三类退化 | `run_fusion_v15 degrade` | 0 | 72/72；原报告 digest 不变 |
| R-10 | 评分（候选集） | `p1_09_review score --allow-unapproved` | **3** | `official=false` ⇒ **不得作正式结论** |
| R-11 | 实际名册 | `run_fusion_v15 approved-roster` | **3** | 40 题；批准 0；G2 **不可签** |
| R-12 | 建模真跑 | `tools/baseline_run.py` | 0 | 18 候选 / 0 INVALID；**同一 `scopeKey`** |
| R-13 | 建模候选人工核实 | `tools/manual_review_candidates.py` | 0 | 幻觉 **0**；来源 25/25 落快照内 |
| R-14 | 增量回归（任务书 §5 指定） | `pytest -q app/tests/integration/test_v152_rule_01_ai_review.py app/tests/integration/test_v152_ont08_modeling.py app/tests/integration/test_v152_r4_batch_recovery.py` | 0 | 见 `verification.md` §5 |

## 4. 未覆盖的环境（**如实登记**）

| 项 | 状态 |
|---|---|
| 生产环境 / 远程外部模型 / 前端页面 | **不覆盖**（本包无前端改动；生产不触碰） |
| 真实 Milvus 向量召回 | **不覆盖**（替身；见 O-13） |
| 跨组织真实授权面 | **不覆盖**（见 O-12） |
| 文档**换版**定位 | **不覆盖**（依赖 C 线；见 O-10） |
| Oracle / MySQL 库 | **不覆盖**（见 O-17） |
| 双副本热更新 | **不覆盖**（见 O-18） |
| 业务批准后的 160 条正式实测 | **不覆盖**（批准为空；见 O-1） |
