# GOV-01 数据 / 本体 / 知识质量联查 · 设计

## 0. 一句话

**「用一把统一对象标识把数据 / 本体 / 知识三域的质量问题串成一张台账；
按（对象, 规则, 版本）去重；同一对象同一规则同版本重复扫描不重复派发；
修复后复检关单、关闭有证明；复发重开且前序历史保留；
检查未运行与零问题分开显示；失权用户连计数都反推不出隐藏对象。」**

## 1. 架构

```
                    ┌──────── GOV-01（新增面）────────┐
 admin ──► POST /api/v1/governance/quality/scan   （ENABLE_GOV_QUALITY_SCAN 关 ⇒ 404）
                    │
                    ▼
        scanner.runScan()  ── 逐类跑检查（7 类）
                    │
                    ├─► checks.runCategoryCheck(category)
                    │     七类各自 SELECT 业务表（**只读**）⇒ Finding[]
                    │     Finding = {ruleKey, objectKey, versionKey, owner,
                    │                 responsibleUser, evidence(标识级)}
                    │     ⚠️ 单类抛错 ⇒ 该类记 ERROR（**不记零**），其余类照常
                    │
                    └─► scanner._applyFindings()  ── 落账 + 关单 + 重开
                          去重键 = (object_key, rule_key, version_key)
                          · 新键            ⇒ 建行 + 写 DETECTED（= 派发）
                          · 已有、OPEN      ⇒ 只刷新 last_seen/occurrence（**不重复派发**）
                          · 已有、CLOSED    ⇒ **重开** + 写 REOPENED（前序历史保留）
                          · 本批次跑过、这次没报 ⇒ **关单** + 写 RECHECK_CLOSED（关闭有证明）
                          · 本类 NOT_RUN/ERROR ⇒ **不关单、不刷新**（超时不记零）

 读面（登录即可，但**只返回可见集合**）
   GET  /issues            ─┐
   GET  /issues/{id}        │
   GET  /issues/{id}/events ├─► visibility.visibleIssues()  ← **唯一**可见性口径
   GET  /summary            │     （DB 查询里先按 owner ∈ departments 过滤）
   GET  /trend              │     ⇒ 明细与计数**同一把尺子** ⇒ 无差分可利用
   GET  /rules              ─┘
 admin ──► POST /issues/{id}/acknowledge | /resolve | /recheck
 admin ──► GET  /batches   （批次 + 逐类检查状态 = 未运行 vs 零问题的载体）
```

## 2. 方案对比（≥ 2 个）

| 方案 | 做法 | 取舍 | 结论 |
|---|---|---|---|
| **A. 复用 `DataQualityReport` 扩列** | 把「问题」塞进既有评估报告的 JSONB | 报告是**一次性产物**，没有行级唯一键 ⇒ 去重只能靠应用层 ⇒ 并发扫描会重复建行；也无法挂「复检 / 复发」流水 | ❌ |
| **B. 新建独立台账三表**（**本包**） | `issue` / `issue_event` / `scan_batch` 三张自有表 | 多三张表 + 一条迁移；换来 **DB 层**去重（唯一约束）、追加式流水、天然的「批次 / 逐类状态」载体 | ✅ |
| **C. 事件溯源单表 + 物化视图** | 只写事件、查询时聚合 | 事件表膨胀快；「当前状态」要实时聚合 ⇒ 列表页性能与口径都难控 | ❌ |

## 3. 数据模型（迁移 `0231`）

| 表 | 行含义 | 关键约束 |
|---|---|---|
| `gov_quality_scan_batch` | 一次扫描批次 | `batch_no` 唯一；`category_states` JSONB 逐类四态 |
| `gov_quality_issue` | **一个对象在一个规则上的一个版本**上的问题 | **唯一约束 `(object_key, rule_key, version_key)`** ⇒ DB 层去重；`status` / `severity` CHECK |
| `gov_quality_issue_event` | 问题状态流水（追加写） | FK → issue（`ON DELETE CASCADE`）；`event_type` CHECK |

⚠️ **只保存必要标识**：对象键 / 规则键 / 版本键 / 责任归属 / 证据标识
（类名、文档 id、规则码……）。**不存任何受限原文**。

⚠️ **ORM ⇄ 迁移逐字对称**：`CHECK` 表达式、约束名、索引名两边一致
（否则 `test_orm_check_constraints` 红 + alembic autogenerate 提议 DROP）。

## 4. 七类检查（`services/gov_quality/checks.py`）

| # | 类别 | 规则键 | 主体定位 | 版本键 |
|---|---|---|---|---|
| 1 | 数据空值与重复 | `DQ_RULE_DUPLICATE` / `DQ_SCORE_LOW` | 物理表 → **唯一**本体类 | `rules` |
| 2 | 资产责任缺失 | `OWNER_MISSING` | 本体类 | `v<version>` |
| 3 | 本体孤立与失效映射 | `ONTOLOGY_ORPHAN` / `MAPPING_INVALID` | 本体类 / join | `v<version>` / `join:<id>` |
| 4 | 文档过期或解析失败 | `DOCUMENT_EXPIRED` / `DOCUMENT_PARSE_FAILED` | 文档目录 / 解析运行 | 文档版本标签 |
| 5 | 向量版本错位 | `VECTOR_MODEL_STALE` | 索引批次 vs 生效嵌入模型 | 文档版本标签 |
| 6 | 指标依赖失效 | `METRIC_SOURCE_MISSING` | 指标 → 本体类（墓碑 / 缺失） | `status@updated` |
| 7 | 回答证据缺失 | `ANSWER_EVIDENCE_MISSING` | Wiki 结论（**只数绑定数量**，不取正文） | `exec:<answerId>` |

⚠️ **主体定位不到统一键 ⇒ 不报**（宁可少报，不另造一把键）。
⚠️ **向量类缺「生效嵌入模型」⇒ `NOT_RUN`**（不是零问题）。

## 5. 状态机

```
        ┌──────────────── 扫描/复检命中 ────────────────┐
        │                                               │
     (新建) ──► OPEN ──认领──► IN_PROGRESS ──整改──► RESOLVED
                  │  ▲                                    │
        复检不再命中│  │复发（重开）                        │复检不再命中
                  ▼  │                                    ▼
                CLOSED ◄──────────────────────────────────┘
```

- **`RESOLVED` ≠ `CLOSED`**：整改只是「已提交整改待复检」，**关单只由复检发生**。
- **复发 = 重开**（`STATUS_OPEN`）+ 清关闭时间/证据 + `occurrence_count + 1`
  + 写 `REOPENED`；**前序事件流水只追加、不删** ⇒ 历史保留。
- 单条复检与批次复检**同一口径**（都走「仍命中 / 不再命中」两分支）。

## 6. 可见性（计数不泄露）

| 角色 | 可见集合 |
|---|---|
| admin | 全部 |
| 非 admin | `issue.owner ∈ user.departments`（`owner` = 责任归属） |
| 非 admin，`owner IS NULL` | **不可见**（fail-closed：看到「有一条没人负责的问题」本身就是泄露） |

⚠️ **先过滤、后聚合** ⇒ `byCategory` / `byStatus` / `totalVisible` 全部只统计
**可见集合** ⇒ 响应里**不存在**任何可差分的全量字段。
⚠️ 单条问题不可见 ⇒ **404**（不是 403，避免泄露存在性）。

## 7. 前端

- `DataQualityPage` 新增第 5 个 tab（`?tab=governanceQuality`）⇒ 面板本体
  独立成 `pages/quality/GovernanceQualityPanel.tsx`（本页已 1600+ 行）。
- **未运行 ≠ 零问题**：逐类四态分色；`NOT_RUN` / `ERROR` 的问题数显示「—」。
- **计数不泄露**：只展示后端给的 `totalVisible`，不自行拼装全量。
- 写动作（扫描 / 认领 / 整改 / 复检）**只对 admin 渲染**（后端 `requireAdmin`）。
- 「跳回有权维护页」用后端下发的 `maintenancePath`（**前端页面路由**，非 REST 路径）。

## 8. 关键取舍

| 取舍 | 选择 | 理由 |
|---|---|---|
| 去重粒度 | 对象 × 规则 × 版本 | 任务书明示「按对象、规则、版本去重」；版本变了才是新问题 |
| 关单判定 | 「本批次**跑过**该类、且这次没报」 | 未跑 / 出错 ⇒ 无从判断是否已修复 ⇒ **不记零、不关单** |
| 事件类型 | 发现 / 认领 / 整改 / 复检关闭 / 复发 / 人工复检 | 关闭有证明 + 复发可追溯的最小集合 |
| 扫描开关 | 只闸**新增扫描**，读端点照常 | C08「暂停新增扫描，保留历史与原报告」 |
