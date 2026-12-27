# R16 回执 · procurement-readonly · rest

- 候选 SHA：`af9ff67d`
- 环境：isolated-pg:5434/qa_metadata_test_v152_r16;neo4j:7688（开关：ENABLE_AI_APPLICATIONS=true；三端用例内临时打开 ENABLE_OPEN_API_DOMAIN_PORT）
- 角色别名：p108-proc
- 样本快照：ont06-policy-v1；semanticRelease：2026.12.1；versionNo：1；ruleVersion：1
- 实际请求：POST /api/v1/open/apps/procurement-readonly/query
- 实际运行号：runId=`071e35c0-5443-40ab-9e3f-d42365dfa22d` executionId=`6d38ca85-a231-4489-bb97-f8686a7026a6`
- 预期：200；与内部/MCP 字段级一致；facts 2 行各 30 件
- 实际：status=200; appVersion=1; facts=[('A:PO01:10', '30', '件'), ('A:PO04:10', '30', '件')]
- 结论：通过
- 证据：`evidence/c07_three_ends.json`；用例 `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`
- 责任人：A4
- 复跑条件：真实部署 + 真实登录/MCP 客户端后复跑（verification.md §4）

说明：本回执为隔离测试库 + 真实 API/DB/三端链路级证据；真实部署与业务身份走查待验，不代签。
