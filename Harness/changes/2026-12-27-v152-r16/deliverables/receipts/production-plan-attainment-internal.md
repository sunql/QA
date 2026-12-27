# R16 回执 · production-plan-attainment · internal

- 候选 SHA：`af9ff67d`
- 环境：isolated-pg:5434/qa_metadata_test_v152_r16;neo4j:7688（开关：ENABLE_AI_APPLICATIONS=true；三端用例内临时打开 ENABLE_OPEN_API_DOMAIN_PORT）
- 角色别名：p108-prod
- 样本快照：prod-plan-policy-v1；semanticRelease：2026.12.1；versionNo：1；ruleVersion：（无规则）
- 实际请求：POST /api/v1/ai-applications/production-plan-attainment/query
- 实际运行号：runId=`ed606e34-aeed-4670-a6d8-a1c0238f6caf` executionId=``
- 预期：合计完成/合计计划=110/150=73.33%（非行平均）
- 实际：numerator=110; denominator=150; value=73.33; displayText=73.33%
- 结论：通过
- 证据：`evidence/c07_three_ends.json`；用例 `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`
- 责任人：A4
- 复跑条件：真实部署 + 真实登录/MCP 客户端后复跑（verification.md §4）

说明：本回执为隔离测试库 + 真实 API/DB/三端链路级证据；真实部署与业务身份走查待验，不代签。
