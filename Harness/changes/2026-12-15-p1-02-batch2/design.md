# P1-02 统一知识服务 —— 设计（design）

## 1. 范围与不做的事

**做**：在**既有召回实现之上**加一层编排，使「取多少、怎么合、排第几、
结果完不完整」这四件事**有一份单点事实**，并给出一条**可复跑的答案基准**。

**不做**（明确划界，避免"另建一套召回"）：

| 不做 | 理由 |
|---|---|
| 不新建向量召回 / 关键词召回实现 | 复用 `RagService.searchDocuments`（v1/v2 自管）、`searchProcurementDocuments` |
| 不重写 P0-01 资产键授权 | 数据源层授权判定留在 `data_permission_resolver` + `applyTableAclRecallFilter` |
| 不重写 P0-02 指针过滤 | 留在 `rag_service._filterHitsByPointer`（本包只保证扩召后**照常**过闸） |
| 不切 v1/v2 检索模式 | `DOCUMENT_VECTOR_COLLECTION` 归既有 `RagService` 管 |
| 不把语义向量路当文档路 | 任务书 §1 明写「语义向量路不等同于文档片段」 |
| 不做 LLM 改写 / 生成 | 编排层只产出「证据 + 确定性摘要」 |

## 2. 分层与数据流

```
   三个入口（Chat / Agent / API）
        │  （各自的请求形状）
        ▼
  ┌──────────────── 统一编排层（本包新增）────────────────┐
  │  ① 预算与扩召（budget.py）                          │
  │     取数条数 = f(topK, 预算, 扩召倍数)               │
  │  ② 多路召回（**既有实现**，不改）                    │
  │     文档片段路：document_search.searchProcurementDocuments │
  │     语义向量路：knowledge.rag_route.runRagRoute      │
  │     既有四路：facade._ROUTE_RUNNERS                  │
  │     ⚠️ 每路产出的候选**照常过既有权限/版本闸**        │
  │  ③ 秩融合与排序（fusion.py）                        │
  │     跨路合并去重 + RRF 秩融合 + 稳定键平局            │
  │  ④ 不完整标记 + 统一状态                            │
  └──────────────────────────────────────────────────────┘
        │  证据（带来源通道 + 融合分 + 排名）+ 状态 + 不完整标记
        ▼
   三个入口（各自原有的返回形状）
```

**关键不变量**：编排层**只决定「取多少、合怎么排」**，
**过滤（权限/版本/密级）一律发生在既有闸里** ⇒ 「扩召不扩大权限」由构造保证。

## 3. 数据契约

### 3.1 预算契约（`services/knowledge/budget.py`）

```python
@dataclass(frozen=True, slots=True)
class BudgetPlan:
    topK: int            # 最终交付条数上限
    fetchK: int          # 实际取数条数（≤ budget）
    expansionFactor: int # 实际扩召倍数（≤ MAX_EXPANSION_FACTOR=20）
    budget: int          # 本次取数总量上限
    budgetExhausted: bool
    incompleteReason: str | None   # 预算封顶时的「不完整」说明
    @property
    def isExpanded(self) -> bool
```

口径：

- 默认扩召 **5 倍**（任务书 T04 建议），倍数封顶 20 ⇒ **不许无限翻页**；
- 预算 = 取数**总量**硬上限；预算 < 计划取数 ⇒ `budgetExhausted=True`
  且 `incompleteReason` 有值 ⇒ **显式不完整**（不许静默截断）；
- 纯函数、无 IO ⇒ 同输入必同输出（**金标可复跑的前提**）。

### 3.2 融合契约（`services/knowledge/fusion.py`）

```python
@dataclass(frozen=True, slots=True)
class FusionCandidate(Generic[PayloadT]):
    item: Any          # 候选本体（channel/kind/ref/snippet/version/chunk）
    payload: PayloadT  # 载荷
    rank: int          # 本路内名次（1-based）—— 融合**只看名次**

@dataclass(frozen=True, slots=True)
class FusedEvidence(Generic[PayloadT]):
    item: Any
    payload: PayloadT
    fusedScore: float      # RRF 加权和（只用于排序与解释）
    channels: tuple[str, ...]  # 来源通道集合（已排序）
    bestRank: int          # 各路最佳名次
    stableKey: str         # 稳定标识
    @property
    def ref(self) -> str
```

**稳定键** = `种类 / 引用 / 版本 / 片段 / 内容指纹`：

| 组成 | 为什么在 | 为什么**不**在 |
|---|---|---|
| 种类 + 引用 | 同一条知识的基本身份 | — |
| 版本 | 旧版不与新版互相覆盖 | — |
| 片段 | 条款级定位不塌陷 | — |
| 内容指纹（归一后 SHA-256 前 16 位） | 同 ref 但**内容不同** ⇒ 互相矛盾的条款**各自保留** ⇒ 冲突不被去重吞掉 | — |
| — | — | **通道**：通道是知识的**来源**不是知识本身；含通道 ⇒ 同一知识被多路召回时不合并、来源信息丢失 |

**秩融合**（RRF，`K=60`）：各路分值尺度不同（`1-distance` / 命中词项权重和 /
命中强度）⇒ 直接相加不可行 ⇒ 只用**名次** ⇒ 跨尺度可比且可解释
（「向量路第 1、词项路第 3 ⇒ 融合第 1」）。

### 3.3 金标契约（`services/knowledge/goldset.py`，本包新增）

```python
@dataclass(frozen=True, slots=True)
class GoldCase:
    id: str
    question: str
    expectedRefs: tuple[str, ...]   # 应命中的证据 ref
    expectedChannels: tuple[str, ...]  # 应命中的通道（可空 = 不判）
    identity: tuple[str, ...]       # 固定身份（角色）
    departments: tuple[str, ...]    # 固定组织
    topK: int                      # 固定查询预算（口径冻结的一部分）
    negative: bool = False         # 无相关项题（单列误报率）
```

**为什么要有「固定身份 / 固定预算」**：金标要**可复跑** ⇒ 身份与预算必须是
**数据的一部分**而不是运行时的偶然 ⇒ 否则「同一个问题两次跑出不同结果」
无法判定是回归还是环境漂移。

## 4. 指标口径（T07）

- **Recall@K** = 命中相关片段数 / 应命中数，**逐题算完取宏平均**
  （不是把命中数直接相加 —— 那样会让题目多的类型主导）；
- **Top5 / Top10 分别测**（任务书明写「不能用默认 3 条输出代算」）；
- **无相关项题单列误报率**（negative case 命中任何证据 ⇒ 记一次误报）；
- **样本数 / P95 / 费用 / 误差归因** 逐项登记（费用依赖真实 LLM 调用 ⇒ 本包
  的金标**不调 LLM**，费用栏记「不适用（编排层零 LLM 调用）」）。

## 5. 接口兼容

- **既有接口零破坏**：本包**不修改** `POST /api/v1/semantic/knowledge/query`
  的契约、**不修改** `searchProcurementDocuments` 的签名、**不修改**
  `RagService` 的任何行为；
- 新增能力以**新模块**形式落地（`budget.py` / `fusion.py` / `goldset.py`），
  由编排层**调用**，不改既有调用方的默认行为；
- **开关**：`ENABLE_KNOWLEDGE_FACADE` **默认保持关闭**（本包不改其默认值）；
  Chat 侧 `CHAT_DOC_CONTEXT` / `CHAT_DOC_CONTEXT_SQL` 同样默认关。

## 6. 迁移决定

**零迁移、零 DDL、零新表、零新列**（本包只加服务层纯函数与测试）。
不抢占任何迁移编号（`0214` 已被并行 P1-07 包占用）。

## 7. 风险与边界

| 风险 | 说明 | 处置 |
|---|---|---|
| 编排层可能**掩盖**既有单路的降级 | 融合后调用方只看到「一条证据」，不知道它来自哪路、哪路降级了 | 融合结果**保留 `channels` 与 `bestRank`**；单路状态仍由既有 `RouteOutcome.status` 透出 |
| 扩召可能**放大**单路的取数成本 | 5 倍 topK ⇒ Milvus 取数变多 | 扩召倍数有上限（20）且预算封顶；**扩召默认关**，由调用方显式开启 |
| RRF 常数 `K=60` 是经验值 | 不同语料规模下最优 K 不同 | K 是**模块常量**，可调；判据（Recall@K）本身**与 K 无关** |
| 金标是**合成**语料 | 与真实业务问法分布不同 | 金标**只作回归护栏**（防改动把已知能力弄坏），**不**当业务真值；误差归因须如实标注 |
