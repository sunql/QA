# P1-03.T04 第二批 验证记录

测试库：`postgresql+asyncpg://qa_user:<REDACTED>@localhost:5433/qa_metadata_test`
（`alembic_version` = `0211`），`TEST_NEO4J_URI=bolt://localhost:7688`。

## 1. 新增用例（`app/tests/integration/test_p103_t04_claim_evidence_binding.py`，10 passed）

| 组 | 用例 | 断言 |
|---|---|---|
| 多对多 | `test_one_claim_can_have_many_evidences` | 一个结论绑两条证据（一条 SUPPORTS + 一条 QUANTIFIES） |
| | `test_one_evidence_can_serve_many_claims` | **一条证据服务两个结论** |
| | `test_binding_is_idempotent` | 同一对重复绑定 ⇒ 只一行（`created=False`） |
| 未知引用 | `test_unknown_claim_rejected` | `CLAIM_NOT_FOUND` |
| | `test_unknown_evidence_rejected` | `EVIDENCE_NOT_FOUND` |
| | `test_unknown_role_rejected` | `UNKNOWN_ROLE` |
| 伪造引用 | `test_role_source_incompatible_rejected` | 数值角色绑文档出处 ⇒ `ROLE_SOURCE_INCOMPATIBLE` |
| | `test_cross_page_origin_rejected` | 跨页出处 ⇒ `CROSS_PAGE_REFERENCE` |
| | `test_origin_without_hash_rejected` | 出处无 `content_hash` ⇒ `UNVERIFIABLE_ORIGIN` |
| | `test_valid_bindings_are_accepted` | **对照组**：三类角色各有合法绑定；同角色幂等；换角色 ⇒ `ROLE_CONFLICT` |

★ 对照组那条很重要：**防止守卫把真的也拒了**（空集假绿的另一种形态）。

## 2. 开发期实测到的两处（已修）

1. **夹具缺 wiki 页**：`knowledge_claim.page_id` 有 FK 指向 `wiki_page` ⇒
   造结论必须先造页 ⇒ `_makePage` 辅助函数（且**幂等**：同页再建会撞
   `page_id` 唯一）。
2. ★ **守卫把「数值角色 + 文档来源」拒了 —— 这是守卫**正确**工作**，是**测试
   的前提写错了**（拿 WIKI_PAGE 证据去绑 QUANTIFIES 角色）⇒ 改测试用
   SQL_QUERY 证据。⇒ 再次说明：写「拒绝类」用例时必须配一条**对照组**，
   否则分不清是守卫拦对了还是夹具本身不成立。

3. **同对换角色的口径**：初版对「同一对已绑但角色不同」**静默返回旧绑定**
   ⇒ 调用方以为改了关系、实际没改（审计失真）⇒ 改为显式 `ROLE_CONFLICT`。

## 3. 迁移（0211）

| 场景 | 结果 |
|---|---|
| `alembic upgrade head`（0210 → 0211） | exit 0，`alembic_version` = 0211 (head) |
| `downgrade 0211 → 0210` | **exit 0** |
| `upgrade 0210 → 0211`（往返） | **exit 0** |
| 数据写入 | **无**（只建表/索引 ⇒ 不产生任何「看起来有依据」的绑定） |

结构：`claim_evidence(claim_id, evidence_id, role, created_time)` +
UNIQUE(claim_id, evidence_id) + 两个外键 `ON DELETE CASCADE`（⇒ 结论或证据被删，
绑定随之消失，不留孤儿）+ 两个索引。

## 4. 回归

| 套件 | 结果 |
|---|---|
| `test_p103_t04_claim_evidence_binding` + `test_evidence_api` / `test_evidence_acl` / `test_evidence_sql_hook` / `test_evidence_metric_result` | 见下 |

## 5. 静态检查

```
ruff check（claim_evidence_service / wiki_models / 0211 迁移 / 新测试）→ All checks passed
```

## 6. 边界

- **不改 `Evidence.claim_id`**：保留给旧读者；关联表是权威的多对多关系。
- **不回填**：存量证据与结论**不**自动产生绑定（那会是无依据的关系）。
- **绑定关系不参与可见性判定**（可见性仍由 P0-09 的求值器负责）。
- **只存 id 与角色**，不复制证据内容 ⇒ 不新增明文敏感数据落点。
