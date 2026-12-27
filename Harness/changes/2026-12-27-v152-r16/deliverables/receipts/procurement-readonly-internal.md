# R16 回执 · procurement-readonly · internal

- 候选 SHA：`af9ff67d`
- 环境：isolated-pg:5434/qa_metadata_test_v152_r16;neo4j:7688（开关：ENABLE_AI_APPLICATIONS=true；三端用例内临时打开 ENABLE_OPEN_API_DOMAIN_PORT）
- 角色别名：p108-proc
- 样本快照：ont06-policy-v1；semanticRelease：2026.12.1；versionNo：1；ruleVersion：1
- 实际请求：POST /api/v1/ai-applications/procurement-readonly/query
- 实际运行号：runId=`6961d949-d8e7-4b52-8721-e9d289115594` executionId=`2879af35-31ed-401e-ba54-8cfc9621011f`
- 预期：A 2 行 60 件；ruleVersion=1；0 业务写入/0 工具调用
- 实际：overdueQty=60; ruleVersion=1; rows=['A:PO01:10', 'A:PO04:10']; toolCalls=[]; writeToolCalls=0
- 结论：通过
- 证据：`evidence/c07_three_ends.json`；用例 `test_c07_restoreV1_threeEnds_fieldLevel_zeroWrites_switches_and_rollback`
- 责任人：A4
- 复跑条件：真实部署 + 真实登录/MCP 客户端后复跑（verification.md §4）

说明：本回执为隔离测试库 + 真实 API/DB/三端链路级证据；真实部署与业务身份走查待验，不代签。
