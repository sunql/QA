# A03 · V1.4 —— 回退（rollback）

> 任务书 §6：「关闭新增导出引用入口，保留原证据行及授权回查。」
> **回退优先用开关**（秒级、无数据动作）；迁移回退需人工处置（见 §3）。

---

## 1. 一级回退：关开关（**推荐**，零数据动作）

| 开关 | 默认 | 回退动作 | 效果 |
|---|---|---|---|
| `V14_A03_BINDING_MODE` | `legacy` | 置 `legacy`（或删掉该环境变量） | ① 不再写「结论 ↔ 证据」绑定行；② 不再落文档型证据；③ 导出件不再带「引用」块；④ chat 多步不再把步骤号放进执行上下文（证据行 `step_id` 回到 NULL = 旧行为） |
| `V14_A03_BINDING_MODE_CHAT` / `_DOC_QA` / `_WIKI` | 未设 | 单独置 `legacy` | 逐入口回退 |

**回退后仍然保留**（任务书要求「保留原证据行及授权回查」）：

- 已落的 `evidence` 行（含资产 / 版本 / 片段 / 原件指针 / 定位符）**不删** ⇒
  `GET /api/v1/evidences/{id}/target` 仍能按绑定版本回查原件；
- 已落的 `claim_evidence` 行**不删** ⇒ 结论↔证据关系仍可查（只是不再新增）；
- `/api/v1/documents/{key}/preview/anchor` 的 `locator` 加性字段**保留**
  （纯读侧加字段，回退开关不影响它）；
- `EvidenceTargetRead.reason` 加性字段**保留**。

⇒ **回退只停「新增」，不停「回查」**。

## 2. 回退演练（已执行，见 `verification.md` §6）

```bash
# ① candidate 态下导出件带引用块
cd backend && V14_A03_BINDING_MODE=candidate python -m pytest -q \
  app/tests/integration/test_v14_a03_citation_export_and_revoke.py
# ② 切回 legacy ⇒ 导出件不带引用块、绑定不写、文档证据不落
cd backend && V14_A03_BINDING_MODE=legacy python -m pytest -q \
  app/tests/integration/test_v14_a03_binding_pipeline.py \
  app/tests/integration/test_v14_a03_citation_export_and_revoke.py
```

## 3. 二级回退：迁移 0220 的 downgrade

```bash
cd backend && python -m alembic downgrade 0219
```

⚠️ **downgrade 不静默删数据**：若存在 `claim_evidence.claim_id IS NULL` 的
「问答结论」绑定行，迁移会 `RAISE EXCEPTION` 并提示人工处置 ⇒
**必须先**由业务侧确认这些行可弃（它们只是「答案 ↔ 证据」的关联，不含原文）。

人工处置 SQL（**只读核对**，不要直接跑 DELETE）：

```sql
-- 看有多少问答结论绑定行、分布如何
SELECT session_id, execution_id, step_id, count(*)
FROM claim_evidence
WHERE claim_id IS NULL
GROUP BY 1, 2, 3
ORDER BY 4 DESC
LIMIT 50;
```

`downgrade` 的实际动作：

1. `claim_id IS NULL` 的行存在 ⇒ **报错停止**（要求人工处置）；
2. `claim_id` 改回 NOT NULL；
3. 删 `ix_claim_evidence_session_id` 索引与 `session_id` 列。

⚠️ **不可回退的部分**：`evidence` 表的新增列（0218）与本包写入的证据行
**保留**（回退不影响它们；`EvidenceTargetRead.reason` 与锚点 `locator` 依赖
0218 的列）。

## 4. 代码级回退（不建议）

按提交倒序 revert 即可（每个提交是一个可独立回退的语义单元）：

| 提交 | 内容 | 回退后 |
|---|---|---|
| `feat(p1-03): A03.01 · V1.4 结论↔证据绑定在生产链路接通…` | 迁移 0220 + 绑定接线 + 步骤号 + 文档证据落库 | 回到「机制存在但生产不可达」 |
| `feat(p1-03): A03.02–A03.04 …`（导出引用块 / 原因码 / 锚点 locator） | 导出件引用块 + 回查原因码 + 锚点定位符 | 导出件回到「丢弃引用」（V1.3 缺口 G1 复现） |

⚠️ 代码级回退**不删数据** ⇒ 已落的证据行与绑定行仍在库里（不影响查询，
但 `buildClaimMap` 会读不到已回退的代码路径）。

## 5. 回退**不覆盖**的边界

| 项 | 原因 |
|---|---|
| 已落库的历史证据行 / 绑定行 | 任务书要求「保留原证据行及授权回查」 |
| 已交付的导出 PDF | 离线件，**收不回**（A03-C04 口径：不得宣称能收回已离线下载的文件） |
| 密级 / 撤权判定 | 本包**未改**任何权限判定 |
