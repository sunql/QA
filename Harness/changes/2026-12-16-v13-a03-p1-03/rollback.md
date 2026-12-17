# A03 · P1-03 逐结论证据与原文回查 —— 回退（rollback）

> 分支 `feat/v13-a03-p1-03` · 代码 `be61b3fa`（代码）+ `8391549c`（回退演练） · 迁移 `0218`（down_revision `0217`）

---

## 1. 回退口径（任务书 §6）

> 停用新增预览和写适配，保留快照。旧数据缺证据明确标未知。

| 对象 | 回退动作 | 保留 |
|---|---|---|
| 新增**预览**面（`GET /evidences/{id}/target`） | **停用**（路由下线 / 开关关） | 旧面 `/documents/{key}/source?versionId=` **不动** |
| 新增**写**适配（`persistDocumentEvidence`） | **停用**（不调用；本包**未**接入任何生产写路径 ⇒ 天然可停） | 既有 SQL / 指标 / wiki 页证据落库**不动** |
| 迁移 0218 的 6 + 2 列 | **不删**（保留快照） | 存量行 NULL = **未知** |
| 版本维可见性复核（`_citationVersionsUnverifiable`） | 可单独关（回到文档级复核） | 旧路径逐字保留 |

**回退不删数据**：0218 只加列、不回填 ⇒ 回退只需停用新面，
列与数据留在库里（读出来是 NULL / 已有值，不影响旧逻辑）。

---

## 2. 回退演练（已实跑）

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p103_v13_a03_rollback.py
→ 4 passed in 5.22s（exit 0）
```

| 判据 | 实测 |
|---|---|
| 停用新增预览：无信封的存量行 | **404**（不是 500；不回显任何原件指针；**不兜底到最新版**） |
| 停用新增写适配：旧数据缺证据 | 6 个新列全 NULL ⇒ **明确标未知**（`resolveEvidenceTarget` 返回 `versionId=None` / `originalPointer=None`） |
| 保留快照 | 版本 / 原件指针 / 定位符在回退后**仍可读**（回退 ≠ 清数据） |
| 旧路径不受影响 | `/documents/{id}/source` 仍按 200 / 404 / 503 三档，**非 500、非 403** |

---

## 3. 代码级回退路径（若需彻底下线）

```bash
# 1) 停用新预览端点（最小改动：摘掉路由注册）
#    backend/app/api/v1/evidences.py → 删除 getEvidenceTarget 的 @router.get 装饰块
# 2) 停用版本维复核
#    backend/app/services/history_visibility.py → _citationsUnverifiable 末尾
#    改回 `return not documentIds.issubset(accessible)`
# 3) 停用写适配（若已接入）
#    不调用 app.services.document_evidence_service.persistDocumentEvidence
```

⚠️ **不要**执行 `alembic downgrade 0217`：那会**删掉**已写的证据信封
（资产/版本/片段/原件指针/定位符）⇒ 不可逆地丢失「当时指哪一份原件」。
回退优先**停用面**、保留数据。

（`alembic downgrade 0218` 仅在**从未写过任何信封行**的库上安全；本包的
隔离测试库写过 ⇒ 不执行。）

---

## 4. 迁移级回退（仅限「无信封数据」的库）

```bash
cd backend && .venv/bin/python -m alembic downgrade 0217
```

- 删列：`evidence.{asset_id, version_id, segment_id, original_pointer, step_id, locator}`
  与 `claim_evidence.{execution_id, step_id}`；
- 删索引：`ix_evidence_version_id` / `ix_evidence_asset_id` /
  `ix_claim_evidence_execution_id`；
- **数据不可逆**：这些列上的值（版本、片段、原件指针、定位符）会丢失。

⚠️ **0217（D04 的迁移）在本分支是逐字携带的** ⇒ 本地 downgrade 到 0217
需要 D04 的 0217 已应用；**跨线回退顺序**：先 A03（降 0218）→ 再 D04（降 0217）。

---

## 5. 兼容性红线（回退也不得破坏）

| 红线 | 说明 |
|---|---|
| `Evidence.claim_id` 不动 | 旧读者照旧 |
| 7 个拒绝原因码不动 | 0211 的稳定契约 |
| `/documents/{key}/source` 三档语义不动 | 403 / 404 / 503 |
| 文档级密级复核不动 | 撤权面归 D 线 |
| 旧数据缺证据 ⇒ **未知** | 不得默认「当前版」 |
