# Q4 第四批缺陷修复 · tasks

| # | 任务 | 状态 | 证据 |
|---|---|---|---|
| T1 | 读缺陷原文 + 复现证据（A05 defects.md / score.json / results.jsonl；D06 defects-d06.md / row_20/21/22；D05 ONT-08） | ✅ | baseline.md |
| T2 | **D-Q4A05-01** 先写红测（数据题无 SQL / 无标签 / 题级 deny 未覆盖）→ 新增 `v152_case_sql.py` + 派生 SQL + 删除 `_runOne` 隐式改判 + 补 20 个 METRIC_LABELS | ✅ 已修 | `test_q4_defect_fixes_a05.py::TestFormalDataSql`（18 passed）；独立 SQL 探针：001 6 行/逾期 2 行 60 件、003 7 行/3 行 140 件、012 2 行/1 行 30 件 |
| T3 | **D-Q4A05-02** 移除 FUSION-013（同型 009）不可产出的 `breakdown` 期望 + 重生成 fixtures（签核人孙启琳 2027-01-01 授权） | ✅ 已修 | `TestBreakdownContract`；`build_fusion_cases` 重生成（40/300/160） |
| T4 | **D-Q4A05-03** 为 013/014/040 登记 `deny_modes=["00","01"]` + 重生成 | ✅ 已修 | `TestDocumentCasesDenyModes` |
| T5 | **D-Q4A05-04** 文档检索/播种/撤权按**声明锚点**选择（未声明 ⇒ 空命中；040 合同锚点走合同原件） | ✅ 已修 | `TestDocumentInjectionFollowsDeclaredAnchors` |
| T6 | **D-Q4A05-05** `_textLeak` 题面感知（题面自带「甲」/引用串不判泄露）+ `SCORER_VERSION` 升 v1.5.1 | ✅ 已修 | `TestTextLeakQuestionAware`；既有 `test_v10_a03_fusion_runner_fix` 版本断言更新 |
| T7 | **D-Q4A05-06** `v15_runner` 导入 `_constructEvalUser` | ✅ 已修 | `TestRevokeCliNameBinding` |
| T8 | A05 旧 `results.jsonl` 重评分（展示评分器+题库契约修复效果） | ✅ | `evidence/formal-rescore.json`：通过 2 → 16（新增通过 14 键）；剩余 96 键需按新候选重跑 |
| T9 | **D-Q4D06-01** 旧运行快照按现行授权组织重鉴权（getRun/resumeRun → 403 `RUN_SNAPSHOT_OUT_OF_SCOPE`） | ✅ 已修 | `test_q4_defect_fixes_d06_api.py`（真实 PG+API） |
| T10 | **D-Q4D06-02** 分析面 runId 入口叠加现行应用授权（drilldown / 收藏重开 / 报告回看/下载/复制/分享 / 分享解析） | ✅ 已修 | `test_v15_chat_02_analysis.py::test_revoked_application_grant_blocks_old_analysis_surface`（+ 原 15 用例回归） |
| T11 | **D05 ONT-08** `objectType` 同源枚举：`draft_manifest.validatePayload` + `modeling_prompt._parseCandidate` + 预检/草稿建立 422 | ✅ 已修 | `test_q4_defect_fixes_d05.py` + `test_q4_defect_fixes_d05_api.py`（真实 PG+API） |
| T12 | 相关回归：fusion/审核/A01 单位/生成/名册/A02/ONT-08/INT-02 草稿与应用运行面既有套件 | ✅ 见 `verification.md` | 见下 |
| T13 | `ruff check` 改动文件 + `git diff --check` | ✅ | 仅剩该文件既有的 B008 / modeling_prompt 既有 UP035+B007（非本次引入） |
| T14 | 六件套交付（baseline/design/tasks/verification/rollback/summary）+ 本地提交 | ✅ | 本目录 |
| T15 | **未做（交下游）**：按新候选重锁并重跑正式 112 键矩阵（G2 重判）；D06 行 20/21/22 在隔离环境重验 | ⏳ 登记于 summary「下游动作」 | — |

## TDD 记录（红 → 绿）

- 先落 4 个新测试文件（A05 单测 / D05 单测 / D05 API 集成 / D06-01 集成）+ 在既有
  `test_v15_chat_02_analysis.py` 增补 D06-02 用例；
- A05 单测修复前 **15 failed / 3 passed**（失败项与缺陷逐条对应）；D05 修复前
  因 `ALLOWED_OBJECT_TYPES` 不存在收集失败（红）；集成用例的 403/422 断言在修复前
  为 200/201（红）；
- 实现后全部转绿（见 `verification.md`）。
