# R16 回执 · production-plan-attainment · mcp

- 候选 SHA：`af9ff67d`
- 环境：isolated-pg:5434/qa_metadata_test_v152_r16;neo4j:7688（开关：ENABLE_AI_APPLICATIONS=true；三端用例内临时打开 ENABLE_OPEN_API_DOMAIN_PORT）
- 角色别名：p108-prod
- 样本快照：prod-plan-policy-v1；semanticRelease：2026.12.1；versionNo：1；ruleVersion：（无规则）
- 实际请求：MCP tools/call app_query (production-plan-attainment)
- 实际运行号：runId=`5201eaab-897e-4afc-8beb-15f0d4c6c35f` executionId=`95a549ad-ec44-48b1-917f-03a268d7b6ba`
- 预期：isError=false；与 REST 字段级一致
- 实际：facts=[('aggregate:line1,line2', 'PRODUCTION_PLAN_ATTAINMENT', '73.33', '%')]
- 结论：通过
- 证据：`evidence/c07_three_ends.json；fieldLevelEqual=True`；用例 `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`
- 责任人：A4
- 复跑条件：真实部署 + 真实登录/MCP 客户端后复跑（verification.md §4）

说明：本回执为隔离测试库 + 真实 API/DB/三端链路级证据；真实部署与业务身份走查待验，不代签。
