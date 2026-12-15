# P1-02 统一知识服务 —— 汇总（batch 2）

> 分支 `feat/p1-02-knowledge-service`（基点 `6bbbcb82`）· 工作区 `.worktrees/b2-p102/`
> 归档目录：`Harness/changes/2026-12-15-p1-02-batch2/`

## 1. 交付了什么

**统一编排层 + 三条契约**（**不另建一套召回** —— 复用既有 `services/knowledge/facade.py` 统一编排与
P0-01 资产键授权 / P0-02 有效版本指针口径）：

| 文件 | 作用 |
|---|---|
| `services/knowledge/unified_retrieval.py`（新增） | 两路（document / ontology）统一编排 + 融合 + 不完整标记 + **fail-closed 收窄** |
| `services/knowledge/goldset.py`（新增） | 金标（可复跑的答案基准）契约与装载 |
| `services/knowledge/budget.py`（新增） | 取数预算与扩召契约（扩召只改条数，权限过滤照常） |
| `services/knowledge/fusion.py`（改） | 秩融合 + **来源路通道并集**（`route` 而非 `item.channel`） |
| `app/tests/unit/test_knowledge_unified_service.py`（新增） | 19 条 |

## 2. 三条硬口径

1. **fail-closed（越权防线）**：请求点名的业务对象与可见范围**交集为空 ⇒ 结果为空**；
   **不许**回落成「不按对象过滤 = 全都给」。
2. **受限与无命中话术相同**：不泄露「存在但无权」。
3. **不另建召回**：过滤必须与 P0-01 资产键授权、P0-02 有效版本指针同源；
   知识 Facade 开关 `ENABLE_KNOWLEDGE_FACADE` **默认保持关闭**。

## 3. 实测

| 范围 | 结果 |
|---|---|
| 本包新单测 | **19 passed** |
| 知识域回归（`-k "knowledge or goldset or fusion or budget"`） | **394 passed** |
| 全量后端 / 前端 | **未跑**（本地不作验收依据 ⇒ CI 裁决） |

## 4. 未完成 / 登记（如实登记，不粉饰）

| 编号 | 事项 | 责任方 |
|---|---|---|
| U1 | 三条入口的**接线迁移**（按 `entry-map.csv` 的开关分阶段灰度） | 下一轮 |
| U2 | 端到端金标复跑（需真实语料 + 真实 Milvus） | CI / 生产语料窗口 |
| U3 | 全量回归 | CI |
| — | 回退演练：本包**无迁移** ⇒ `git revert` 即可（见 `rollback.md`） | — |

## 5. 过程说明（诚实记录）

本包的实现代理在**收尾阶段被 API 限流（429）中断**，主体代码已分阶段提交（4 个提交），
但归档缺 `tasks.md` / `verification.md` / `rollback.md` / `summary.md` / `report.md`，
且 **fail-closed 收窄与来源路标注两处修正未落盘**（4 条用例红）。
**上述两处修正与五份归档由主控接手补齐**，并复跑全部相关用例（19 + 394 全绿）。
