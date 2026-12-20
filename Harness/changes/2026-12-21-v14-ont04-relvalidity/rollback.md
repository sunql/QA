# ONT-04 关系有效期 · Rollback / 恢复与对账

## 1. 触发条件

- 加列后 `document_entity_relation` 的写入 / 查询出现异常（约束冲突、迁移失败）；
- ONT-04 依据状态出现**误判**（把有效关联判成过期 / 未生效，或反之）；
- P1-05 检索侧关联过滤出现行为漂移（应保持不变的地方变了）。

## 2. 回退的三个层次（按「影响面从小到大」排序）

### 2.1 最轻：只回退**读侧**（不动 schema）

- 回退 `object_knowledge_service._relationBasisStatus` ⇒ 依据状态**只**由文档级推导
  （= 0224 之前的行为）；
- 回退 `relation_access` 三个入口的 `validityAt` 参数（默认 `None` ⇒ 本就不过滤）；
- ⇒ **schema 不动**、存量行不动、迁移号不动 ⇒ **无需回滚迁移**。

### 2.2 回退**迁移**（schema 级）

```bash
cd backend
DATABASE_URL=<目标库> .venv/bin/python -m alembic downgrade 0223
```

- `0224` 的 `downgrade` = 删 CHECK `ck_doc_rel_valid_range` ⇒ 删 `valid_to` ⇒ 删 `valid_from`；
- ⚠️ **后果（明确写清，不是静默删数据）**：
  - **已写入新列的窗口数据会随之丢失** ⇒ 关联退回「无期限约束」= **0224 之前的语义**
    （恒有效 / 由文档级推导）⇒ 读侧行为随之回到旧口径；
  - 因为**当前没有任何写入口填这两列**（本包只做读侧能力），实际上**现存行的两列皆空**
    ⇒ downgrade **不会丢失任何有效信息**；
  - downgrade 后 `alembic current` = `0223` ⇒ 后续迁移链回到 0223；
- 回滚后**必须**复核：`alembic heads` 仍是单 head、`alembic check` 无本包差异。

### 2.3 回退**代码**（本包整体）

```bash
git revert --no-edit <本包三个提交>   # 或回退到 b0f71b71 之前
```

- 本包**不改**既有表的既有列、不删表、不动数据 ⇒ 回退代码后库上多出的两列**无害**
  （ORM 不声明 ⇒ `alembic check` 会报 2 条 `remove_column` ⇒ 属**预期**，
  按 §2.2 的 `downgrade` 收尾即可）。

## 3. 恢复前后对账

| 项 | 恢复前（含本包） | 恢复后（回退读侧 / downgrade） | 判定 |
|---|---|---|---|
| `document_entity_relation` 列 | `valid_from` / `valid_to`（皆空 = 恒有效） | downgrade 后两列消失 | 语义等价（无数据丢失） |
| 存量关联的依据状态 | 回落文档级推导 | 回落文档级推导 | **逐条一致** |
| 带窗口的关联 | `EXPIRED` / `NOT_YET_EFFECTIVE` / `VERIFIED` | 回落文档级推导 | 差异**只在**写了窗口的行上 |
| `resolveEffectiveRelations` / `listAuthorizedRelations` | 默认**不**按有效期过滤 | 同前 | **行为不变** |
| 候选（未确认）关联 | 不参与正式判断 | 同前（P1-05 机制未动） | **行为不变** |
| `alembic heads` | 单 head `0224` | downgrade 后单 head `0223` | 链不断 |
| `ck_doc_rel_valid_range` | 在库 | 随 downgrade 删除 | 与 ORM 一致 |

## 4. 复测入口（恢复后应全绿）

```bash
cd backend
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pwd>@localhost:5434/qa_metadata_test_v14relvalid"
export TEST_NEO4J_URI=bolt://localhost:7688 MILVUS_TEST_DB_NAME=qa_v14relvalid
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_ont04_relation_validity.py \
  app/tests/unit/test_v14_ont04_query_contract.py \
  app/tests/unit/test_v14_p105_relation_fusion.py \
  app/tests/unit/test_v14_p105_relation_impact.py \
  app/tests/unit/test_v14_p105_relation_keys.py \
  app/tests/unit/test_v14_p105_security.py \
  app/tests/unit/test_orm_check_constraints.py \
  app/tests/unit/test_orm_schema_ssot.py \
  app/tests/integration/test_v14_ont04_knowledge_evidence.py \
  app/tests/integration/test_v14_ont04_instances.py \
  app/tests/integration/test_check_schema_drift.py
```

## 5. 遗留处理

- ⚠️ **迁移号**：**0224 由本包占用**（缺口线 2 原计划用 0224）
  ⇒ 后续线（缺口线 2 等）须从 **0225** 起顺延，且 **rebase 到本包之后**再开 PR；
  若本包最终**不上线**，缺口线 2 可继续用 0224（届时 `down_revision="0223"` 仍然正确）。
- **写入口未做**（本包只做读侧能力）⇒ 窗口何时被写入由 **D02/D03** 定义；
  在那之前所有新写入的关联两列皆空 ⇒ **恒有效**（= 既有行为）。
- **边界口径**（右闭 vs 文档级左闭右开）差**一个瞬间** ⇒ 若 D02/D03 决定改齐，
  只需改 `relation_validity.VALIDITY_END_IS_INCLUSIVE` **一个常量** + 一条用例。
- 本包**未部署生产**、**未放行流量**、**未代签 G1/G2/G3** ⇒ 生产侧无回滚动作。
