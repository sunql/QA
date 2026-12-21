# ONT-04 关系有效期 · Design（口径 / 列语义 / 读侧消费）

## 1. 设计取舍

### 1.1 有效期判定放在哪一层？

| 候选 | 优点 | 缺点 | 判定 |
|---|---|---|---|
| A. 写进 `relation_access` | 与「生效判定」同处一地 | `relation_access` 已 527 行 ⇒ 逼近 800 行上限；纯判定与读库混在一起 | ❌ |
| B. 独立模块 `knowledge/relation_validity.py` | 纯函数（无 IO ⇒ 可直接单测）；一处口径多处消费；符合「小文件」 | 需在 `relation_access` 与 ONT-04 服务里各 import 一次 | ✅ **采纳** |
| C. 写进 `object_knowledge_service` | 离消费点最近 | ONT-04 与 P1-05 各写一套 ⇒ **第二套判定**（明确禁止） | ❌ |

⇒ **采纳 B**：新增 `backend/app/services/knowledge/relation_validity.py`
（SSOT = 有效期判定的**唯一**定义处），ONT-04 与 P1-05 都从这里取。

### 1.2 存量行怎么办？

| 候选 | 判定 |
|---|---|
| A. 回填 `valid_from = created_time` | 猜了一个不存在的起点 ⇒ **写入了未经确认的事实** ⇒ ❌ |
| B. 回填 `valid_to = 'infinity'` | 同样是写入未经确认的事实 ⇒ ❌ |
| C. **两列皆空 = 无期限约束 = 恒有效** | 零数据写入、零改写、行为与 0225 之前逐条一致 ⇒ ✅ **采纳** |

⇒ 「可空 + 皆空 = 恒有效」是**唯一**让存量行零改写的语义。

### 1.3 过期 / 未生效的关联要不要**从结果里剔掉**？

| 候选 | 优点 | 缺点 | 判定 |
|---|---|---|---|
| A. 剔除 | 列表干净 | 用户**看不到**为什么少了一条；与文档级既有行为（过期文档仍列出、标 `EXPIRED`）**不一致** ⇒ 五态语义分裂 | ❌ |
| B. 保留 + 标状态 | 与文档级既有行为一致；过期/未生效/冲突/缺依据**逐条可区分** | 列表里有过期项 | ✅ **采纳** |

⇒ **采纳 B**：`formal` 里仍保留这些关联，只是 `basisStatus` 分别是
`EXPIRED` / `NOT_YET_EFFECTIVE`，`basisReason` 写明是**关联窗口**还是**文档状态**判出来的。

### 1.4 候选（未确认）关联

**不参与正式判断**这一条**由 P1-05 既有机制承担**
（`resolveEffectiveRelations` 排除同三元组仍有 PENDING 候选的生效行）。
本包**不动**该机制 ⇒ 候选既不会进 `formal`，也不会被有效期窗口「复活」。

## 2. 列语义约定（唯一定义在 `relation_validity.py` + `models.py` docstring + 迁移 docstring）

| 条件 | 判定 | 含义 |
|---|---|---|
| `valid_from IS NULL` | 立即生效 | 无起点 |
| `valid_to IS NULL` | 长期有效 | 无终点 |
| **两者皆空** | **恒有效** | = 存量行语义（0225 之前所有行） |
| `valid_to < now()` | **已过期** | `EXPIRED` |
| `valid_from > now()` | **尚未生效** | `NOT_YET_EFFECTIVE` |
| 其余 | 有效期内 | `EFFECTIVE` |

- 类型：`TIMESTAMPTZ`（与仓内既有时间列口径一致：`DateTime(timezone=True)`）。
- **可空**：两列都 `nullable=True` ⇒ 存量行零改写。
- CHECK：`ck_doc_rel_valid_range` =
  `valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from`
  （窗口自洽；两列皆空 ⇒ 恒真 ⇒ 存量行不受影响）。
  命名与写法对齐既有 `ck_procurement_source_binding_valid_range` 的口径。

### 2.1 边界（右闭）—— 已登记的口径差异

- 本包取 **右闭**：`valid_to == now` 仍算有效（判定式 `valid_to >= now`）。
- 仓内**文档级**口径是「左闭右开」：`filterDocumentHits` 用
  `catalog.effective_date > effectiveAt` 剔除 ⇒ `effective_date == 当日` 生效；
  P1-05 `design.md §4.1` 把拟建的列描述为「有效期（左闭右开）」。
- ⇒ 两者差异**只在 `valid_to == now` 这一个瞬间**。
- 该边界由常量 `relation_validity.VALIDITY_END_IS_INCLUSIVE` **钉在一处**；
  D02/D03 若决定改成右开（与文档级对齐），**只改这一个常量 + 本包的一条用例**。

## 3. 迁移决定

| 项 | 决定 |
|---|---|
| 迁移号 | **`0225`** |
| `down_revision` | **`"0224"`**（**0224 归缺口线 2 / PR #272**：`0224_term_dictionary_review.py`，`revision="0224"` / `down_revision="0223"`） |
| 迁移链（#272 合入后） | **0225 → 0224（#272）→ 0223（#271）→ 0222（P1-08）→ 0221（ONT-05）**（单 head 连续） |
| ⚠️ **⚠️ 编排顺序（不是缺陷）** | 本分支基线**没有 0224**（#272 未合入 main）⇒ 本地 `alembic upgrade head` / `alembic heads` **断链**（`KeyError: '0224'`；`_findHead` 报 `heads=['0223','0225']`）。⇒ **不要**为本地能跑而伪造 0224 ⇒ **复跑条件**：**#272 先合入 main** → 本分支 rebase → 再跑全套（`alembic heads` 应为 `0225 (head)` 单 head）。⇒ 在此之前**改用静态校验** + 临时放入 #272 真实迁移文件的条件实测（`verification.md` §2） |
| ⚠️ **编号变更史（真实）** | 开工写 `0225`/`"0222"` → #271 合入 0223 后改 `0224`/`"0223"` → #272 占用 0224 后最终 `0225`/`"0224"`。**未伪造过任何迁移**（详见 `baseline.md` §4） |
| 数据写入 | **零**（只加可空列 ⇒ 存量行读作「无期限约束」） |
| `downgrade` | 逆序：删 CHECK ⇒ 删两列。**可逆**；但**已写入新列的窗口数据会随之丢失**（关联退回「无期限约束」= 本迁移之前的语义）⇒ 回滚前须确认无窗口数据依赖 |
| 索引 | **不加**（有效期窗口当前只在读侧逐条裁决，未做 SQL 下推过滤；加了索引反而制造 drift 面） |
| 与 #272 的重叠 | `backend/app/domain/models.py`（我：`DocumentEntityRelation` 两列 + CHECK；#272：`TermDictionary`）与 `_v14_ont04_support.py`（我：`validFrom/validTo` + `FIXED_NOW`；#272：`UNIT` 列）⇒ **同文件不同区块**；`models.py` 已用 `git apply --3way` 实测干净合并 |

## 4. 读侧消费方式（**默认不改既有行为**）

### 4.1 P1-05 `relation_access`（**只增不改**）

三个读入口新增**可选**参数 `validityAt: datetime | None = None`：

- `resolveEffectiveRelations(..., validityAt=None)`；
- `listAuthorizedRelations(..., validityAt=None)`；
- `countAuthorizedRelations(..., validityAt=None)`。

- **`validityAt=None`（默认）⇒ 不启用有效期过滤** ⇒ 既有调用方行为**逐条不变**；
- 给出时刻 ⇒ 只保留该时刻有效的关联（SQL 谓词与纯函数**同口径**）。

⚠️ **既有公开语义未改**：`relation_access` **不**默认过滤过期/未生效关联 ⇒
「过期关联仍能被检索侧看到」这一既有行为**保持不变**。

### 4.2 ONT-04 `object_knowledge_service`（读侧消费点）

```
_relationBasisStatus(row, catalog, version, today, now):
    1) 关联窗口已过（valid_to < now）  ⇒ EXPIRED           （不回落）
    2) 关联窗口未到（valid_from > now） ⇒ NOT_YET_EFFECTIVE（不回落）
    3) 其余（含两列皆空的存量行）      ⇒ 回落 _basisStatus(文档级)
```

- 新增 `_now()`（**UTC 带时区**）—— 与 `_today()`（文档级按**日**比较）分开：
  有效期窗口是 `TIMESTAMPTZ` ⇒ 必须按时刻比，且必须带时区
  （naive 与 aware 比较会抛 `TypeError`）；测试可 monkeypatch 固定时钟。
- **为何默认路径仍然变了**：只有「**关联行自己带窗口**」的行才会走 1)/2) 分支 ⇒
  存量行（两列皆空）走 3) ⇒ **与 0225 之前逐条一致**。
- **为何不默认剔除过期关联**：见 §1.3（避免「静默消失」，与文档级既有行为一致）。

### 4.3 写入口（本包**不做**）

`document_relation_extraction_service` / 人工维护入口**未改** ⇒ 现有写入路径**不会**填
`valid_from` / `valid_to` ⇒ 新写入的行默认「无期限约束」= 恒有效（与今天一致）。
**谁在何时消费窗口**：待 D02/D03 定义写入口（关系评审 / 撤销）后，再由写入口填窗口；
读侧能力**已就位**（`validityAt` + `_relationBasisStatus`），届时**无需再改读侧**。

## 5. 明确不做的事（YAGNI）

- ❌ 不改 P1-05 `relation_access` 的既有公开语义；
- ❌ 不给 `resolveEffectiveRelations` 加默认过滤；
- ❌ 不改 ONT-04 既有验收断言（`test_v14_ont04_knowledge_evidence.py` 的
  `test_t05_knowledge_separates_formal_candidates_and_basis_states` 逐条未动，仍绿）；
- ❌ 不改前端 DTO / 页面（依据状态枚举未变；过期原因已由 `basisReason` 承载）；
- ❌ 不做写入口、不做回填、不做索引、不改 `procurement_source_binding` 等其它表。
