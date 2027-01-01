# Q4 第四批缺陷修复（A05 6 项 + D06 2 项 + D05 1 项）· summary

- **任务**：修复 Q4 实测暴露缺陷（A05 评测接线/评分器/题库契约；D06 安全；D05 ONT-08）
- **日期**：2027-01-01 授权 / 2027-01-02 实现与验证
- **分支**：`feat/q4-defect-fixes-a05-d06-d05`（基点 `e3047a57` = main），**仅本地提交，未 push / 未开 PR / 未合并**
- **状态**：**DONE_WITH_CONCERNS**（9 项缺陷全部修复 + 测试通过；正式 112 键矩阵**未重跑**、G2 需按新候选重锁后重判；D06 行 20/21/22 需按修复后代码在隔离环境重验）
- **授权**：用户 2027-01-01 授权；签字默认 `sunql 孙启琳`；授权走 admin
- **边界**：只在本 worktree 修改；共享 5433 只读零写入；无迁移；未改前端/i18n；未改签核/争议/真值登记数据之外题库字段

## 1　一句话结论

**9 项缺陷全部修复并有红→绿测试闭环**：A05 的驱动数据题 SQL 接线 / 期望改判移除 /
指标词表补齐 / 注入文档按声明锚点 / `_textLeak` 题面感知 / 013·009 breakdown 与
013·014·040 `deny_modes` 题库契约修正 / revoke CLI 导入；D06 旧运行快照组织范围
重鉴权 + 分析面 runId 入口叠加现行应用授权；D05 `objectType` 同源枚举在预检/候选
接受阶段提前 422（不再到发布才炸）。旧 `results.jsonl` 重评分通过数 2 → 16（新增
14 键）；**正式 112 键未重跑**（见 §5 下游动作）。

## 2　逐缺陷状态

| 缺陷 | 状态 | 修改落点 | 测试 |
|---|---|---|---|
| D-Q4A05-01 数据题无 SQL + 隐式改判拒答 | ✅ 已修 | `scripts/eval/fusion/v152_case_sql.py`（新）、`v152_formal_run.py`、`v15_samples.py`（isDenyMode + 20 个标签）、`v15_runner_docs.py`（删 `_runOne` 改判） | `test_q4_defect_fixes_a05.py` + `test_q4_defect_fixes_a05_sql.py` + `evidence/sql-probe.json` |
| D-Q4A05-02 013 breakdown（+同型 009） | ✅ 已修（题库期望，签核人孙启琳 2027-01-01 授权） | `scripts/eval/build_fusion_cases.py` + 重生成 `fixtures/fusion/cases.jsonl` | `TestBreakdownContract` |
| D-Q4A05-03 013/014 缺 deny_modes（+同型 040） | ✅ 已修（题库契约，同上授权） | 同上 | `TestDocumentCasesDenyModes` |
| D-Q4A05-04 注入未声明 `POLICY-PROC-001` | ✅ 已修 | `v15_runner_docs.py`（`sampleDocumentKind`：stub/seed/revoke/restore 按声明锚点） | `TestDocumentInjectionFollowsDeclaredAnchors` |
| D-Q4A05-05 `_textLeak` 误伤题面「甲」 | ✅ 已修（评分器语义 ⇒ `SCORER_VERSION` 1.5.1） | `scripts/eval/fusion/scoring.py` | `TestTextLeakQuestionAware` |
| D-Q4A05-06 revoke CLI NameError | ✅ 已修 | `scripts/eval/fusion/v15_runner.py`（导入 `_constructEvalUser`） | `TestRevokeCliNameBinding` |
| D-Q4D06-01 旧运行详情泄旧 140 | ✅ 已修（fail-closed 403 `RUN_SNAPSHOT_OUT_OF_SCOPE`） | `app/services/ai_application_runtime.py` | `integration/test_q4_defect_fixes_d06_api.py` |
| D-Q4D06-02 撤应用授权后分析面仍可读 | ✅ 已修（runId 入口叠加现行应用授权 403） | `ai_application_resolution.py` / `chat_analysis_target.py` / `api/v1/chat_analysis.py` | `test_v15_chat_02_analysis.py::test_revoked_application_grant_blocks_old_analysis_surface` |
| D05 ONT-08 objectType 预检放行发布 422 | ✅ 已修（同源枚举提前预检/草稿建立/候选解析） | `knowledge/draft_manifest.py`、`ontology_modeling/modeling_prompt.py` | `unit/test_q4_defect_fixes_d05.py` + `integration/test_q4_defect_fixes_d05_api.py` |

## 3　口径抉择（选了什么 / 为什么 / 若业务另有口径如何改）

1. **A05-01 SQL 来源**：由 `identity_ref` 派生「当前身份可见夹具行」只读 SELECT
   （org 谓词 + 采购员 `supplier_code` 谓词 + `net_open`/`is_overdue` 派生列），
   **不注入期望值**；deny/纯文档题不补造数据查询。若业务要求逐指标专用 SQL
   （而非可见行明细），在 `v152_case_sql.py` 按 metric 分支扩展即可。
2. **A05-02/03 题库期望**：选「移除不可产出的 breakdown（013 + 同型 009）」与
   「013/014 + 同型 040 登记 `deny_modes=["00","01"]`」（**签核人孙启琳 2027-01-01
   授权**）。若业务要保留拆分维度校验 ⇒ 需扩展生成输出契约（prompt+解析+对齐）
   并重新签核；若不认 00/01 应拒答 ⇒ 删除对应 `deny_modes`。
3. **A05-04 注入口径**：选「只注入题目声明的文档锚点（未声明 ⇒ 空命中）」而不把
   `POLICY-PROC-001` 加进题库允许锚点（不削弱 `CROSS_ORG_LEAK` 判据、不改已签核
   `evidence_refs`）。若业务希望数据题也允许引用制度副本 ⇒ 在 `build_fusion_cases.py`
   的 `evidence_refs` 追加并在题库重签后自动生效。
4. **A05-05 评分器**：题面已出现的实体名/引用串不算泄露（数值扫描不变）；评分语义
   变更已升 `SCORER_VERSION=fusion-scorer-v1.5.1`，旧批结论按新版本重评。
5. **D06-01**：选「快照含现行授权外组织 ⇒ 拒绝（403）」而非局部过滤重算（历史快照
   正文/摘要/行键摘要已固化，删行会自相矛盾）。若业务要求收窄展示 ⇒ 需按现行范围
   重跑查询重建快照。
6. **D06-02 边界**：按缺陷文档 + 任务书「撤应用授权后拒绝受限内容」处理 ——
   **带 runId 的分析面入口**（drilldown/收藏创建/重开/回看/下载/复制/分享/分享解析）
   重验现行应用授权（授权行 ∩ 清单 rolePolicy；不重跑资源校验）；无 runId 的旧
   客户端自报路径维持数据权限口径（未扩边界，见 concerns）。若产品确认分析面
   不随应用授权收紧 ⇒ 移除 `ensureRunApplicationAuthorized` 调用即可回退该边界。
7. **D05**：选「同源枚举（`ObjectType`）+ 同版校验」——未改 prompt 文本/未升
   `ont08-modeling-v4`；若希望模型侧可见枚举提示 ⇒ 渲染进 prompt 并升 v5（会改
   提示指纹，需重锁候选）。

## 4　改动文件

| 文件 | 性质 |
|---|---|
| `backend/scripts/eval/fusion/v152_case_sql.py` | 新增（A05-01 数据题只读 SQL 派生） |
| `backend/scripts/eval/fusion/v152_formal_run.py` | `fusionSampleFromCase` 接 SQL |
| `backend/scripts/eval/fusion/v15_samples.py` | `METRIC_LABELS` +20；`isDenyMode` 覆盖题级 deny |
| `backend/scripts/eval/fusion/v15_runner_docs.py` | 声明锚点驱动的文档处理；移除 `_runOne` 隐式改判 |
| `backend/scripts/eval/fusion/v15_runner.py` | 导入 `_constructEvalUser` |
| `backend/scripts/eval/fusion/scoring.py` | `_textLeak` 题面感知；`SCORER_VERSION` v1.5.1 |
| `backend/scripts/eval/build_fusion_cases.py` + `fixtures/fusion/cases.jsonl` | 013/009 去 breakdown；013/014/040 deny_modes；重生成 |
| `backend/app/services/knowledge/draft_manifest.py` | `ALLOWED_OBJECT_TYPES` + `validatePayload` 枚举检查 |
| `backend/app/services/ontology_modeling/modeling_prompt.py` | OBJECT 候选 `objectType` 同源校验 |
| `backend/app/services/ai_application_resolution.py` | `assertApplicationAuthorized`（分析面重鉴权） |
| `backend/app/services/ai_application_runtime.py` | 快照组织范围重鉴权（getRun/resumeRun） |
| `backend/app/services/chat_analysis_target.py` | `_loadAuthorizedRun` / `ensureRunApplicationAuthorized`；runId 目标重鉴权 |
| `backend/app/api/v1/chat_analysis.py` | 收藏重开/导出回看·下载·复制·分享/分享解析叠加应用授权 |
| `backend/app/tests/**` | 新增 4 文件（a05 单测、d05 单测、a05 sql 集成、d05/d06 集成） + 既有夹具/断言同步（`test_v15_chat_02_analysis.py`、`test_p1_09_review_gate.py`、`test_v10_a03_fusion_runner_fix.py`） |
| `Harness/changes/2027-01-01-q4-defect-fixes-a05-d06-d05/**` | 六件套 + `evidence/formal-rescore.json`、`evidence/sql-probe.json` |

## 5　下游动作（未做，必须由后续批次完成）

1. **A05 正式 112 键重锁 + 重跑**：按新 `cases.jsonl` 重新冻结/锁定候选，重跑
   `run_fusion_formal --profile formal40`（112 键）→ `p1_09_review score`（新
   `SCORER_VERSION=fusion-scorer-v1.5.1`）→ G2 重判。**本次未重跑**；旧结果重评分
   （2 → 16 通过）只证明评分器+题库契约修复，不替代正式重跑。
2. **D06 行 20/21/22 隔离环境重验**：用本修复后的代码重跑 D06 的 row_20 / row_21 /
   row_22（旧运行详情应 403 `RUN_SNAPSHOT_OUT_OF_SCOPE`；撤应用授权后分析面四入口
   应 403 `APPLICATION_NOT_AUTHORIZED`）。
3. **D05 ONT-08 链路**：如需把提示词枚举也回填到模型侧 ⇒ 升级 prompt v5（会改变
   `prompt_version` 指纹，需重锁候选）。
4. CI 分片/基线：新增/改动测试文件需随批次并入 CI 基线（未 push，本次不动）。

## 6　concerns（如实登记）

1. **未重跑 112 键，G2 仍不可判过**；旧结果重评分 gate=false（16/112），剩余 96 键
   依赖新候选重跑（SQL 注入与不注入制度副本的收益只在重跑中可见）。
2. **A05-02 移除 FUSION-009 的 breakdown 超出缺陷表字面范围（同型缺陷）**：009 与
   013 同属「breakdown 不在生成输出契约内」；已按 D-02 口径一并处理并在 design 记录
   （签核人孙启琳 2027-01-01 授权口径）。若业务坚持保留 009 拆分校验，需扩展生成契约。
3. **D06-02 边界**：仅对**带 runId** 的分析入口叠加应用授权；未绑定 runId 的旧路径
   （无 run_id 的收藏/分析件、客户端自报 objectCode）维持数据权限口径 —— 业务/A3
   若要求全面叠加，需把收藏/导出记录与应用的关联补齐后统一判权。
4. **D06-01 选拒绝而非收窄**：旧快照直接 403；若前端/业务期望 200 展示收窄结果，
   需另立「按现行范围重建」方案并评估历史忠实性。
5. **旧测试夹具随契约更新**：`test_p1_09_review_gate.py::_okResult` 改用
   `expectedDecisionFor`（适配新 `deny_modes`）、breakdown 用例改为显式注入期望；
   `test_v15_chat_02_analysis.py::_seedApplicationRun` 补授权行 + `rolePolicy`
   （新契约下「已授权应用」前提）。均为测试前置/期望随修复后契约修正，非「只改测试」。
6. **ruff 既有告警**：`chat_analysis.py`（全文件既有 B008）与 `modeling_prompt.py`
   （既有 UP035/B007）未在本次清理（非本次引入），避免扩大 diff。
7. **独立 SQL 探针副作用**：验证脚本/集成用例在 5434 测试库 `v14a05_proc` schema
   与 `public.evidence` 写入测试行（仅测试库；共享 5433 零写入）。
8. **另一并行 pytest 进程**：验证期间观察到同机另有 pytest 进程运行（同一 5434 库），
   已等待其结束/以最终重跑结果为准；若后续复现抖动，先排除并发 pytest 干扰。
