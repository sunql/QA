# R16 回执 · procurement-readonly · mcp

- 候选 SHA：`af9ff67d`
- 环境：isolated-pg:5434/qa_metadata_test_v152_r16;neo4j:7688（开关：ENABLE_AI_APPLICATIONS=true；三端用例内临时打开 ENABLE_OPEN_API_DOMAIN_PORT）
- 角色别名：p108-proc
- 样本快照：ont06-policy-v1；semanticRelease：2026.12.1；versionNo：1；ruleVersion：1
- 实际请求：MCP tools/call app_query (procurement-readonly)
- 实际运行号：runId=`a2b3a763-d6ec-4e1f-807a-ceb4856d0eca` executionId=`c0389a4d-376b-4180-83d6-a7be22b5bfca`
- 预期：isError=false；REST/MCP 去掉 run/exec/request 后逐字段深度相等
- 实际：isError=false（断言通过）; appVersion=1; facts=[('A:PO01:10', '30', '件'), ('A:PO04:10', '30', '件')]
- 结论：通过
- 证据：`evidence/c07_three_ends.json；fieldLevelEqual=True`；用例 `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`
- 责任人：A4
- 复跑条件：真实部署 + 真实登录/MCP 客户端后复跑（verification.md §4）

说明：本回执为隔离测试库 + 真实 API/DB/三端链路级证据；真实部署与业务身份走查待验，不代签。
