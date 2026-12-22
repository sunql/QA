# V1.5 INT-02 · 回退步骤与结论

> 原则：**禁止以删除生产历史的方式回滚**。
> 本包**没有任何**删除 `semantic_release` / `knowledge_draft_change` 行的代码路径；
> 版本回退一律走**副本式**（既有 `semantic_release_service.rollback`）。

## 1. 本包引入的「可回退面」

| 面 | 变更 | 回退方式 | 是否删历史 |
|---|---|---|---|
| 迁移 | `0226`（2 张新表 + 关联唯一索引降级） | `alembic downgrade 0225` | ❌ 不删 `semantic_release` / 关联行 |
| 关联唯一索引 | `uq_doc_rel_document_entity`（唯一）→ `ix_doc_rel_document_entity`（普通）+ `uq_doc_rel_unbounded`（部分唯一） | `downgrade` 还原唯一索引 | ❌ 若已存在「同键多条关联」⇒ **响亮失败**（不静默删数据） |
| 草稿层 | `knowledge_draft_change` 表 + 服务 + 路由 | 关开关（`ENABLE_KNOWLEDGE_DRAFT=false`）⇒ 路由 404；再 `downgrade` 删表 | ⚠️ 删表会**丢草稿** ⇒ 回退前先导出 |
| 投影层 | `release_projection_state` 表 + 服务 | 关开关 + `downgrade` 删表 | ⚠️ 删表会**丢投影记账** ⇒ 回退前先导出 |
| 有效期口径 | `VALIDITY_END_IS_INCLUSIVE`：`True` → `False` | 改常量回 `True`（**单点**） | ❌ 不删数据 |
| 直写守卫 | 4 个写入口加「有草稿 ⇒ 409」 | 撤掉守卫调用 | ❌ 不删数据 |
| 区间冲突拒绝 | 关联写入口加重叠判定 | 撤掉判定 | ❌ 不删数据 |

## 2. 回退步骤（按场景）

### 2.1 场景 A：只想**停用**新能力（不动数据，**首选**）

```bash
# 1) 关新入口（草稿路由整组 404；既有直写路径行为回到本包之前）
#    在部署环境变量里：ENABLE_KNOWLEDGE_DRAFT=false
# 2) 重启后端（路由注册在启动期）
```

- **不需要**回滚迁移；
- **不需要**动任何数据；
- 已建的草稿**保留**在 `knowledge_draft_change`（历史不删）⇒ 事后可查、可复盘。

### 2.2 场景 B：回退**迁移**（结构回退）

```bash
cd backend
export DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15c"
.venv/bin/python -m alembic current           # 期望 0226 (head)
.venv/bin/python -m alembic downgrade 0225
.venv/bin/python -m alembic upgrade head       # 演练往返
```

⚠️ **不静默删数据**（已实跑验证，见 `verification.md §3`）：
- 若库里存在「同一 (文档, 实体, 关系类型) 多条关联」（本包放开的场景）⇒
  还原唯一索引时 PG **建索引失败** ⇒ alembic 退出码 ≠ 0 ⇒
  **响亮失败**，需要业务先裁决保留哪一条；
- `knowledge_draft_change` / `release_projection_state` 的行会随表删除
  ⇒ **回退前先导出**（`COPY ... TO STDOUT CSV`）。

⚠️ **前置**：本包**不放行生产** ⇒ 生产库当前**没有** 0226 的结构，
因此生产无需（也不应）执行 `downgrade`。

### 2.3 场景 C：回退**已发布**的版本（业务回退）

**不删历史**、不复活 ARCHIVED 行 ⇒ 用既有的**副本式回滚**：

```http
POST /api/v1/semantic/releases/{releaseId}/rollback
{"version": "<新的版本号>", "note": "INT-02 恢复演练"}
```

- 以目标历史版本为源**新建**一份 DRAFT → VALIDATED → ACTIVE；
- 新副本的 `manifest_hash` 与源**逐字相同** ⇒ 回滚 = 回到那个内容；
- 同作用域原有的 ACTIVE 在**同一事务**里归档 ⇒ 不存在「两个 ACTIVE」的窗口；
- 旧行保持 ARCHIVED（**历史不删**、审计里「曾经下线」的事实不丢）。

⇒ 回退后**当前权限不回退**：回滚只换**快照**，不动授权表、不动撤权记录；
撤权是**独立**的事实（`acl_service` / 角色快照），回退不会把它恢复。

### 2.4 场景 D：回退**投影**（派生面滞后）

投影**不是**权威版本 ⇒ 投影失败**不需要**回滚发布：

```http
POST /api/v1/knowledge-drafts/releases/{releaseId}/projections/replay
{"targets": ["DOCUMENT_RELATION", "GRAPH", "VECTOR"]}
```

- 逐目标记账（`PENDING` / `OK` / `FAILED` + `attempts` + `last_error`）；
- 按 `manifest_hash` 核对 ⇒ **幂等、不重复**；
- 一个目标失败**不阻断**其它目标。

## 3. 回退后的对账（必须逐项核）

| 对账项 | 方法 | 期望 |
|---|---|---|
| 版本指针 | `SELECT id, version, status FROM semantic_release ORDER BY id` | 回退后**恰好一条** ACTIVE；历史行仍为 ARCHIVED（**不删**） |
| 快照内容 | 新 ACTIVE 的 `manifest_hash` | 与回滚目标的 `manifest_hash` **逐字相同**（副本式 ⇒ 内容一致） |
| 投影状态 | `GET /api/v1/knowledge-drafts/releases/{id}/projections` | 全部 `OK`（或明确列出 `FAILED` 的目标与原因） |
| 权限 | 撤权记录 / 角色快照 | **不回退**（撤权独立于快照） |
| 业务结果 | 同一快照下的问答 / 查询 | 与回滚目标版本**一致** |
| 审计 | `audit_log` 的 `semantic_release` 行 | 保留 CREATE / UPDATE / 阻断记录（**不删**） |

## 4. 停止条件（越权 / 泄露 / 业务写入）

- 出现**越权**（草稿/发布绕过权限）或**泄露**（非管理员拿到草稿内容）
  ⇒ 立即 `ENABLE_KNOWLEDGE_DRAFT=false`（场景 A）⇒ 再排查；
- 出现**业务写入**（本包不写任何业务库）⇒ 立即停止受影响路径并上报；
- 撤权**不回退**、审计**不删** ⇒ 任何回退动作都不得触碰这两者。

## 5. 回退演练结论

- **迁移演练**（`tools/migration_drill.sh`）：`upgrade → downgrade → upgrade` 往返通过；
  存量行**零改写**；多版本冲突时 `downgrade` **响亮失败**（退出码 1）⇒
  **未静默删数据** ⇒ 详见 `verification.md §3`。
- **版本回退演练**：见 `verification.md §4`（副本式回滚，历史保留）。
- **投影重放演练**：见 `verification.md §5`（失败记账 → 重放 → `OK`，且**不重复**）。
