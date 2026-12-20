# 设计评审 —— A02 · V1.4（Chat 编排真实绑定与回退）

> 决策点 6 个，每项都有**否决方案**与理由。
> 约束（总控 §4 / 任务书 §1）：A02 管**主编排**；A01 管**检索**；A03 管**引用与展示**；
> 不得替业务签核 / 部署 / 扩流量；只做前四周增量。

---

## 1. 问题陈述

V1.3 A01（#247）交付了入口检索适配 `entry_adapter.retrieveEntryEvidence` 与
**桥** `knowledge/entry_retrieval_port.py`；V1.3 A02（#229）交付了编排侧契约
`services/retrieval_execution_port.py`（`RetrievalPort` 协议 + `TwoPhaseRetrievalCoordinator`）。

⚠️ **两侧从未接上**：`TwoPhaseRetrievalCoordinator` 在生产代码里**零调用方**
⇒ A02 的两阶段取证（计划 / 回答共享同一份检索结果）**在生产不可达**；
每次检索也没有「计划 vs 回答」的次数记录 ⇒ 无法回答「这一轮问答检索了几次、在哪个阶段」。

本包要做的**不是**重写检索，而是**接线 + 计数 + 可回退**。

---

## 2. 决策点

### D1 —— 接线放在哪一层？

| 候选 | 做法 | 否决 / 采纳理由 |
|---|---|---|
| A（采纳） | **新增 A02 自有模块** `retrieval_port_binding.py`，在**调用点**把 `retrieveEntryEvidence` 换成 `retrieveForPhase` | 调用点只有 3 个文件、5 处；检索实现**仍是** `retrieveEntryEvidence`（权限/密级/fail-closed 一行不改） |
| B | 改 `entry_adapter.retrieveEntryEvidence` 内部，让它自己走协调器 | ❌ A01 的文件由 A01 管；且 A01 的入口语义（`EntryRetrieval`）与 A02 的（`RetrievalResult`）**不同** ⇒ 混层 ⇒ 后续 A01 改动必冲突 |
| C | 只在 `chat_service.py` 里包一层 | ❌ Chat 的检索有**两阶段两处**（计划/回答），Agent 与 API 各有独立调用点 ⇒ 单点包装覆盖不全，且仍会改 4 个别人的文件 |

**取舍**：A 方案动了 3 个**跨包**文件（`chat_document_context` / `agent_tools_procurement` /
`procurement_knowledge_documents`），但**改动面最小**（每个文件 1 个 import + 调用点替换），
且**默认关 ⇒ 行为逐字不变** ⇒ 跨包风险可控。已在 `tasks.md` §1 登记「需主责复核」。

### D2 —— 端口实现用 A01 的 `EntryRetrievalPort` 还是自己写？

| 候选 | 理由 |
|---|---|
| A（否决） | 直接用 A01 的 `EntryRetrievalPort` | ❌ 它只透传 `question/topK/entityKeys/forSql` ⇒ **丢** `documentTypes`（合同检索 `CONTRACT` 过滤）、`effectiveAt`（时点口径）、`budget` ⇒ 合同检索会**放宽**类型限制（越权面） |
| B（采纳） | A02 侧写 `EntryPortAdapter`：**全参数**调 `retrieveEntryEvidence` ⇒ 参数一个不丢 | 与 A01 的桥保持**同一套语义**（`toRetrievalResult`），但**不丢参数** |

⇒ 已加断言：`test_port_path_preserves_document_types_and_effective_at`。

### D3 —— 计划与回答检索要不要「共享同一份结果」？

| 候选 | 理由 |
|---|---|
| A（否决） | 让计划阶段的检索结果**复用到**回答阶段（省一次检索） | ❌ 两者的问题文本与对象键**不同**（计划用子问题 + 召回对象键；回答用原问题 + 无对象键）⇒ 强行共享 = 回答阶段拿到**不同口径**的证据（更危险）；且省不掉检索（键不同 ⇒ 协调器缓存本就不命中） |
| B（采纳） | **不共享**，如实记 2 次 | 口径正确优先于省一次检索；协调器**本来**就不会命中（键不同）⇒ 行为零变化，只是把事实**记下来** |

⇒ **实测**：计划 `forSql=True` 1 次 + 回答 `forSql=False` 1 次。

### D4 —— 计数落在哪里？

| 候选 | 理由 |
|---|---|
| A（否决） | 写 DB（新增表/列） | ❌ 零迁移原则；且计数是**诊断量**，不值得一条迁移 + 一个门禁 |
| B（采纳） | 落 `ExecutionContext.shared["v14_a02.retrievalCounts"]`（**请求级**）+ 证据收集器痕迹 `retrieval.call` | 请求级 ⇒ 天然随请求消失（**无残余缓存**）；痕迹带 `executionId` ⇒ 可与证据/用量对账 |

⇒ 计数**与开关无关**（开或关都记）⇒ 开关关闭时也能回答「检索了几次」。

### D5 —— 开关怎么设计？

| 候选 | 理由 |
|---|---|
| A（否决） | 复用 A01 的 `CHAT_DOC_CONTEXT_UNIFIED` 等入口开关 | ❌ A01 开关控制的是「**检索实现**」（统一编排 vs 旧检索）；A02 要控制的是「**要不要走端口契约 + 计数**」⇒ 两者**正交**，混用会让「统一编排」与「端口契约」绑死 ⇒ 无法单独回退 A02 的接线 |
| B（采纳） | **总闸** `V14_A02_RETRIEVAL_PORT` + **逐入口** `V14_A02_RETRIEVAL_PORT_{CHAT_SYNC,CHAT_STREAM,AGENT,API}`，**逐入口默认关** | 逐入口回退是任务书 A02.04 的硬要求；总闸提供「一次动作全量回退」 |

⚠️ 开关**每次调用现读**（不缓存判定）⇒ 切回**立即**生效，**不需要重启容器**
（与 A01 开关「改环境变量 + 重启」的口径不同 ⇒ 已在 runbook 里写明）。

### D6 —— 怎么保证「新旧路径不得双写」？

| 候选 | 理由 |
|---|---|
| A（否决） | 靠「只在一个地方写」保证 | ❌ 太弱：候选路径与旧路径**都**会落库，天然可能双写 |
| B（采纳） | **结构上不可能双写**：`retrieveForPhase` 是**单一入口函数**，要么走端口（其内部只调一次 `retrieveEntryEvidence`）要么走旧路径（也只调一次）⇒ **一次检索 = 一次调用** | 并加断言：切回前后**落库次数一致**（消息 / 查询状态 / 证据）+ API 响应体与响应头**逐字不变** |

---

## 3. 数据流（接线后）

```
Chat 同步 / Chat 流式            Agent 工具                   直接 API
   chat_document_context      agent_tools_procurement     procurement_knowledge_documents
   buildDocumentContextResult   (3 个检索工具)            documents/search
            │                          │                          │
            └────────────┬─────────────┴────────────┬─────────────┘
                         ▼
        retrieval_port_binding.retrieveForPhase(...)   ← **本包新增**
            │  开关：V14_A02_RETRIEVAL_PORT[_<入口>]
            ├─ 关 ⇒ retrieveEntryEvidence(...)         （旧路径，参数逐字不变）
            └─ 开 ⇒ TwoPhaseRetrievalCoordinator(EntryPortAdapter(...))
                          └─ EntryPortAdapter ⇒ retrieveEntryEvidence(...)  ← **唯一检索实现**
                         ⇒ 计数：context.shared["v14_a02.retrievalCounts"]
                         ⇒ 痕迹：evidenceCollector「retrieval.call」（带 executionId）
```

---

## 4. 边界（明确不做）

| 不做 | 原因 |
|---|---|
| 不改 A01 的 `entry_adapter` / `entry_retrieval_port` | 归 A01 管；本包只**消费** |
| 不改 `chat_service.py` 的主编排逻辑 | 检索接线不需要动主编排（计划/回答两个调用点都在 `chat_document_context` 内） |
| 不把取号提前到计划阶段 | 会破坏「无数据执行 ⇒ `executionId` 为 null」的既有契约与旧基线 |
| 不新增迁移 | 零 DDL / 零新表 / 零新列 |
| 不改对外响应契约 | 响应体 / 响应头 / SSE 事件序**逐字不变**（已断言） |
| 不部署生产 / 不 push / 不开 PR | 任务书 §1 与总控 §4 |

---

## 5. 关联

- 上游：[2026-12-16-v13-a02-p1-01](../2026-12-16-v13-a02-p1-01/summary.md)（执行上下文 / 幂等 / 阶段壳）
- 上游：[2026-12-17-v14-a01](../2026-12-17-v14-a01/summary.md)（四返回契约桥）
- 上游：[2026-12-17-v14-d07](../2026-12-17-v14-d07/summary.md)（J01–J08 / X01–X03 / G1 汇总）
- Wiki：[Harness/wiki/procurement-knowledge.md](../../wiki/procurement-knowledge.md) §5.2
- Wiki：[Harness/wiki/operations-runbook.md](../../wiki/operations-runbook.md)（新开关表）
- Rules：[Harness/rules/测试规范.md](../../rules/测试规范.md) · [变更记录强制规范.md](../../rules/变更记录强制规范.md)
