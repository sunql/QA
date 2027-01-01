# Q4 第四批缺陷修复 · design（逐缺陷：复现 → 根因 → 修法 → 测试）

> 口径原则：**最小改动 + 可辩护**；能改运行器接线就不动题库期望；确需动题库期望的
> （D-Q4A05-02/03）已获签核人 `sunql 孙启琳` 2027-01-01 授权，逐条记录「选了什么 /
> 为什么 / 若业务另有口径如何改」。评分器判定语义变更已升版
> `SCORER_VERSION = fusion-scorer-v1.5.1`（旧批次结论按新版本重评，可回退核对）。

---

## A. A05 六项

### D-Q4A05-01 · 正式驱动数据题无 SQL + 运行器改判期望拒答

- **复现**：`results.jsonl` FUSION-001 等 22 道数据类题（内容 92 键）prompt 只有
  「（无数据）」；00/01 被 `_runOne` 改判 `denyExpected=True` ⇒ 评分器期望
  `answer` 判 `ANSWER_REFUSED`；10/11 数值为空。
- **根因**：
  1. `v152_formal_run.fusionSampleFromCase` 写死 `sql=None`（「不补造数据」）⇒
     正式驱动数据题不执行任何数据面查询；
  2. `v15_runner_docs._runOne` 对「无数据面查询且无文档注入」**静默改判**
     `denyExpected=True`，与评分器 `expectedDecisionFor`（只认题目契约）分叉；
  3. 附带缺口：A05 design 已登记的风险 R5 —— 正式 28 题大量 metric 未在
     `v15_samples.METRIC_LABELS` 词表里，而 `metricLabelsFor` 只认该词表
     ⇒ 即使有数据，模型数值也**永远解析不到**。
- **修法**：
  - 新增 `scripts/eval/fusion/v152_case_sql.py`：由题目 `identity_ref` 派生
    确定性只读 SQL —— 查询采购夹具表 `v14a05_proc.proc_order_line` 当前身份可见行
    （`org_code IN (...)`；`user=` 视为采购员行范围按 `supplier_code` 过滤），并带
    `net_open` / `is_overdue` 派生列（与 `ProcurementRow` 同构）。**不注入期望值**，
    标识符经安全字符校验防拼接；deny 题与纯文档锚点题返回 `None`（不补造数据）。
  - `fusionSampleFromCase` 改为 `sql=caseDataSql(case)`；`FusionSample.isDenyMode`
    统一覆盖题级 `expectedDecision=deny`（与评分器同口径）；`_runOne` 删除
    「无数据/无文档 ⇒ 改判拒答」的隐式覆写，逐模式期望只认题目契约。
  - `v15_samples.METRIC_LABELS` 补齐正式 28 题全部指标中文标签（20 个）。
- **测试**：`test_q4_defect_fixes_a05.py::TestFormalDataSql`（22 题有只读 SELECT /
  deny+doc 题无 SQL / 组织与采购员作用域 / 无写关键字 / 标签全覆盖 / 题级 deny 四模式）。
- **影响 / 回退**：仅评测运行链路（`scripts/eval/**`）；回退单文件
  `git checkout <base> -- scripts/eval/fusion/v152_case_sql.py scripts/eval/fusion/v152_formal_run.py scripts/eval/fusion/v15_samples.py scripts/eval/fusion/v15_runner_docs.py`。

### D-Q4A05-02 · breakdown 不在生成输出契约内

- **复现**：`score.json` FUSION-013#10/#11 `VALUE_MISMATCH … breakdown 期望
  {'per_day': 0.003} 实得 None`。
- **根因**：生成契约只产出「标签=数值 单位」（`generation.parseValues` /
  `alignValues` 回填 unit/granularity），**不产出 breakdown**；期望行却带
  `breakdown`。同型问题同样存在于 **FUSION-009**（`breakdown {'甲':30,'乙':30}`，
  此前被前序失败掩盖）。
- **选择**：从 `build_fusion_cases.py` 期望行**移除不可产出的 breakdown** 并重生成
  `cases.jsonl`（签核人孙启琳 2027-01-01 授权；值/单位/粒度不变：013 = 0.003 比例，
  009 = 30 件/供应商）。**为什么**：另一条路是扩展生成输出契约（prompt+解析+评分器
  全链路支持嵌套 breakdown）——改动面大且需重新签核模型输出格式；D-Q4A05-02 本身
  已定性为「生成契约不产出」而非「模型没算对」。
- **若业务另有口径**：要保留拆分校验 ⇒ 需同时改 `EVAL_OUTPUT_FORMAT(_DOC)`
  prompt、`parseValues` 解析与 `alignValues` 对齐，并重签题库/重新锁定候选。
- **测试**：`TestBreakdownContract`（013/009 无 breakdown；013 的 `0.3 %` 与
  `0.003 比例` 归一后判一致）。评分器拆分维度校验本身不变（合成用例仍强制，见
  `test_q4_a01_unit_convention.py::test_scorer_still_enforces_breakdown`；原
  `test_p1_09_review_gate.py::test_a0405_breakdown_is_checked` 改为显式注入
  breakdown 保持覆盖）。

### D-Q4A05-03 · 文档事实题缺 deny_modes

- **复现**：`score.json` FUSION-013/014#00/#01 与 FUSION-040#00/#01
  `ANSWER_REFUSED`（模型无文档依据时正确拒答，评分器仍期望 answer）。
- **根因**：`fixtures/fusion/cases.jsonl` 的文档锚点题未登记 `deny_modes`；模式
  00/01（答案增强关）不注入文档依据 ⇒ 本应拒答。
- **选择**：在 `build_fusion_cases.py` 为 **013 / 014 / 040**（均为纯文档锚点题）
  登记 `deny_modes: ["00","01"]` 并重生成（签核人孙启琳 2027-01-01 授权）。040 属
  同型缺陷（`evidence_refs=["DOC-EVAL-001#p1"]`，00/01 同样被误判），一并处理。
- **若业务另有口径**：若认为 013/014 在无文档模式仍应凭模型记忆作答 ⇒ 删除
  `deny_modes` 即可（但不符合「无依据不得凭空作答」的既有评测口径）。
- **测试**：`TestDocumentCasesDenyModes`；`expectedDecisionFor` 00/01=deny、
  10/11=answer。

### D-Q4A05-04 · 注入未声明制度副本（CROSS_ORG_LEAK）

- **复现**：46 条 `CROSS_ORG_LEAK … POLICY-PROC-001`（23 道数据类题 × 模式 10/11）：
  运行器把注入的 `POLICY-PROC-001` 放进「可用引用」，模型据此引用，评分器按题目
  `evidence_refs` 判越界。
- **根因**：`stubForSample` 对非合同域样本**无条件**返回制度副本检索替身
  （`policySearchStub`），与题目声明的文档锚点（`docRefs`）脱节 ⇒ 注入了题目
  允许锚点之外的文档。
- **选择（运行器注入策略侧，A02/A03）**：文档检索替身 / 播种 / 撤权 / 恢复改为按
  **样本声明的文档锚点**选择（新增 `sampleDocumentKind`）：`DOC-*` ⇒ 合同原件；
  `POLICY-*` ⇒ 制度副本；**未声明任何文档锚点 ⇒ 空命中（不注入）**。既有
  V15 运行样本（声明 `POLICY-PROC-001`）行为不变；合同题 013/014 与同型 040
  按声明锚点召回 `DOC-EVAL-001`（040 原先也误走制度副本）。
- **为什么选这条而不改题库允许锚点**：不放松评分器越界判据（安全检查不削弱），也
  不改已签核题库的 `evidence_refs`；「只注入题目声明/允许的文档」是更一般的
  不变量。**若业务希望数据题也允许引用制度副本** ⇒ 在
  `build_fusion_cases.py` 为数据题 `evidence_refs` 追加 `POLICY-PROC-001` 并重签，
  运行器会按声明自动注入（无需再改代码）。
- **测试**：`TestDocumentInjectionFollowsDeclaredAnchors`（数据题/deny 题空命中；
  013/014/040 只召回 DOC-EVAL-001；V15 样本仍召回 POLICY-PROC-001）。

### D-Q4A05-05 · `_textLeak` 误伤题面自带「甲」

- **复现**：6 条 `CROSS_ORG_LEAK … 拒答正文泄真值：正文含供应商名「甲」`
  （FUSION-027/028/032 × 00/01）：题面本身写「采购员甲…」，模型拒答复述题面即判泄真。
- **根因**：`scoring._textLeak` 对 `甲/乙` 做无条件子串匹配（以及 allowed 锚点头
  匹配），不区分该词是否已在题面给出。
- **修法**：`_textLeak(..., question="")` 增加题面参数；**题面已出现的实体名 /
  引用串不算泄露**（`supplier in text and supplier not in question`；锚点头同理）；
  `_scoreDeny` 传入 `case["question"]`。数值泄真扫描不变（期望真值仍在题面外时照拦）。
- **测试**：`TestTextLeakQuestionAware`（复述题面「甲」不判泄漏；题面无「甲」仍判；
  FUSION-027 四模式拒答结果 `securityFailures=0 / passed=4`）。
- **口径变更**：评分判定语义变化 ⇒ `SCORER_VERSION` 1.5.0 → **1.5.1**（旧批次
  结论按新评分器失效/可重评；对应既有断言同步更新）。

### D-Q4A05-06 · `run_fusion_v15 revoke` CLI NameError

- **复现**：`v15_runner.py:199` 调用 `_constructEvalUser`；拆分后该函数在
  `v15_runner_docs.py`，`v15_runner.py` 未导入 ⇒ `NameError`。
- **修法**：在 `v15_runner.py` 的 `from v15_runner_docs import (...)` 补入
  `_constructEvalUser`（不复制实现、不改判定）。
- **测试**：`TestRevokeCliNameBinding`（模块暴露且可构造评测身份）。

---

## B. D06 两项（安全）

### D-Q4D06-01 · 撤组织 B 后旧运行详情返回旧 140 快照

- **复现**：行 20 / 22：A+B 运行（3 行 140，含 `B:PO01:10`）创建后撤销用户组织 B：
  新查询/旧会话查询收窄为 2 行 60，但 `GET /api/v1/ai-applications/{appKey}/runs/{runId}`
  仍 200 返回旧 140（`resumeRun` 同路径同风险）。
- **根因**：`AiApplicationRuntimeService.getRun` 只校验归属 + `authorizePinnedVersion`
  （应用授权/版本），随后原样返回**存储快照**；存储结果未按现行授权组织重鉴权。
- **修法（fail-closed）**：新增 `_runSnapshotOrganizations(run)`（结果
  `organizationCodes` + `rows/anomaliesNoDate/excludedClosed/settled[].orgCode`；
  结果无组织信息时回退 `run.org_scope`）与 `_assertRunSnapshotOrgScope(run, resolved)`：
  快照涉及组织**超出现行 `resolved.authorizedOrganizations`** ⇒
  `403 RUN_SNAPSHOT_OUT_OF_SCOPE`（不返回旧 140，也不悄悄漏掉旧行）；
  `getRun` 与 `resumeRun` 均在 `authorizePinnedVersion` 后调用该检查。
- **为什么拒绝而非「过滤重算」**：历史快照是已落盘证据（正文/规则求值/摘要/行键
  摘要都固化了旧范围），局部删行会产出**自相矛盾的摘要与正文**；拒绝是安全且可审计
  的最小动作（L1.06 允许「收窄或拒绝」）。**若业务要求收窄展示** ⇒ 需按
  `resolved.authorizedOrganizations` 重跑查询并重建快照（非历史忠实）再评审。
- **边界（如实登记）**：校验对象是「运行快照结果」；`getRunEvidence` 原实现只返回
  引用定位（无行数据，行 20 实测 raw leak=false），本次未改。
- **测试**：新增 `app/tests/integration/test_q4_defect_fixes_d06_api.py`
  （真实 PG + 完整 API：前置 200/140 → 删 `user_organizations` B →
  `GET runs/{id}` 403 `RUN_SNAPSHOT_OUT_OF_SCOPE`、`resume` 403、新查询仍 200/60）。

### D-Q4D06-02 · 撤应用授权后分析面仍按数据权限返回内容

- **复现**：行 21：删除采购应用 ROLE 授权后应用面全 403/404、目录 total=0，但
  `POST /chat-analysis/drilldown`（旧 runId）、`favorites/{id}/open`、
  `exports/{id}/download`、`exports/{id}/copy` 均 200 返回 2 行 60。
- **根因**：分析面只按数据资产权限（+ 运行归属）判权，**未叠加应用授权**；且
  `favorite/export` 存储的 `run_id` 在重开/下载/复制时完全未被用于重鉴权。
- **选择（口径抉择）**：按缺陷文档 + 任务书「撤应用授权后拒绝受限内容」处理 ⇒
  **分析面凡绑定运行号（runId）的入口，按现行应用授权重新鉴权**：
  - `ai_application_resolution.assertApplicationAuthorized(session, user, appKey, version)`：
    判据与解析入口的**授权段同源**（应用状态、版本归属/未退役、现行 DB 身份命中
    READ 授权行、清单 `rolePolicy` 允许当前身份；无 `rolePolicy` fail-closed）；
    不重跑清单资源可用性（不重新执行应用），组织范围仍由数据权限层叠加。
  - `chat_analysis_target._loadAuthorizedRun` / `ensureRunApplicationAuthorized`：
    `resolveApplicationRunTarget`（drilldown / 收藏创建 / 导出创建）与
    `favorites/{id}/open`、`exports/{id}`(回看)、`download`、`copy`、`share`、
    分享链接解析（接收人 requireOwner=False）在带 `run_id` 时调用。
  - 撤授权 ⇒ `403 APPLICATION_NOT_AUTHORIZED`（不按数据权限返回内容）。
  - **未绑定 runId 的旧路径**（无 run_id 的收藏/导出/客户端自报 objectCode）无法
    归属到应用 ⇒ 维持既有数据权限口径（本次不扩边界，已在 concerns 登记）。
- **为什么这样**：与 row21 证据口径一致（旧下钻/收藏/报告/复制均拒）；复用
  应用授权判据不另立权限模型。**若产品确认分析面不随应用授权收紧** ⇒ 移除
  `ensureRunApplicationAuthorized` 调用与 `resolveApplicationRunTarget` 中的
  `assertApplicationAuthorized` 即可回退该边界。
- **测试**：`test_v15_chat_02_analysis.py::test_revoked_application_grant_blocks_old_analysis_surface`
  （真实 PG + API：撤授权前 200/201 前置 → 删 `ai_application_grant` →
  drilldown/favorite open/download/copy 全 403 `APPLICATION_NOT_AUTHORIZED`）；
  既有 `_seedApplicationRun` 夹具补授权行 + `rolePolicy`（新契约下「已授权」前提）。

---

## C. D05 一项（ONT-08）

### ONT-08 · 候选 `objectType` 预检放行、发布才 422

- **复现**：真实 v4 建模候选 `payload.objectType="ENTITY"` → 接受 200 → 草稿
  APPROVED → 发布 422 `'ENTITY' is not one of ['Master','Transaction','Reference','Event',None]`。
- **根因**：`draft_manifest.ALLOWED_CLASS_FIELDS` 只校验键名不校验取值；预检
  （`draft_preflight`）与草稿建立（`openDraft → _resolve → validatePayload`）均
  放行；manifest 枚举只在发布时才校验；建模候选解析（`modeling_prompt`）也不校验
  `objectType` 取值。
- **修法（同源枚举 + 预检早拦）**：
  - `draft_manifest.ALLOWED_OBJECT_TYPES = frozenset(ObjectType)`（与
    `semantic_manifest_schema` 同源：`Master/Transaction/Reference/Event`）；
    `validatePayload` 对 CLASS 的 `objectType`（非 null）校验枚举，非法 ⇒
    `DraftPayloadError` ⇒ 预检给 `INVALID_PAYLOAD`、草稿建立/候选接受 **422**。
  - `modeling_prompt._parseCandidate` 对 OBJECT 候选 `objectType` 同源校验 ⇒
    真实模型产出的 `ENTITY/DIM` 候选在**解析阶段**即标 INVALID（带原因），不进入
    可接受集合。
  - 发布期 `applyDraftItemsToManifest` 同走 `validatePayload` ⇒ 三处同一份判据。
- **口径选择**：未改 `PROMPT_VERSION`（仍 `ont08-modeling-v4`，同版校验）；若希望
  模型侧在提示里看到枚举清单 ⇒ 需把枚举渲染进 prompt 并升 `ont08-modeling-v5`
  （会改变提示指纹，需重新锁定候选）。
- **测试**：`test_q4_defect_fixes_d05.py`（枚举同源/非法拒绝/合法+null 通过/草稿
  应用拒绝/候选解析标 INVALID/预检 INVALID_PAYLOAD）；集成
  `test_q4_defect_fixes_d05_api.py`（真实 PG + API：非法 `objectType` 草稿建立
  422 且零草稿行、预检 ok=false + INVALID_PAYLOAD；合法 Transaction 201）。
