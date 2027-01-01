# Q4-D06 · summary ｜ L1 采购与生产双应用三端联验

**状态**：**DONE_WITH_CONCERNS**
**任务**：Q4-D06（W4 ｜ D线 ｜ 授权实测 ｜ 来源 D04、G4）
**分支**：`feat/q4-d06-l1-cross-channel` ｜ **基点**：`c04a78ac`（= main）｜ **日期**：2027-01-01
**环境**：隔离库 `5434/qa_metadata_test_q4d06`（5433 只读克隆）＋ ASGI 完整 API 链路 ＋ 真实 DB 身份 ＋ MCP 真实 JSON-RPC；**共享 5433 零写入**
**下游**：Q4-D07（L3）、Q4-D08（汇总）

---

## 1　一句话结论

23 行 L1 逐行实测：**通过 20 / 失败 3（第 20、21、22 行）/ 待验 0 / BLOCKED 0**；
两真实应用（`procurement-readonly@v1` 绑定正式已发布规则 `PROCUREMENT_LINE_JUDGEMENT@1`；
`production-plan-attainment@v1` 无规则分支）× 三端（UI / REST / MCP）共产出 **6 份独立回执**，
三端同身份/同快照/同版本/同权限/同事实，runId/executionId 各自独立；
采购真值 A 2 行 60、甲 1 行 30、A+B 3 行 140、生产 110/150=**73.33%**（非行比例平均 70.00%）、零总计划「无数据」均实测吻合。
**发现并复现 2 个缺陷（登记未改产品）**：撤组织 B 后旧运行详情仍返回旧 140（行 20/22 失败）；
撤应用授权后 chat-analysis 旧下钻/收藏/报告/复制仍 200 返回数据（行 21 失败）。
采购零真实业务写入、零外发、共享 5433 零写入均核验通过。

## 2　逐行结果

见 `deliverables/l1-d06-actual-table.csv`（23 行 × 8 列，含真实 ID 与证据路径）与 `verification.md` §2。
- 通过（20 行）：1–19、23。
- 失败（3 行）：20、21、22 —— 均因缺陷 D-Q4D06-01 / D-Q4D06-02，主断言其余部分均通过（详见下）。

## 3　六份独立回执

`deliverables/six-receipts.csv` + `deliverables/receipts/receipt_{proc,prod}-{ui,rest,mcp}.json`。
- 采购：三端事实 `A:PO01:10=30 件`、`A:PO04:10=30 件`，版本 v1，6 个独立运行/执行号；
- 生产：三端事实 `aggregate:line1,line2=73.33 %`，版本 v1，零总计划 `NO_DATA`/无数据（开放面 value=null）；
- 错误码：未授权 `APPLICATION_NOT_AUTHORIZED` 三端一致；REST/MCP 的 `SCOPE_INSUFFICIENT`/`INVALID_ARGUMENT` 逐码一致；
- 审计：`open_api_delegation_created` ALLOW 18 / DENY 6（原因 `APPLICATION_NOT_AUTHORIZED`），无令牌明文。

## 4　缺陷 / 缺口 / 观察（详见 `deliverables/defects-d06.md`）

| # | 项 | 级别 | 状态 |
|---|---|---|---|
| D-Q4D06-01 | 撤组织 B 后 `GET /runs/{runId}` 仍返回旧 140 快照（运行期历史快照未按现行组织范围重鉴权） | 高 | 已复现并登记；未改产品；复验条件：运行详情/恢复/证据按现行授权收窄或拒绝后重跑第 20/22 行 |
| D-Q4D06-02 | 撤应用授权后 chat-analysis 旧下钻/收藏重开/报告下载/复制仍 200 返回数据（分析面仅按数据权限） | 中-高 | 已复现并登记；边界待 A3/产品确认；确认后实现并重跑第 21 行 |
| O-Q4D06-01 | 组织越权原因码粒度：内部 `ORGANIZATION_OUT_OF_SCOPE` vs 开放面/MCP `SCOPE_INSUFFICIENT` | 低（观察） | 记录；REST 与 MCP 之间一致 |
| O-Q4D06-02 | 开放面零总计划 fact 仅 `value=null`（`displayText` 在运行快照） | 低（观察） | 不伪造 0/0%，记录 |
| G-Q4D06-01 | 待到货入口 422 `BINDING_MISSING_STATUS`（源表无状态列，非回归） | 中（缺口） | 记录原因与验收影响；不得以空结果充当成功 |

失败行保留现场、未代签；第 20/21/22 行其余断言（撤权后新查询/旧会话/下钻/收藏/报告收窄、目录清空、应用面 403/404、回退副本式保留历史与审计、生产不受影响、回退不恢复已撤权限）均通过。

## 5　没有做（边界）

未改产品代码/测试/CI/迁移/i18n；未写共享 5433；未写 Oracle/MySQL/Neo4j/Milvus；
未 push / 未开 PR / 未合并；未外发（模型为进程内替身）；未把待到货 422 记作成功。

## 6　交付物清单

| 文件 | 内容 |
|---|---|
| `baseline.md` | 环境/分支/克隆方式/身份/起点事实/改动边界 |
| `design.md` | 三端定义、23 行映射、负面用例、缺陷处置 |
| `tasks.md` | T1–T16 执行记录 |
| `verification.md` | 命令/退出码/逐行读数/六回执/审计/自检 |
| `rollback.md` | 回退对象、共享 5433 零写、重建步骤 |
| `summary.md` | 本文件 |
| `deliverables/l1-d06-actual-table.csv` | **23 行实测表** |
| `deliverables/six-receipts.csv` + `deliverables/receipts/` | **6 份独立回执** |
| `deliverables/audit-evidence.json` | 审计/零写入/共享 5433 只读核对 |
| `deliverables/d07-l3-handoff-identifiers.json/.md` | 第 23 行脱敏标识（交 D07） |
| `deliverables/defects-d06.md` | 缺陷/缺口/观察登记 |
| `deliverables/handoff-d07-d08.md` | 交 D07/D08 交接 |
| `artifacts/final-state.json` | 交付时状态快照 |
| `tools/`（9 个脚本） | 可复核实测/汇总脚本 |
| `evidence/`（33 个 JSON） | 逐行/回执/审计/扫描/待货探针 |
| `logs/`（请求日志 + 各步骤日志 + vitest 日志） | 原始记录 |
