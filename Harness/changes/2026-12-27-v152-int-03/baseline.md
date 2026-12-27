# INT-03 · V1.5.2 A5 差异表（基线 / T01）

> **本轮增量**：QA-System V1.5.2 第 3 批 · A 线 · A5（INT-03 融合评测与退化裁决）
> **分支**：`feat/v152-a5` ← `e3729816`（= origin/main，含第 1、2 批全部 16 包合并）
> **执行日期**：2026-12-27
> **任务书**：[A5_INT-03_融合评测与退化裁决.md](https://github.com/sunql/QA/blob/main/docs/1220/QA_Harness_V1.5.2_Batch3/A_AI与问答/A5_INT-03_融合评测与退化裁决.md)

## 1. 实际环境（先登记，后判定）

| 项 | 值 | 依据 |
|---|---|---|
| HEAD | `e3729816`（V1.5.2 第二批 9 包合并后的 CI 基线重算） | `git rev-parse HEAD` |
| 分支 | `feat/v152-a5`（**未 rebase / 未 merge / 未 push**） | `git status --short --branch` |
| 迁移头 | **0233**（V1.5.2 INT-02 语义关系草稿类型 + 批次撤销 + 投影源摘要） | `alembic heads` |
| 测试库 | `qa_metadata_test_v152_a5` @ `localhost:5434`（**专用可销毁**；`TEST_DATABASE_URL` 显式导出） | `verification.md` §1 |
| 副库（建模真跑） | `qa_metadata_test_v152_a5_ont08` @ `localhost:5434`（建模基线脚本会**停用**库内其它 LlmConfig ⇒ 必须与融合库分开） | `verification.md` §1 |
| 真实模型 | 本地 `Qwen3.8-27B-4bit` @ `http://127.0.0.1:8888/v1`（**回环 ⇒ 内部模型 ⇒ 数据不出内网**） | `llm_config` 行 + `/v1/chat/completions` 回显 |
| ⚠️ 模型身份自证 | `POST /v1/chat/completions` 响应 `model` 字段回显 `Qwen3.8-27B-4bit` ⇒ **实际服务的模型与登记一致** | `verification.md` §1.3 |
| 受控名单 | `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS = Qwen3.8-27B-4bit,deepseek-chat` | SQL 播种 |
| 业务时点 | 2026-12-14（工厂当地日） | 题库 `as_of` |
| 角色 | `role=purchaser;org=A`（评测身份，只读；**不借用管理员**） | `v15_runner_docs._evalUser` |
| Milvus / Neo4j | **未使用**（召回由确定性替身替代 ⇒ 见 §3 边界登记） | `design.md` §3 |
| 新增迁移 | **无**（本包不需要） | `git status` |

## 2. 复用行（**已满足且证据有效 ⇒ 直接引用**）

| 行 | 复用内容 | 证据路径 | 本轮是否回归 |
|---|---|---|---|
| 四模式执行器 | `fusion/v15_runner.py`（`generate` / `revoke`） | `Harness/changes/2026-12-22-v15-int03/verification.md` §3 | ✅ 受影响（新增样本集）⇒ 已回归 |
| 四模式↔开关映射 | `fusion/mode_flags.py`（`CHAT_DOC_CONTEXT` / `_SQL` / `_UNIFIED`） | 同上 | ✅ 已回归 |
| A04 评分器（负例原因码） | `fusion/scoring.py`（`CITATION_ANCHOR_MISMATCH` 等） | `Harness/changes/2026-12-16-v13-a04-p1-09/` | ✅ 未改 ⇒ 直接引用 |
| 名册预检与缺件码 | `fusion/approval.py`（`NO_BUSINESS_APPROVAL` / `TRUTH_*` / `ANCHOR_NOT_VERIFIABLE` …） | 同上 | ✅ 未改 ⇒ 直接引用 |
| 12 项口径争议登记册 | `fusion/disputes.py`（Q1～Q12，**只登记不裁定**） | `Harness/changes/2026-12-15-p1-09-batch1/approval-dossier.md` §5 | ✅ 未改 ⇒ 直接引用 |
| 证据来源登记册 | `fusion/sources.py`（`anchorVerifiable` / `truthPending`） | 同上 | ✅ 未改 ⇒ 直接引用 |
| 真值状态登记册 | `fusion/truth_status.py`（占位 / 复用待确认 / 口径待确认） | 同上 §6.5 | ✅ 未改 ⇒ 直接引用 |
| 采购夹具 D1～D7 | `fusion/procurement_fixture.py` + `procurement_db_fixture.py`（真实 PG 只读链路） | `Harness/changes/2026-12-22-v15-int03/verification.md` §2 | ✅ 已回归 |
| 制度原件可撤销夹具 | `fusion/policy_fixture.py`（`document_catalog.ai_context_enabled` = 生产撤权落点） | 同上 §4 | ✅ 已回归 |
| 三类退化判定 | `fusion/degradation.py` | 同上 §2 C06 | ✅ 已回归 |
| 去重 / 重试语义 | `fusion/dedupe.py` | 同上 §2 C05 | ✅ 已回归 |
| 生产接缝 | `chat_document_context.buildDocumentContextResult` / `answerPromptSection`；`llm/factory.createClient`；`model_gateway/sensitivity` | 生产代码 | ✅ 未改 |
| 编排真跑脚本 | `Harness/changes/2026-12-24-v15-ont08/tools/baseline_run.py` | #325 归档 | ✅ 本轮复跑（换模型，见 §4） |

## 3. 差异表（T01 逐行：**已满足 / 缺能力 / 缺证据 / 被阻塞**）

| # | 项 | 处置 | 差异 | 责任人 | 本轮处置 |
|---|---|---|---|---|---|
| Δ1 | **批准数** | 缺证据 | 归档记「批准 0」，但**没有逐题重算**；「0」是**现状**而非过期数字 | 业务负责人（签核）/ 采购业务负责人 | ✅ 本轮按当前主线**逐题重算**并出 `approved-roster.csv`（批准仍为 0，附缺件码与责任人） |
| Δ2 | 采购条款 8 题的可答性 | 缺能力 | 前序把 8 题**整体**记为「不可答」；实际 **013/014 的锚点可核**（`DOC-EVAL-001#p1`），015～020 锚点**不可核** | 法务 / 合同负责人（争议 Q9） | ✅ 本轮**分档**（实测见 `approved-roster.csv` 的 `answerability` 列） |
| Δ3 | 条款题的**数值来源** | 缺能力 | 题库 `expected_rows` 的量纲口径**互不自洽**：013 记 `0.3`（原文 0.3% ⇒ 百分数口径），014 记 `0.3`（原文 30% ⇒ 小数比口径）⇒ **任何单一口径都无法同时满足两题** | A04（题库 owner） | ✅ 已实测暴露（见 `verification.md` §4 缺口 G-2）⇒ 登记为**题库缺陷**，本包**不改题库** |
| Δ4 | 013 的 `breakdown` | 缺能力 | `expected_rows[0].breakdown = {"per_day": 0.003}`，但生成契约**没有 breakdown 字段** ⇒ 该题**永远**判 `VALUE_MISMATCH` | A04（题库 owner） | ✅ 已登记（缺口 G-3） |
| Δ5 | 引用锚点粒度 | 缺能力 | 生产证据引用是**文档级**（`ref=catalog.document_id`），题库锚点是**页级**（`DOC-EVAL-001#p1`）⇒ A04 评分器判 `CITATION_ANCHOR_MISMATCH` ⇒ G2「引用准确率 ≥95%」在这 8 题上**结构性不可达** | A03（回答引用）/ C 线 INT-02（v2 检索的版本+位置锚点） | ✅ 已用集成测试**钉住**该粒度事实（`test_productionCitationRefIsDocumentLevel`）并登记 |
| Δ6 | 文档事实题的输出契约 | 缺能力 | 生成层输出格式契约写死「数值必须与查询结果一致、不得用文档改写数值」⇒ **无数值查询的文档题恒抽不出数值** ⇒ 评分器恒判「缺指标」 | A5（本包） | ✅ **最小修复**：`AnswerRequest.sourceKind` + `EVAL_OUTPUT_FORMAT_DOC`（数据题格式**逐字不变**） |
| Δ7 | 「没有引用」被当成引用编号 | 缺能力 | 模型在引用段写「（无）」「（无可用引用）」时，旧解析把它当**引用编号** ⇒ 误报**越权引用**（CROSS_ORG_LEAK）⇒ 假红 | A5（本包） | ✅ 已修（占位 + 含中文 token 不算引用；**非法 ASCII 引用仍被解析** ⇒ 安全检查未削弱） |
| Δ8 | 合同事实题的**召回链路** | 缺能力 | 仓内**没有**合同事实题的运行样本 ⇒ `run_fusion_v15 generate` 跑不到 `FUSION-013/014` | A5（本包） | ✅ 新增 `fusion/contract_fixture.py` + `fusion/v152_contract_samples.py` + `--sample-set contract\|all` |
| Δ9 | 名册**去重** | 缺能力 | 无「业务真值/审批人/时间/题目版本/原件定位」五要素去重键 ⇒ 重复题不可识别 | A5（本包，L2 #3 要求） | ✅ 新增 `rosterDedupKey` + `dedup_key` / `duplicate_of` 列 |
| Δ10 | 真实运行的**可追溯字段** | 缺能力 | 主记录无**提示版本**、无**召回结果**（只记模型引用）、无**行键/原件定位**、无**规则命中原因** | A5（本包，L2 #3 要求） | ✅ 主记录增补 6 个字段（`prompt_version` / `retrieval_refs` / `row_keys` / `original_locator` / `source_kind` / `rule_trace`） |
| Δ11 | 建模候选的「25 个无 INVALID」 | 缺证据 | 该基线由**仓外脚本**产出，**无退出码**；且仓内测试**不产出**这 25 条（全部用 1 候选假模型） | C4（#325 owner） | ✅ 本轮**真跑复现**（换模型，见 §4）并**人工核实**五要素（见 `verification.md` §5） |
| Δ12 | 建模候选的**漏报**分母 | 缺能力 | 漏报分母是**真值集**（11 条）而非**授权发现源** ⇒ RELATION/RULE/METRIC_LINK 的召回**恒为 0** | C4（#325 owner）/ 业务建模人员 | ✅ 登记为**能力缺口**（不做「已核实」结论） |
| Δ13 | 规则候选分流 | 缺能力 | `modeling_review.py:452` 的 409「B2 审阅契约尚未合入」**已过期**（B2 #321 已合入）⇒ 规则候选**无法进入**已存在的 `POST /api/v1/business-rules/from-candidate/{id}` | C4 → B2（L2 #1 主责） | ✅ A5 **核对并登记**（见 `verification.md` §5 L2.01/L2.02）；**A5 不越线改 C4/B2 的契约** |

## 4. ⚠️ 边界登记（**本轮做了什么 / 没做什么**）

| 项 | 本轮 | 理由 |
|---|---|---|
| 向量召回 | **用确定性替身**（只替换召回这一步；目录闸 / 密级闸 / 证据装配 / prompt 注入 / 生成**全是生产码**） | Milvus 属 B/C 线范围；前序同口径。⇒ **本轮结果属「候选预跑」，不得作正式证据** |
| 业务批准 | **不代签** | 仓库内 40 题全部 `review_status=candidate`、无 `reviewer_ref` |
| 口径争议 | **只登记，不裁定** | 12 项争议的责任人见 `roster-disputes.csv` |
| 题库 | **不改** | 题库是 A04 的签核对象，改它会使批次身份失效 ⇒ 缺陷交 A04 |
| 生产 | **不触碰** | 未改 `.env`、未部署、未放行流量、未执行采购写链；业务查询只读 SELECT |
| G1～G5 | **不代签** | 批准数为 0 ⇒ G2 分母为空 |

## 5. 建模真跑的模型差异（**必须如实登记**）

#325 的建模基线用 `Qwen4-35B-A3B-4bit`；本机该模型**当前无法装载**：

```
Cannot load Qwen4-35B-A3B-4bit: projected memory 48.57GB would exceed
the dynamic memory ceiling 34.02GB (current: 17.13GB, model: 31.44GB)
```

⇒ 本轮建模真跑改用**同一台机器上实际装载的** `Qwen3.8-27B-4bit`
⇒ **数字与 #325 的 25 候选基线不可直接比较**；#325 的数字仍以其归档为准，
本轮数字**另立目录**（`artifacts/ont08/`）。

## 6. 新增测试文件清单（⇒ 交 B5 重算 CI 基线）

| 文件 | 类型 | 状态 |
|---|---|---|
| （无新增文件） | — | ✅ 本包**只改既有测试文件**：`app/tests/unit/test_v15_int03_generation.py`、`app/tests/unit/test_v15_int03_roster.py`、`app/tests/integration/test_v15_int03_fusion.py` ⇒ **不新增 integration 文件 ⇒ CI 分片不变** |

⚠️ 仍需 B5 复核：**既有文件的新增节点**会改变基线节点计数（本包新增
unit 用例 35 条（generation +18 / roster +17）、integration 用例 4 条；共 39 条）。
