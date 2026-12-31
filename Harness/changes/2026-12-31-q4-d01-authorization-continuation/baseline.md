# Q4-D01 · 真值、授权与规则审批续办 · baseline

- 任务号：**Q4-D01**（第四批 V1.3 · D 线 · W0 · 准备与核对）｜来源 **D01-R**
- 日期：2026-12-31｜候选 SHA：`d9d1ffcd`（= `main`）｜分支：`feat/q4-d01-authorization-continuation`
- 纪律：**不代签、不自动发布、不合并、不推 main**；不改生产代码；共享库只执行 `SELECT`；证据可复核且去敏。

## 1　执行前核对

| 项 | 实测 |
|---|---|
| `git status --short` | 仅 `?? Harness/changes/2026-12-31-q4-d01-authorization-continuation/`（本包产物目录） |
| `git rev-parse HEAD` | `d9d1ffcdb18101d5ddc3e895636043ad7af8c738` |
| `git log -1` | `d9d1ffcd docs(b01-f1): 闭合缺口 #19 —— 5433 已应用 0235 并复核` |
| 共享只读库 | `qa_metadata@localhost:5433`，`alembic_version` = **0235**（本包只 `SELECT`） |
| 本包专用库 | `qa_metadata_test_q4d01@localhost:5434`，187 张 public 表（无 `users`/`roles`/`llm_config` 数据 ⇒ 真实角色事实只能取自 5433） |
| Neo4j | `bolt://localhost:7688`（本轮未使用） |

原始输出：`evidence/02-reconcile-run.log`、`evidence/03-datasource-probe.log`。

## 2　上游与历史边界

| 历史号 | 本轮处理 | 依据 |
|---|---|---|
| **#403 / 79c0e598** | 已合并进 main；本包基点即含该提交 | `git log` |
| **D01-R**（第三批） | 沿用其口径与「禁止跨粒度相减」纪律 | `docs/1227/QA_Harness_第三批开发工作包_V1.1/D线/D01-R_业务授权与真值续办.md` |
| **D01**（第二批 `2026-12-29-v10-d01`） | 复用其 A-00～A-15 审批清单、6 身份快照、54 行 R18 hooks；**仅引用，不重做** | `Harness/changes/2026-12-29-v10-d01/` |
| **B02（O-14）** | 复用其对账工具与结论；本包按 D01-R 口径**重做分维度拆解**，不重复跨粒度相减 | `Harness/changes/2026-12-29-v10-b02/` |
| **缺口 #17（发布语义）** | **已闭合**（2/2 签署齐全，孙启琳，方案甲）⇒ **不再**是本包缺口，也**不可外推**到 A-12 | `Harness/changes/2026-12-30-v11-b01-f1-cross-scope-publish-status/decision-publish-semantics.md` |
| **O-14** | **仍未对齐**（表级重叠 = 0） | `artifacts/o14-granularity.json` |
| **R17** | 40 题 / 12 争议 / 11 占位 / 8 锚点的原始台账 | `Harness/changes/2026-12-27-v152-r17/` |
| **R18** | L1 23 行 + L2 17 行 + L3 14 行 = **54 行**；G1–G5 门禁 | `Harness/changes/2026-12-27-v152-r18/` |
| **R19** | 45 例（PG/Oracle/MySQL 各 15）与 300 题语义集 | `Harness/changes/2026-12-27-v152-r19/` |

## 3　本轮复核结果：与 2026-12-29 D01 快照的**变化点**

| 项 | 2026-12-29 D01 快照 | 2026-12-31 本轮实测 | 变化性质 |
|---|---|---|---|
| 隔离环境 | 隔离库 `qa_metadata_test_d01` + 6 合成身份 + 4 自定义角色码 | 隔离库已不在；5433 真实库只有 `admin`/`user` 两行角色、15 用户 | **快照口径失效**：D01 快照降级为历史参考 |
| 文档目录 | 「无 DOC-EVAL-002 行」 | 5433 `document_catalog` **已有** `DOC-EVAL-002`（ACTIVE / L2） | 历史事实已变；剩余缺口是 L2 授权身份 |
| 模型配置 | 隔离库 `llm_config` 0 行 | 共享 5433 `llm_config` **7 行 / 4 active** | 资源从无到有，但**仍无获准登记** |
| `agent_schedule` | 历史坑「发版后须补 `agent_schedule.user_id`」 | 5433 `agent_schedule` **0 行** | 该坑本轮**无对象可补**，不成立 |
| O-14 | 旧表述「11 vs 868 ⇒ 未对齐」（**跨粒度相减句式**） | **表级重叠 = 0**；唯一同粒度读数：候选覆盖 10/20 表、9/848 列 | 结论不变，**表述口径**被本包按 D01-R 口径改正 |
| 40 题 / 12 争议 / 11 占位 | 0/40、0/12、0/11 | **完全一致**（无新增签署） | 无变化 |
| 300 题 / 500 题 | unknown / 0 | unknown / 0 | 无变化 |
| 规则 | `rules=[]` | `rules=[]`、`business_rule_set` 0 行、`semantic_release` 9 行**无批准人字段** | 结论不变，且**新增**「记录存在 ≠ 已批准」的实证 |

## 4　本包**不做**什么（边界）

- 不改产品代码、不建迁移、不发版。
- 不向 5433 写入任何数据（仅 `SELECT`）；不向 5434 写入业务数据（仅本包专用库，且本轮实际也只读）。
- 不代签、不代批准、不把「待批」写成「已批」；不预填任何签名。
- 不合并、不开 PR、不推 main。
- 不猜口令、不试口令（MySQL demo 只读账号口令未交付 ⇒ 记「待验」）。

## 5　产物清单

```
Harness/changes/2026-12-31-q4-d01-authorization-continuation/
├── baseline.md / design.md / tasks.md / verification.md / rollback.md / summary.md
├── tools/
│   ├── q4d01_reconcile.py        # 只读对账（内置回环 5433/qa_metadata 护栏）
│   └── build_r18_hooks.py        # 54 行 hooks 就绪条件（环境 / 业务分列）
├── artifacts/
│   ├── authz-snapshot.json       # 真实角色 / 授权 / 应用 / 规则 / 发布 / 模型（不含凭据）
│   ├── o14-granularity.json      # O-14 六维度分粒度对账
│   ├── authz-table-grants.csv    # 逐表授权 × 建模 scope
│   ├── real-roles.csv            # 角色 → 绑定用户
│   └── o14-truth-vs-snapshot.csv # 真值 × 授权快照（表级 / 列级判定）
├── deliverables/
│   ├── approval-checklist.csv            # 分批审批清单（缺什么 / 谁能批 / 批什么口径 / 不批的后果）
│   ├── approval-status-a01-a15.csv       # A-01～A-15 现状复核
│   ├── r18-hooks-readiness-q4d01.csv     # 54 行就绪条件
│   ├── handoff-a01-measure-facts.md
│   ├── handoff-b03-authz-and-o14.md
│   ├── handoff-b05-b08-environments.md
│   └── handoff-d03-approval-rules.md
└── evidence/
    ├── 01-corpus-pdf-facts.log   # 合同 PDF 原文重抽（013/014/N1 事实）
    ├── 02-reconcile-run.log      # 只读对账命令与原始输出
    └── 03-datasource-probe.log   # 数据源目录与端口探针
```
