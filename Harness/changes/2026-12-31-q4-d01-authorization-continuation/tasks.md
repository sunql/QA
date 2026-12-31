# Q4-D01 · tasks

窗口 W0｜工作类型：准备与核对｜下游：A01 A04 B03 B05 B08 D03

| 任务号 | 任务 | 依据 | 状态 | 证据 | 责任 / 下一动作 |
|---|---|---|---|---|---|
| T01 | 核对执行基线：HEAD / 工作区 / 共享库 head / 本包专用库 | 任务书 §6 | **DONE** | `evidence/02-reconcile-run.log`（HEAD `d9d1ffcd`、5433 head `0235`、5434 187 表） | — |
| T02 | 复核 A-01～A-15 十五项审批现状（不代签） | 任务书「原包验收补充 1」 | **DONE** | `deliverables/approval-status-a01-a15.csv` | 15 项均未取得新批准；逐项已写责任角色与下一动作 |
| T03 | 逐题核对 40 题 / 12 争议 / 11 占位并分别统计 | D01-R §3.2 | **DONE** | `pending-signatures.csv`（40 行全 candidate、reviewer_ref 全空、truth_placeholder=yes 11 行）、`disputes.csv`（12 行全「未裁定」）、`anchors.csv`（8 行：2 已核待真值 + 6 不可核） | 批准数仍为 0/40、0/12、0/11；**未知与未批不计通过** |
| T04 | 015～020 补事实、目录可见性与文档锚点（不擅换题） | D01-R §3.2 | **DONE（事实部分）** | `evidence/01-corpus-pdf-facts.log`（本包重抽两份合同 PDF 全文）、`deliverables/handoff-a01-measure-facts.md` | 事实已给；**授权原件与 ≥L2 身份**待 C 线 + 法务（`B1/A01-015-020`） |
| T05 | 给 A01 的 013/014 量纲、拆分、单位与冲突裁定 | D01-R §3.1 | **DONE（事实部分）** | 同上 + `handoff-a01-measure-facts.md` §1 | 013=0.3%（比例 0.003）、014=30%（比例 0.3），题库同记 0.3 属**同值异义**；**裁定**待 A04 + 法务（`B1/A01-013-014`） |
| T06 | 给 B02 的发布语义 | D01-R §3.1 | **DONE（引用）** | `decision-publish-semantics.md`（缺口 #17 已闭合 2/2，孙启琳，方案甲） | 已在 2026-12-30 闭合；**不重开**；范围不可外推到 A-12 |
| T07 | O-14 分维度对账（表 / 列 / 角色 / 版本 / 数据域），禁止跨粒度相减 | D01-R §3.3 | **DONE** | `artifacts/o14-granularity.json`、`artifacts/o14-truth-vs-snapshot.csv` | 表级重叠 = 0 ⇒ 未对齐；唯一同粒度读数：候选覆盖 10/20 表、9/848 列；**解除条件**＝版本化真值名册（`B3/B03-O14`） |
| T08 | 授权快照 vs 真实角色对账（区分「已批准」与「仅存在」） | D01-R §1/§3、Q4-D01 §4 | **DONE** | `artifacts/authz-snapshot.json`、`artifacts/real-roles.csv`、`artifacts/authz-table-grants.csv` | 真实角色只有 `admin`/`user`；业务签核五类角色**无平台身份**（`B3/B03-ROLE`）；`semantic_release` ACTIVE 无批准人 ⇒ 仅存在 |
| T09 | 为 D03 核对审批人 / 发布人 / 规则状态 / 有效期 | D01-R §3.4 | **DONE** | `deliverables/handoff-d03-approval-rules.md` | `rules=[]`、`business_rule_set` 0 行；四眼无平台落点（`B6/D03-SEP`） |
| T10 | 为 B05 / B08 核对三库只读与独立性能环境 | D01-R §3.4 | **DONE（现状部分）** | `evidence/03-datasource-probe.log`、`deliverables/handoff-b05-b08-environments.md` | PG 参照可用（3 表 19/14/5 行）；Oracle / MySQL 获准实例与只读账号缺失（`B4/B05-ORA`、`B4/B05-MYSQL`）；4 套性能资源未分配（`B5/B08-QUOTA`） |
| T11 | 登记 G5 的 500 题（含 ≥100 融合题）缺口 | D01-R §3.4 | **DONE** | `G1-G5.md` 第 26/66 行、`deliverables/approval-checklist.csv` `B2/A04-500` | 0/500；**不得**用其他集合或复制四模式凑数 |
| T12 | 按 R18 hooks 更新 54 行就绪条件（只登记真实授权与签名；环境与业务分列） | D01-R §3.5 | **DONE** | `deliverables/r18-hooks-readiness-q4d01.csv`（54 行；envStatus：ENV_BLOCKED 26 / ENV_PARTIAL 20 / ENV_AVAILABLE 8；业务列全 BLOCKED） | 原 R18 台账 `result` 保持「待验」，本表不改原台账 |
| T13 | 产出 A01/A04/B03/B05/B08/D03 分批审批清单 | 任务书 §4 | **DONE** | `deliverables/approval-checklist.csv`（26 条；硬阻断 21 / 待补 5） | 每条含缺什么、谁能批、批什么口径、不批的后果 |
| T14 | 逐项列出本轮解除与剩余阻断 | 任务书「原包验收补充 3」 | **DONE** | `summary.md` §3/§4 | 本轮**无新增解除**；新增 3 项口径澄清（目录已有 DOC-EVAL-002、模型配置已存在但未获准、agent_schedule 坑不成立） |
| T15 | 更新 02 台账（Q4-D01 行） | 任务书 §6 | **PARTIAL（按主责归属移交）** | `summary.md` §6 | 02 台账是**共享文件**且非本仓版本控制对象（`docs/1230/` 不在 QA 仓内）；本包**不并行改写**，把建议行写进 `summary.md` §6 交台账主责（Q4-D10）合入 |

## 未做 / 不做（明确记录）

- 未向 5433 写入任何数据；未新增迁移、未改产品代码、未发版。
- 未取得任何新批准；未代签、未预填签名。
- 未连生产业务库做写动作；未猜/未试 MySQL demo 只读口令（未交付 ⇒ 记「待验」）。
- 未重开缺口 #17（已闭合）。
