# 变更：v14-ont04-relvalidity（ONT-04 关系有效期窗口）

- **日期**：2026-12-21
- **作者**：Claude（ONT-04 关系有效期缺口执行体）
- **Phase**：V1.4 · 关闭 ONT-04 登记的真实阻塞第 3 条
- **状态**：可交接 ✅ / 可验收 ✅（隔离环境全绿） / **不可启用生产**（未部署、未签署）
- **关联变更**：
  - [ONT-04 对象实例与指标知识融合](../2026-12-20-v14-ont04/summary.md)（阻塞来源）
  - [P1-05 本体数据知识融合](../2026-12-17-v14-p105/summary.md)（关联生效判定 / 授权查询）
  - [ONT-03 治理与发布影响](../2026-12-17-v14-ont03/summary.md)（发布版本 / `base_release_id`）
  - [P1-04 C4 语义版本标识](../2026-12-20-v14-p104/summary.md)（本包**不**消费 C4）
- **迁移版本**：**`0224`**（`down_revision = "0223"`）—— `document_entity_relation`
  增 `valid_from` / `valid_to` 两列（**可空**）
- **基线**：rebase 后 `b0f71b71`（接线消费线 0223 已合入 main）

---

## 1. 需求

关闭 **ONT-04 归档 `summary.md` §「真实阻塞（登记，未实现）」第 3 条**：

> **P1-05 关系有效期 schema 缺口**（`valid_from/valid_to`）⇒ 归 D02/D03。

`document_entity_relation` 表缺 `valid_from` / `valid_to` ⇒ 依据的「生效状态」
只能靠文档状态 / 生效日**间接**推导，**无法按关联自身的有效期裁决**。

## 2. Recon 结论（只读核对，先于实现）

| 问题 | 结论 |
|---|---|
| P1-05 `relation_access` 现在怎么判「生效」？ | `resolveEffectiveRelations` 排除「文档已不存在」与「同三元组有未决候选」；`listAuthorizedRelations` 排除「文档不可见 / 密级不可见 / 实体类型不可见」⇒ **三处都没有有效期口径**（表里根本没有这两列） |
| ONT-04 的五态从哪拿有效期？ | `_basisStatus` **只**看文档级三件事（`status != ACTIVE` ⇒ `EXPIRED`；`effective_date > today` ⇒ `NOT_YET_EFFECTIVE`；无已发布版本 ⇒ `MISSING_BASIS`）；`CONFLICT` 由「同一三元组指向多份文档」判定；`UNAVAILABLE` 由检索异常降级 |
| 仓内最接近的既有约定？ | `ontology_binding_rows` / `ontology_binding_resolver._isEffective`：`valid_to IS NULL` 且 `valid_from <= now()`（`valid_from IS NULL` 视作已生效）；文档级 `filterDocumentHits`：`effective_date > effectiveAt` 剔除（左闭右开、只有起点） |
| **新增列后现有语义如何变化？** | **不变**。存量行（两列皆空）⇒ 「无期限约束」= 恒有效 ⇒ 回落既有文档级推导 ⇒ 依据状态**逐条一致**；`relation_access` 三个读入口**默认不启用**有效期过滤 |

## 3. 列语义约定（唯一定义：`backend/app/services/knowledge/relation_validity.py`）

| 条件 | 判定 | 含义 |
|---|---|---|
| `valid_from IS NULL` | 立即生效 | 无起点 |
| `valid_to IS NULL` | 长期有效 | 无终点 |
| **两者皆空** | **恒有效** | = 存量行语义（**零改写**） |
| `valid_to < now()` | **已过期** | `EXPIRED` |
| `valid_from > now()` | **尚未生效** | `NOT_YET_EFFECTIVE` |
| 其余 | 有效期内 | `EFFECTIVE` |

- 类型 `TIMESTAMPTZ`（`DateTime(timezone=True)`）；两列**可空**；
- CHECK `ck_doc_rel_valid_range` = `valid_to IS NULL OR valid_from IS NULL OR valid_to > valid_from`；
- **与 P1-05 的对应关系**：起点口径与 `ontology_binding_resolver._isEffective` 一致
  （`valid_from IS NULL` 视作已生效）；终点口径与「`valid_to IS NOT NULL` ⇒ 不生效」一致；
  ⚠️ **边界差一个瞬间**：本包取**右闭**（`valid_to == now` 仍有效），
  而仓内文档级 / P1-05 `design.md §4.1` 草案写的是「左闭右开」
  ⇒ 该差异由常量 `VALIDITY_END_IS_INCLUSIVE` **钉在一处**，D02/D03 可一常量改齐。

## 4. 读侧消费方式与**为何默认不改既有行为**

| 层 | 改动 | 为何不改既有行为 |
|---|---|---|
| `knowledge/relation_validity.py`（**新**，SSOT） | 纯函数 `evaluateRelationValidity` + SQL 谓词 `relationValidityPredicate` | 新模块，**不改**任何既有口径；一处定义多处消费 ⇒ **不建第二套** |
| `relation_access`（P1-05） | 三个读入口加**可选** `validityAt`（默认 `None`） | **只增不改**：默认不启用有效期过滤 ⇒ 既有调用方（`document_search` / `relation_inventory` / `relation_reconcile` 等）行为**逐条不变**；P1-05 既有公开语义未动 |
| `object_knowledge_service`（ONT-04） | 新增 `_now()` + `_relationBasisStatus()`：**先看关联窗口 → 再回落文档级推导** | 存量行（两列皆空）走回落路径 ⇒ **逐条一致**；过期关联**仍列出**并标 `EXPIRED`（不静默消失，与文档级既有行为一致）；**候选仍不参与正式判断**（P1-05 机制未动） |

**为何默认路径「看起来变了」但实际不变**：只有**关联行自己带窗口**的行才会走
「优先」分支 ⇒ 存量行走「回落」分支 ⇒ 与加列之前**逐条一致**。

## 5. 迁移号状态

| 项 | 值 |
|---|---|
| revision | **`0224`** |
| `down_revision` | **`"0223"`** |
| 链 | **0224 → 0223 → 0222 → 0221（单 head）** |
| `alembic heads` | `0224 (head)` ✔ |
| **0224 占用声明** | **0224 由本包占用**（缺口线 2 原计划用 0224 ⇒ 若其尚未开 PR，顺延到 0225+） |
| ⚠️ 编号变更史 | 最初写 `0225`/`down_revision="0222"`；接线消费线 **0223**（PR #271）先行合入 main（`b0f71b71`）⇒ `0222` 出现两个下游 ⇒ 两个 head ⇒ 已 `git mv` 改为 `0224`/`"0223"`（**不伪造不存在的迁移**） |
| 复跑条件 | 本包合入后，后续迁移线须 **rebase 到本包之后**再开 PR（迁移号顺延 + `down_revision` 指向当时最高号） |

## 6. 实现要点

| 文件 | 职责 |
|---|---|
| `backend/alembic/versions/0224_relation_validity_window.py`（新） | 加两列 + CHECK；零数据写入；可逆 |
| `backend/app/services/knowledge/relation_validity.py`（新） | **唯一**有效期判定口径（纯函数 + SQL 谓词 + 时区归一） |
| `backend/app/domain/models.py` | `DocumentEntityRelation` 增 `valid_from` / `valid_to`（可空 + comment）+ `ck_doc_rel_valid_range` |
| `backend/app/services/knowledge/relation_access.py` | **只增不改**：三入口加可选 `validityAt` |
| `backend/app/services/object_knowledge_service.py` | `_now()` + `_relationBasisStatus()`（优先窗口 / 回落文档级） |
| `backend/app/tests/unit/test_v14_ont04_relation_validity.py`（新） | 13 例纯函数单测（四态 + 边界 + 时区 + 不混同） |
| `backend/app/tests/integration/test_v14_ont04_knowledge_evidence.py` | **加** 1 例（真实 PG + 完整 API 链路）；既有断言**一字未改** |
| `backend/app/tests/integration/_v14_ont04_support.py` | `seedRelation` 增可选 `validFrom`/`validTo`；新增 `FIXED_NOW` |

## 7. 测试摘要

- **本包新增**：单测 **13 例** + 集成 **1 例**（五种情形全覆盖）。
- **受影响既有套件回归**：ONT-04（`instances` / `knowledge_evidence` / `query_contract`）
  + P1-05 关系四套件 + ORM/CHECK/schema 漂移三守卫 + 关系相关集成五套件
  ⇒ **190 passed，退出码 0**（rebase 后重跑同结果）。
- `alembic upgrade` / `downgrade 0223` / `upgrade head` 实跑通过；`alembic heads` 单 head。
- `ruff check`（本包 7 个文件）**All checks passed!**；`git diff --check` 无输出。
- 详见 `verification.md`。

## 8. CI 基线

- **未新增 `integration/` 测试文件** ⇒ integration 分片归属（排序后下标 mod 4）**不变**
  ⇒ **无需重算 CI 基线**。
- 新增 **1 个 `unit/` 文件** ⇒ unit 分片按**路径 sha256 哈希** ⇒ 不移动其它文件
  ⇒ **无需重算**。
- 既有 integration 文件 `test_v14_ont04_knowledge_evidence.py` 用例数 **+1**
  ⇒ 该分片的**用例计数**会变 ⇒ **由 B03 在本批全部包合入后统一重算一次**
  （本包不单独重算）。

## 9. 安全审查（自查口径）

| 级别 | 项 | 处置 |
|---|---|---|
| CRITICAL/HIGH | 无 | — |
| MEDIUM | 有效期窗口可能让「本应可见」的关联被判过期 | 判定**只影响展示状态**，不改可见性（过期关联仍列出、仍可回查原文）⇒ 不扩大也不缩小可见面 |
| MEDIUM | `valid_to`/`valid_from` 被写入未来/过去时刻 | 本包**不提供写入口** ⇒ 现有写入路径不会填这两列；将来由 D02/D03 负责写入口的校验与授权 |
| — | 越权 / 注入 | 本包**只读**；新增的是两个可空列与一个纯函数判定；SQL 谓词只做 `IS NULL` / 比较，**无字符串拼接** |
| — | 外部副作用 | 无（不催交、不发消息、不写 ERP、不建任务、不部署生产） |

## 10. 真实阻塞（登记，未消除）

1. **写入口未做**：现有写入路径**不会**填 `valid_from`/`valid_to`
   ⇒ 新写入的关联恒为「无期限约束」= 恒有效（= 既有行为）。
   **归 D02/D03**（何时填窗口、撤销语义、是否回填、谁有权写）。
2. **P1-05 检索侧仍不按有效期过滤**（默认 `validityAt=None`）
   ⇒ 过期关联仍会被检索侧看到（**既有行为保持**）⇒ 若要改，属 P1-05 口径变更，
   需另立包评估（会影响既有检索结果）。
3. **边界口径差异一个瞬间**（右闭 vs 文档级左闭右开）⇒ 待 D02/D03 确认后一常量对齐。
4. **`0224` 号段**：后续迁移线须顺延并 rebase 到本包之后。
5. **生产未验**：生产 THBI 绑定、真实业务语料下的依据状态 **unknown**（不可得）。
6. **G1 / G2 / G3 未签署**（本包不代签）；**未部署生产 / 未放行流量 / 未 push / 未开 PR / 未合并**。

## 11. 附：交接结论

| 结论 | 判定 | 理由 |
|---|---|---|
| **能否交接** | **是** | 六件套齐备；口径、列语义、迁移号、复跑条件、测试命令可复算；真实阻塞逐条写明归属 |
| **能否验收** | **是（隔离环境）** | 190 例全绿、退出码 0；`alembic heads` 单 head；up/down/up 实跑通过；`ruff` / `git diff --check` 通过 |
| **是否可启用生产** | **否** | 未部署、未签署；且写入口未做 ⇒ 窗口无人生成 ⇒ 启用价值为零（读侧能力就位，等 D02/D03 的写入口） |

**已复用**：P1-05 `relation_access`（授权 / 生效 / 未决候选）、ONT-04 依据状态五态、
A03 证据信封、仓内既有「已生效」口径（`ontology_binding_resolver`）。
**实际修改**：两列 + 一个 CHECK、一个新的有效期口径模块、P1-05 的三个可选参数、
ONT-04 的依据状态判定顺序。
