# ONT-04 关系有效期 · Baseline（V1.4 · 关闭 ONT-04 阻塞 #3）

- **日期**：2026-12-21
- **分支 / worktree**：`fix/v14-ont04-relvalidity` @ `.worktrees/v14-relvalid`
- **开工基线 commit**：`cde0237b`（= 开工时的最新 main）
- **⚠️ rebase 后基线**：`b0f71b71`（接线消费线 **0223** 已合入 main）；
  **最终迁移号 = `0225`**（`down_revision="0224"`，0224 归缺口线 2 / PR #272），
  迁移号变更史见 §4
- **工作区状态（开工前）**：clean
- **包名**：`2026-12-21-v14-ont04-relvalidity`
- **任务来源**：ONT-04 归档 `summary.md` §「真实阻塞（登记，未实现）」第 **3** 条
  —— 「P1-05 关系有效期 schema 缺口（`valid_from/valid_to`）⇒ 归 D02/D03」

## 1. 已读上下文

- `Harness/rules/测试规范.md`（真实 PG + 完整 API 链路 + 禁 sqlite；integration 分片按
  「排序后下标 mod 4」⇒ **新增 integration 文件需重算 CI 基线**；unit 分片按路径哈希
  ⇒ **新增 unit 文件不需重算**）
- `Harness/agents/owner.md`、`CLAUDE.md`（项目 CLAUDE.md + 全局规则）
- 同主题归档：
  - `2026-12-20-v14-ont04/`（ONT-04 对象实例与指标知识融合；`summary.md` §3 数据模型变更、
    §「真实阻塞」第 3 条；`design.md` §5 依据状态五态；`tasks.md` T05）
  - `2026-12-17-v14-p105/`（P1-05 本体数据知识融合；`design.md` §4.1 迁移草案
    —— 含 `valid_from/valid_to` 列的**草案**；`tasks.md` T04 / C05 有效期边界）
  - `2026-12-17-v14-ont03/`（ONT-03 治理与发布影响；发布版本 / `base_release_id`）
  - `2026-12-20-v14-p104/`（P1-04 C4 语义版本标识；本包**不**消费 C4）
- 代码：`backend/app/domain/models.py`（`DocumentEntityRelation`）、
  `backend/app/services/knowledge/relation_access.py`（P1-05 生效判定 / 授权查询）、
  `backend/app/services/object_knowledge_service.py`（ONT-04 依据状态五态）、
  `backend/app/services/ontology_binding_rows.py` + `ontology_binding_resolver.py`
  （仓内既有「已生效」口径：`valid_to IS NULL` 且 `valid_from <= now()`）

## 2. Recon 结论（本包开工前的**只读**核对结果）

### 2.1 P1-05 `relation_access` 现在怎么判「生效」

| 读入口 | 过滤了什么 | 是否看有效期 |
|---|---|---|
| `resolveEffectiveRelations` | 文档已不存在；同三元组仍有 **PENDING 候选**；键大小写归一 | **否**（表里根本没有有效期列） |
| `listAuthorizedRelations` / `countAuthorizedRelations` | 文档存在 + `ai_context_enabled` + 密级可见 + 实体类型白名单 | **否** |
| `assertNoPendingCandidate` | 写入口：同三元组有未决候选 ⇒ 409 | 否 |

⇒ **P1-05 的 `relation_access` 里没有任何有效期口径可复用**；仓内最接近的既有约定在
`ontology_binding_rows` / `ontology_binding_resolver._isEffective`
（`valid_to IS NULL` 且 `valid_from <= now()`，且 `valid_from IS NULL` 视作已生效），
以及 `filterDocumentHits` 的**文档级**规则（`catalog.effective_date > effectiveAt` ⇒ 剔除，
即「左闭右开、只有起点」）。

### 2.2 ONT-04 的五态现在从哪拿有效期

`object_knowledge_service._basisStatus` **只**看文档级三件事：

1. `document_catalog.status != ACTIVE` ⇒ `EXPIRED`；
2. `document_catalog.effective_date > today` ⇒ `NOT_YET_EFFECTIVE`；
3. 无已发布版本 ⇒ `MISSING_BASIS`；
   否则 `VERIFIED`。

`CONFLICT` 由「同一 (entityType, entityKey, relationType) 指向多份文档」判定；
`UNAVAILABLE` 由检索异常降级。⇒ **五态彼此可区分，但完全没有「关联自身有效期」这一维**。

### 2.3 新增列后，现有语义如何变化

| 场景 | 0224 之前 | 0224 之后 |
|---|---|---|
| 存量行（`valid_from` / `valid_to` 皆 NULL） | 恒按文档级推导 | **完全相同**（回落路径，无期限约束 = 恒有效） |
| 新写入带窗口的关联 | 无法表达 | 按**关联自身**窗口裁决（优先于文档级） |
| P1-05 `resolveEffectiveRelations` / `listAuthorizedRelations` | 不过滤有效期 | **默认仍不过滤**（新增 `validityAt` 可选参数，默认 `None`） |
| ONT-04 依据状态 | 只由文档级推导 | **优先**关联窗口，**回落**文档级推导 |

⇒ **结论：新增列对既有行为零改变**（存量行零改写 + 默认路径不变）。

### 2.4 与 P1-05 的口径对应关系（唯一判定来源）

| 判定点 | 本包口径 | 仓内既有对照 |
|---|---|---|
| 起点 | `valid_from IS NULL` ⇒ 立即生效；`valid_from > now` ⇒ 尚未生效 | `ontology_binding_resolver._isEffective`：`valid_from IS NULL` 视作已生效 ✔ 同 |
| 终点 | `valid_to IS NULL` ⇒ 长期有效；`valid_to < now` ⇒ 已过期 | `ontology_binding_resolver`：`valid_to IS NOT NULL` ⇒ 不生效 ✔ 同 |
| 边界（终点那一瞬间） | **右闭**（`valid_to == now` 仍有效） | 文档级 / P1-05 `design.md §4.1` 草案写的是「左闭右开」⇒ **差一个瞬间**（已登记，见 `design.md` §4） |

## 3. 真实缺口（复现结论）

1. `document_entity_relation` 表**没有** `valid_from` / `valid_to` ⇒ 关联的「有效期」
   只能靠文档状态 / 生效日**间接**推导，无法按关联自身裁决（ONT-04 阻塞 #3）。
2. 仓内**没有**第二处「关联有效期」判定 ⇒ 本包必须先立**唯一**口径
   （`knowledge/relation_validity.py`），再由读侧消费 ⇒ 不建第二套。
3. 迁移号冲突风险：开工时 main 的唯一 head 是 `0222`；`0223`（接线消费线 #271）
   与 `0224`（缺口线 2 / PR #272）**当时尚未合入** ⇒ 本包最初写 `0225` / `down_revision="0222"`。

## 4. ⚠️ rebase 与**迁移号变更史**（最终 = **`0225`**）

| 时点 | main head | 迁移链 | 本包迁移 |
|---|---|---|---|
| 开工 | `cde0237b` | 0222 → 0221 | `0225`（`down_revision="0222"`） |
| rebase #271 后 | `b0f71b71`（#271 合入 0223） | 0223 → 0222 → 0221 | `0224`（`down_revision="0223"`） |
| **最终（#272 占用 0224 后）** | `b0f71b71`（**#272 未合**） | **0225 → 0224（#272）→ 0223 → 0222 → 0221** | **`0225`**（`down_revision="0224"`） |

- **第一次改号**（0225 → 0224）：接线消费线 **0223**（PR #271）先行合入 main
  ⇒ 若 `0225` 仍指向 `0222`，链上会出现「0222 有两个下游（0223 / 0225）」
  ⇒ **两个 head**，`alembic upgrade head` 直接失败。
- **第二次改号**（0224 → **0225**）：缺口线 2 **PR #272**
  （`0224_term_dictionary_review.py`，`revision="0224"` / `down_revision="0223"`）
  **已开 PR 且 CI 在跑** ⇒ 0224 **归 #272**（它已在 CI，改号要重跑整轮 CI，
  代价不成比例）⇒ 本包让号到 **0225**、`down_revision = "0224"`。
- **不伪造不存在的迁移**：没有新建任何占位迁移，也没有跳过 0223 / 0224。
- ⚠️ **⚠️ 编排顺序（不是缺陷）**：本分支基线上**没有 0224**（#272 未合入 main）
  ⇒ 本地 `alembic upgrade head` / `alembic heads` 会**断链**
  （`KeyError: '0224'`；仓内 `_findHead` 报 `heads=['0223','0225']`）。
  ⇒ **复跑条件**：**#272 先合入 main** ⇒ 本分支 rebase 到含 0224 的 main
  ⇒ 再跑全套（届时 `alembic heads` = **`0225 (head)`** 单 head）。
  ⇒ 本包在 #272 未合期间**改用静态校验**（AST 字面量 / 语法 / ORM 一致性 /
  表名与 CHECK 一致 / ruff），并在**临时放入 #272 的真实迁移文件**的条件下
  实测了 upgrade → downgrade → upgrade（见 `verification.md` §2）。
- rebase **无冲突**（#271 改的是 `ontology_service` / 执行上下文语义）。
  与 **#272** 的重叠面：`backend/app/domain/models.py`（我加 `DocumentEntityRelation`
  两列 + CHECK；#272 改 `TermDictionary`）与
  `backend/app/tests/integration/_v14_ont04_support.py`（我加 `validFrom/validTo`
  夹具参数 + `FIXED_NOW`；#272 加 `UNIT` 列）⇒ **同文件不同区块**，
  已用 `git apply --3way` 实测 **models.py 干净合并**（见 `verification.md` §2）。

## 5. 起始环境

- 真实 PG（专用库 `qa_metadata_test_v14relvalid` @ `localhost:5434`）—— **禁用 5433**；
- Neo4j `bolt://localhost:7688`（**禁用 7687**）；Milvus 逻辑库 `qa_v14relvalid`
  （不需要真实 Milvus ⇒ 指向死端口 `http://127.0.0.1:19531`）；
- 后端测试**串行**（`python3 /tmp/qa_pytest_lock.py …`）。
