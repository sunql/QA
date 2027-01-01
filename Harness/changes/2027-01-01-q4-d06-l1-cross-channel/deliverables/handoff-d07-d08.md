# Q4-D06 交接 Q4-D07 / Q4-D08 ｜ L1 采购与生产双应用三端联验

- 23 行实测：通过 20 / 失败 3 / 待验 0 / BLOCKED 0
- 23 行实测表：`deliverables/l1-d06-actual-table.csv`（逐行真实 ID + 证据路径）
- 六份独立回执：`deliverables/six-receipts.csv` + `deliverables/receipts/*.json`（2 应用 × UI/REST/MCP）
- 审计与零写入证据：`deliverables/audit-evidence.json`
- 缺陷/缺口/观察：`deliverables/defects-d06.md`
- 交 D07 的脱敏标识：`deliverables/d07-l3-handoff-identifiers.json`（+ `.md`）

## 关键事实
- 采购：A 2 行 60 件（D1 30 + D6 30）；甲 1 行 30 件；A+B 3 行 140 件；D2 当天不逾期；D4 缺日期单列；D7 已关闭排除；D5 撤 B 后 A 不可见。
- 生产：110/150 = 73.33%（非行比例平均 70.00%）；零总计划 NO_DATA/「无数据」；跨期/他单位排除。
- 采购应用 v1 绑定正式已发布规则 PROCUREMENT_LINE_JUDGEMENT@1（digest d51192c9…d2ef）；生产应用无规则分支（沿用 L2.04 #12）。
- 共享 5433 零写入（前后关键表读数一致）；采购业务表零写入；零外发（进程内替身模型）。

## 失败项与复验条件
- 第 20 行（失败，D-Q4D06-01）：撤组织 B 后 `GET /runs/{runId}` 仍返回旧 140 运行快照 ⇒ 需运行期按现行授权收窄/拒绝历史结果快照后复验。
- 第 21 行（失败，D-Q4D06-02）：撤应用授权后 chat-analysis 旧下钻/收藏/报告/复制仍 200 返回数据 ⇒ 需确认分析面是否应叠加应用授权并在实现后复验。
- 其余 21 行通过；观察项 O-Q4D06-01/O-Q4D06-02 与缺口 G-Q4D06-01 见缺陷件。
