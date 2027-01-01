# Q4-D07 · 缺陷 / 观察登记

| # | 标题 | 级别 | 状态 | 复现 / 证据 | 影响 | 责任 |
|---|---|---|---|---|---|---|
| **D-Q4D07-01** | 应用回答执行（`answer:<executionId>`）无质量问题生产链路 ⇒ `case→issue` 断裂 | 高 | **已复现并登记；未改产品** | `evidence/row_03_L3_02.json` / `row_04_L3_02.json` / `row_10_L3_05.json`；真实错答 run + 真实反馈 + 真实导入 + 真实扫描后，`GET /issues?objectKey=answer:<exec>...` 空集；`trace.linkedIssues=[]`；扫描仅产 Wiki 结论 `answer:<pageId>#<claimId>`；规则清单无应用回答规则 | L3.02 行 3/4、L3.05 行 10 无法通过真实机制完成（现有集成测试用直插 `_answerIssue` 夹具绕过，违反“不得手工修台账”）；且若以现有 `ANSWER_EVIDENCE_MISSING` 规则产出 answer 问题，`recheck` 会跑 Wiki 结论检查而误判 `NOT_HIT` 自动关单（代码阅读观察） | B4（GOV-01 规则/扫描）+ D3（OPS-01 反馈桥接）；需设计新规则/检查器与复检口径，非最小修复，故只登记 |
| **D-Q4D07-02** | `GET /api/v1/business-rules/{code}/diff` 关键字参数名不匹配（`to_version`）⇒ 500 | 中 | **已复现 → 最小修复 → 复验通过** | `evidence/defect_d_q4d07_02_diff_500.json`；修复：`backend/app/api/v1/business_rules.py` 调用改 `toVersion=to_version`（并补文件级 B008 noqa 与其它 API 文件一致）；回归测试 `test_c11_version_diff_endpoint_returns_structure_diff`；`pytest test_v15_rule_01_rule_lifecycle.py` 10 passed；`ruff check` 通过 | 整改前后差异端点不可用（L3.04 行 8 差异可查） | 已修复（本包）；原责任 B2/RULE-01 |
| **O-Q4D07-01** | `POST /api/v1/answer-feedback` 不校验 executionId 归属/存在性 | 低-中（观察） | 已复现登记（未改） | `evidence/observation_o_q4d07_01.json`：他人执行号 201、不存在执行号 201 | 普通用户可对他人/不存在执行写反馈行（actor 仍服务端派生，不冒充他人）；OPS-01 导入可能产生 `runId=null` 案件 | CHAT-01 / OPS-01（D3/A 线） |
| **O-Q4D07-02** | 应用运行运营分类为 `DEGRADED`（`UNIFIED_QUERY_NOT_BOUND` / `STATIC_DATASET_NO_REFRESH`） | 低（观察） | 记录 | `evidence/row_09_L3_04.json` comparison | 重放前后均 DEGRADED，对比端点 `classificationChanged=false`；不影响答案真值判定 | A1 / OPS-01 |
