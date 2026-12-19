# A01 → A02：统一检索的**四返回契约**（`v14-a01-four-return-v1`）

- **日期**：2026-12-18
- **提供方**：A01（统一检索）　**消费方**：A02（Chat 主编排）
- **契约版本**：`v14-a01-four-return-v1`
- **实现**：`backend/app/services/knowledge/entry_retrieval_port.py`
- **状态**：**可交接**（A02 侧只需 `TwoPhaseRetrievalCoordinator(EntryRetrievalPort())`）

## 1. 四种返回（业务语义）

| # | 业务语义 | 内部 `outcome` | 证据 | 对外语义 | 编排层该怎么做 |
|---|---|---|---|---|---|
| 1 | **检索结果** | `OK` | 有 | 正常作答 | 正常用证据 |
| 2 | **拒绝** | `DENIED` | 无 | 与「空结果」**同词** | **不重试宽权限路径**；不得回落旧口径 |
| 3 | **空结果** | `EMPTY` | 无 | 与「拒绝」**同词** | 按「确实没有」处理（可建议换问法） |
| 4 | **部分成功** | `PARTIAL` / `TIMEOUT` / `DEGRADED` / `BUDGET_EXHAUSTED` | 有或无 | 「结果可能不完整」 | 可用证据，但**必须**在答案里标「依据可能不完整」 |

⚠️ **拒绝不是错误码**：`DENIED` 只是结果里的一个 `outcome` ⇒
**不当独立错误码外抛**（不抛异常、不改 HTTP 状态码、不进错误分支）。
它与 `EMPTY` 的区别**只在服务端可见**。

⚠️ **入口层的「拒绝」当前表现为 `DEGRADED`**：入口恒含**文档路**
（`entry_adapter._routesFor`）⇒ 域闸只作用于**本体路** ⇒
「用户不在域主组织」在入口层是 `DEGRADED`（域可见性不可判定），
`DENIED` 只在**纯本体路**出现（`unified_retrieval._deniedResult`）。
⇒ 编排层若要拿 `DENIED`，需要走**本体路**；走入口拿到的会是 `DEGRADED`。

## 2. 字段（逐一对齐 A02 的 `RetrievalResult`）

| 字段 | 类型 | 语义 | 空值口径 |
|---|---|---|---|
| `path` | `str` | `unified` / `legacy` | 旧路径 ⇒ `legacy` |
| `outcome` | `str` | 内部状态（见 §1） | — |
| `evidence` | `tuple[KnowledgeEvidenceRead, ...]` | 交付的证据（**已按融合序**） | 空元组 |
| `incomplete` | `bool` | 结果**可能不完整**（超时 / 降级 / 预算封顶 / 扩召无进展） | `False` |
| `incompleteReason` | `str \| None` | 不完整原因（可空） | `None` |
| `message` | `str` | **对外话术**（受限与无命中**同词**） | 空 ⇒ 编排层补 `MESSAGE_EMPTY` |
| `degradedReason` | `str \| None` | 降级原因（回落旧路径 / 域闸不可判定 / 权限口径不可解析） | `None` |
| `conflicts` | `tuple[KnowledgeConflictRead, ...]` | 口径冲突（**保留、不代选**） | 空元组 |
| `plan` | `BudgetPlan \| None` | 取数预算计划（统一路径才有） | `None` |
| `result` | `UnifiedResult \| None` | 编排层原始结果（含每路状态、融合分） | `None` |

⚠️ **`policyVersion`（权限版本）不在 `RetrievalResult` 里** —— 它是**数据源上下文**
的属性，不是「一次检索」的属性。D01 的角色快照每格带 `policyVersion`
（`Harness/changes/2026-12-17-v14-d01/role-snapshot.json`）。
⚠️ **隔离库实测为 0**（`permission_policy_version` 无行）⇒
**0 = 「无基线行」，不表示「版本未变」** ⇒ 生产版本**须在生产侧重取**
⇒ A02 若要用它做「权限版本对账」，必须**先在生产侧取**，不得拿隔离库的 0 当版本号。

## 3. A02 怎么消费

```python
from app.services.knowledge.entry_retrieval_port import EntryRetrievalPort
from app.services.retrieval_execution_port import TwoPhaseRetrievalCoordinator

coordinator = TwoPhaseRetrievalCoordinator(EntryRetrievalPort())
result = await coordinator.retrieve(
    session=session, user=user, question=q, topK=3, entityKeys=(), forSql=False,
)
```

⚠️ **A02 的 `RetrievalPort` 协议在基线里没有任何生产实现**
（`grep -rn "RetrievalPort" app/` 只命中协议本身与单测）⇒
两阶段取证协调器（计划阶段 / 答案阶段共享同一份检索结果）**在生产链路不可达**。
⇒ 本包**新增** A01 侧实现（**不改 A02 的任何文件**）。

⚠️ **fail-closed 已在 A01 侧完成**：权限口径不可解析时 `entry_adapter` 已经返回
`outcome=DEGRADED` + 空证据（**不回落旧路径**）⇒ 编排层看到的已经是「降级 + 空」
⇒ **不需要**再判一次，也**不得**再回落旧路径。

## 4. 对外状态词表（入口层用；A03 展示侧若要显示「依据是否完整」用这张表）

`entry_adapter.publicStatusOf(retrieval) -> "OK" | "NOT_VISIBLE" | "INCOMPLETE"`

| 内部 `outcome` | 对外 | 理由 |
|---|---|---|
| `OK` | `OK` | 命中且完整 |
| `EMPTY` | `NOT_VISIBLE` | 查了，没查到 |
| `DENIED` | `NOT_VISIBLE` | **与 EMPTY 同词** ⇒ 不泄露对象存在性 |
| `TIMEOUT` / `DEGRADED` / `PARTIAL` / `BUDGET_EXHAUSTED` | `INCOMPLETE` | 「查不动」≠「查不到」 |
| `LEGACY` | `OK` / `NOT_VISIBLE` | 旧路径无状态口径 ⇒ 按有无证据判 |

⚠️ `incomplete=True` **优先于一切**（预算封顶 / 扩召无进展也会变成「可能不完整」）。

⚠️ **各入口的对外载体不同**（A03 展示侧请按入口取）：

| 入口 | 对外载体 | 消费度实测 |
|---|---|---|
| Chat | **注入块**（无状态 token；不完整时追加「⚠️ 本次检索结果可能不完整……」） | 见 `entry-map.csv` |
| Agent | `ToolResult.data.retrievalStatus` / `.retrievalIncomplete` / `.retrievalIncompleteReason` | 见 `entry-map.csv` |
| API | 响应头 `X-Retrieval-Status` / `X-Retrieval-Incomplete`（**响应体不变**） | 见 `entry-map.csv` |

## 5. 契约自检（可复跑）

```bash
cd backend
./run_a01_tests.sh -q app/tests/unit/test_v14_a01_entry_consumption.py
```

⇒ 覆盖：四返回内部可区分 / **DENIED 与 EMPTY 对外同词** / `incomplete` 优先 /
三入口各自承载 / **源码级守卫**（AST：入口不得回退到「只取 evidence」）。
