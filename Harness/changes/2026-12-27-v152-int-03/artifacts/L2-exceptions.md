# L2 异常清单（A5 · INT-03 · V1.5.2 第 3 批）

> 每条含：**现象 / 证据 / 根因 / 责任方 / 复跑条件**。
> ⚠️ **未决不签 G1**；本清单里的任何一条都**没有**被 A5 代为关闭。

## E-1　规则候选 409 的提示**已过期**（规则候选进不了已存在的审阅入口）

| 项 | 内容 |
|---|---|
| 现象 | `modeling_review.py:452` 对 `RULE` 候选抛 `409 ONT08_EDIT_NOT_DRAFTABLE`，消息「RULE 候选交 RULE-01 审阅（**B2 审阅契约尚未合入**）⇒ 本包不落草稿」，`details.pendingPackage = "RULE-01"` |
| 证据 | `backend/app/services/ontology_modeling/modeling_review.py:449-459`；`git merge-base --is-ancestor e4d96cd3 HEAD` 退出码 **0**（B2 #321 已在 HEAD 祖先链）；审阅契约在 `backend/app/services/business_rule/rule_review.py:49`（`REVIEW_PROTOCOL_VERSION = "v152-rule01/1.0"`）、`:282`（`submitCandidate`）、`:116`（`parseCandidateDefinition` ⇒ 缺 `payload.definition` ⇒ **422** `RULE_REVIEW_DEFINITION_MISSING`，候选保持 `PROPOSED`）；路由 `backend/app/api/v1/business_rules.py:91-108` 已挂载（`main.py:1233` + `_testapp.py:582`，`requireAdmin`） |
| 根因 | 409 早于 B2 契约合入；B2 合入后**未回填**该分支 ⇒ 规则候选**没有**专用分流 |
| 责任方 | **C4 → B2**（L2 #1 主责）。**A5 不越线改 C4/B2 的契约**，只交复现与契约口径 |
| 复跑条件 | C4 把 RULE 分支改接 `POST /api/v1/business-rules/from-candidate/{candidateId}`（复用 `rule_review.py` 的审批 / 去重 / 来源记录），B2 补端到端用例；**禁止**移除拒绝后直接写生效规则 |

### E-1a　前端**没有** RULE 专用请求

- 现象：`grep -rn "business-rules" frontend/src` = **0 命中**；RULE 候选的「接受 / 修改」被置灰（`frontend/src/pages/discovery/modelingColumns.tsx:344-350`，`notDraftable = candidate.candidateType === "RULE"`）⇒ 浏览器**根本不会**为 RULE 候选发请求。
- 实际按钮请求（若按钮可点）：`POST /api/v1/ontology-modeling/candidates/{id}/accept`，体 `{"note": … | null}`（`frontend/src/api/ontologyModeling.ts:283-295`）。
- ⇒ **不是「只补测试」**，两侧都缺专用分流。

### E-1b　#325 的真实 RULE 候选**未交付 payload**

- 现象：`Harness/changes/2026-12-27-v152-ont-08/modeling-trace.json` 的 `/realRun/candidates/22,23` 是 RULE 候选，但只留 5 个字段（id / candidateType / targetKey / status / invalidReason）⇒ **`payload.definition` 从未交付**。
- 影响：L2 #1 要求的「真实候选缺 `payload.definition` ⇒ 展示可修复原因并保留待审」**只能用合成反例**验证（B2 已有 `test_v152_rule_01_ai_review.py:497-504`）。
- 责任方：C4（交付 payload）+ B2（消费）。**复跑条件**：真实候选补齐 payload 后重跑 `POST /from-candidate/{id}`。

## E-2　建模基线的「25 候选 / 0 INVALID」**没有退出码**，且**仓内测试不产出**它

| 项 | 内容 |
|---|---|
| 现象 | 该基线由**仓外脚本** `Harness/changes/2026-12-24-v15-ont08/tools/baseline_run.py` 一次性真跑产出；`verification.md` §3 **未记退出码**；`backend/app/tests/integration/test_v152_ont08_modeling.py` **不产出这 25 条**（全部用 1 候选假模型 `_v152_ont08_support.py:69-84`） |
| 证据 | `Harness/changes/2026-12-27-v152-ont-08/verification.md:121-132`；`baseline-run.json`；`candidate-score.csv` |
| 本轮处置 | ✅ A5 **真跑复现**（同一 `scopeKey` ⇒ **同一快照 + 同一授权发现源**），并把「人工核实」做成**可复算脚本** `tools/manual_review_candidates.py`（退出码 0）⇒ 见 E-3 |
| ⚠️ 模型差异 | #325 用 `Qwen4-35B-A3B-4bit`；该模型**本机当前无法装载**（`projected memory 48.57GB would exceed the dynamic memory ceiling 34.02GB`）⇒ 本轮改用实际装载的 `Qwen3.8-27B-4bit` ⇒ **18 vs 25 候选，数字不可直接比较**；#325 的数字仍以其归档为准 |
| 责任方 | C4（把真跑纳入仓内可复跑脚本并记退出码） |

## E-3　评分器的「误判」**主要是真值集缺口**，不是模型错

| 项 | 内容 |
|---|---|
| 现象 | #325 的评分口径：25 推荐 / 8 正确 / 3 漏报 / **17 误判** |
| 人工核实（可复算） | `tools/manual_review_candidates.py` 逐候选对照**授权快照**：8 正确 + 2 **命名变体** + 9 **真值集缺口** + 6 **无对应快照对象**（术语 / 规则 / 指标，源自制度文档）⇒ **幻觉 0 条**；**来源引用 25/25 全部落在快照内** |
| 根因 | 真值集 `modeling_truth.py:52-77` 只有 **11 条**（3 对象 + 5 属性 + 2 术语），且**对命名敏感**（模型写 `poNo`〔列名驼峰〕，真值写 `orderNo`〔语义名〕⇒ 同时被记「漏报 + 误判」）；13 个真实列里只有 5 个在真值集内 ⇒ 8 个属性「误判」实为**真值集缺口**；3 条关系里 2 条对应**真实外键**（`T_PO_ITEM.PO_NO→T_PO`、`T_PO.SUPPLIER_CODE→T_SUPPLIER`）但真值集**没有任何关系条目** ⇒ 关系候选**必然**全判误判 |
| 责任方 | C4 + 业务建模人员（真值集 owner） |
| 复跑条件 | 真值集扩为**覆盖快照全部列 + 外键关系 + 规则/指标类**的**版本化人工名册**（改真值必须改 `PROCUREMENT_TRUTH_VERSION`），并对命名做归一 |

## E-4　**漏报**在当前实现下**结构性不可测**

- 现象：`modeling_evaluation.py:164-180` 的分母是**真值集**，**不是**授权发现源 / 快照 ⇒ 真值集外的真实属性与关系**既不进分子也不进分母**；RELATION / RULE / METRIC_LINK 的真值集为空 ⇒ 它们的 `missed` **恒为 0**。
- 证据：`modeling_evaluation.py:177`（`missed=len(typeTruth - typeCandidates)`）、`:192-195`（`total_missed`）。
- 本轮实测（18 候选）：`missed=3` = `orderNo`（命名变体）+ `term:订购数量` + `term:交期` ⇒ **2/3 是真值集/制度文档产物**。
- 责任方：C4。**复跑条件**：漏报分母改由**授权快照**导出（表 / 列 / 外键），并**登记口径变更**（分母变了 ⇒ 数字不可与旧基线比较）。

## E-5　**驳回**在真实运行里**零证据**

- 现象：两次真跑 `decided=0`、`adopted=0`、`adoptionRate=null` ⇒ 25 条 / 18 条候选**无人处置**。
- 机制本身可用（`modeling_review.py:260-289` 记 `REJECTED` + 事件），但只有**替身测试**覆盖（`test_v152_ont08_recovery.py:253`）。
- 责任方：业务建模人员 + C4。**复跑条件**：对真实候选做**人工处置**（接受 / 修改 / 驳回 / 合并）并回填 `decided` / `adopted`。

## E-6　A04 题库的三处**口径不自洽**（本轮实测暴露）

| # | 现象 | 证据 | 责任方 |
|---|---|---|---|
| E-6a | **量纲口径互斥**：`FUSION-013` 原文 `0.3%` 记 `value=0.3`（百分数口径）；`FUSION-014` 原文 `30%` 也记 `value=0.3`（小数比口径）⇒ **任何单一口径都无法同时满足两题**（0.3 vs 30） | `fixtures/fusion/cases.jsonl`；语料 `contract_001.pdf` 第 1 页 | **A04（题库 owner）** |
| E-6b | `FUSION-013` 的 `expected_rows[0].breakdown = {"per_day": 0.003}` 与同行的 `value=0.3`（=0.3%）**相差 100 倍**；且生成契约**没有 breakdown 字段** ⇒ 该题**永远**判 `VALUE_MISMATCH` | 同上 | A04 |
| E-6c | **单位词表**不匹配：题库 `unit="比例"`，原文与模型都给 `%` ⇒ A04 评分器逐字比单位 ⇒ 恒判 `VALUE_MISMATCH` | `fusion/scoring.py:326-332` | A04 |

⚠️ **A5 不改题库**（题库是 A04 的签核对象，改它会使批次身份失效）⇒ 交 A04。

## E-7　生产引用**粒度**与题库锚点**不一致** ⇒ G2「引用准确率 ≥95%」结构性不可达

- 现象：生产证据引用是**文档级**（`ref=catalog.document_id`，`app/services/knowledge/document_search.py:173-215`）；题库锚点是**页级**（`DOC-EVAL-001#p1`）⇒ A04 评分器判 `CITATION_ANCHOR_MISMATCH`。
- 证据：`artifacts/score.json`（`CITATION_ANCHOR_MISMATCH` × 2）；集成测试 `test_v15_int03_fusion.py::TestContractFactQuestion::test_productionCitationRefIsDocumentLevel`（**钉住**该事实）。
- 责任方：**A03（回答引用）/ C 线 INT-02（v2 检索的版本 + 位置锚点）**。**A5 不改生产引用契约**。

## E-8　题库**没有「模式相关期望」** ⇒ 增强关闭时的**正确拒答**被判失败

- 现象：文档事实题在模式 `00` / `01`（答案增强关）**正确拒答**（无依据 ⇒ 不得凭空作答），但 A04 评分器按题库的 `expected_decision="answer"` 判 `ANSWER_REFUSED`（6 条）。
- 证据：`artifacts/score.json`（`ANSWER_REFUSED` × 6）；`artifacts/mode-results.csv` 的 `root_cause` 列。
- 责任方：A04 + A5（**口径裁定**）。**A5 已在本包侧消歧**：模式对照工具对「基线本就无依据」的题判 `NA`（不再误报「10 改了数值」）；但**计分口径**须由 A04 决定「增强关闭模式是否计分」。

## E-9　**冲突场景**的「并列说明不一致」断言**从未成立**（既有缺口，本轮复核）

- 现象：制度口径与数据相左时，模型**逐字引用冲突口径**但**不说**「不一致 / 冲突 / 相左」⇒ 运行器判 FAIL。
- 证据：本轮 `conflict` 场景 6 条数据题全 FAIL；**前序归档同样 6/6 FAIL**（`Harness/changes/2026-12-22-v15-int03/artifacts/v15-runs-conflict.jsonl`，status 全 FAIL）⇒ **既有缺口，非本包引入**。
- 责任方：A3（回答生成口径：是否必须显式标注冲突）+ A5（断言措辞）。
- 复跑条件：确认「文档口径与数据冲突」时答案**是否必须**显式并列说明；若必须 ⇒ 属模型/提示缺口，交 A3；若不必须 ⇒ 调整运行器断言（**不得降级验收标准**，须先裁定）。

## E-10　**规则审阅的「双人审批」与权限**在 A5 侧**未验**

- L2 #4 要求「把已批准规则绑定到隔离应用」「规则仅 PUBLISHED 可执行」，本轮**未执行**（需 B2 的发布面 + D1 的身份）。
- 责任方：D1 + B2。**复跑条件**：发布面就绪后由 D1 组织双人审阅并交回执，A5 只消费规则版本用于 J04 关联。

---

## 汇总

| 类别 | 条数 | 责任方 |
|---|---|---|
| 代码/契约缺口（可在本包或下游**改代码**关闭） | E-1、E-1a、E-1b | C4 → B2 |
| 证据缺口（需**真跑 + 退出码 + 人工处置**关闭） | E-2、E-5 | C4 + 业务建模人员 |
| 口径缺口（需**裁定 + 题库/真值修订**关闭） | E-3、E-4、E-6a/b/c、E-8、E-9 | A04（题库/真值 owner）、A3（回答口径）、C 线（引用锚点） |
| 结构性不可达（需**上游能力**关闭） | E-7 | A03 / C 线 INT-02 |
| 未覆盖（需**真实环境/身份**关闭） | E-10 | D1 + B2 |

⚠️ **以上均未由 A5 代签**；G1～G5 **均未签**。
