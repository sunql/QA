# Q4-D06 → Q4-D07 脱敏标识交接（供 L3）

- 结构化文件：`deliverables/d07-l3-handoff-identifiers.json`
- 环境：隔离库 5434 `qa_metadata_test_q4d06`（5433 只读克隆；零写入共享 5433）
- 采购原题：`哪些订单逾期？` ｜ 生产原题：`计划达成率是多少？`
- 采购真值：A 2 行 60 件（`A:PO01:10`、`A:PO04:10`）；供应商甲 1 行 30 件；A+B 3 行 140 件（含 `B:PO01:10`）
- 生产真值：110/150 = **73.33%**（非行比例平均 70.00%）；零总计划 `NO_DATA`/「无数据」；跨期 `line-cross-period` 排除
- 版本：采购 `procurement-readonly@1` digest `d0887c739cec8a54c5e6aea03b5aa9c12088eeb2f98f9949918287a0e344f9a2`；规则 `PROCUREMENT_LINE_JUDGEMENT@1` digest `d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef`；生产 `production-plan-attainment@1` digest `3f5f2386f41bd040a3c04299ec379d4fed2ae7998b757adee067f0caac37a23c`
- 六份回执运行号/执行号：见 JSON `receipts` 段（UI/REST/MCP × 两应用，各端独立）
- 脱敏扫描：无令牌/连接串/个人信息/受限原文（`evidence/row_23_l1_06.json`）
