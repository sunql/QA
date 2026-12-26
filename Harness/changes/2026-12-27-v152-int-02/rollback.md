# V1.5.2 INT-02 · 回退与恢复操作

> 本包**未部署生产**、**未 push/开 PR/合并**。以下操作面向隔离环境与后续发版窗口；
> **禁止删除历史版本 / 禁止删除审计**。

## 1. 代码回退（本分支）

- 本包改动在 `feat/v152-c1` 本地提交；未合并时直接弃用分支即可（无共享状态）。
- 若已合并到候选分支：回退相应提交；注意 **迁移 0233 必须先走 §2 的 downgrade**（或保留新列/约束向后兼容，见 §2.3）。

## 2. 数据库迁移 0233 回退

```bash
# 仅对隔离/测试库（qa_metadata_test*）；绝不可指向生产未授权库
cd backend
DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_c1" \
  .venv/bin/python -m alembic downgrade 0232
```

- downgrade 会：还原 `ck_release_projection_state_target`（去 `SEMANTIC_RELATION`）、删 `source_digest`/`object_keys` 两列、还原 `knowledge_draft_change` 的 `target_kind`/`status` CHECK、删 `release_id` 列与索引/FK。
- **不静默删数据**：若库中已有 `SEMANTIC_RELATION` target 的投影行、或 `target_kind='SEMANTIC_RELATION'`、或 `status='REVOKED'` 的草稿行 ⇒ PG 还原旧 CHECK **响亮失败**。
  - 处置：先导出并业务裁决这些草稿/投影行（不擅自 DELETE），清理/归档后再执行 downgrade。
- 演练脚本：`Harness/changes/2026-12-27-v152-int-02/tools/migration_drill_0233.sh`（隔离库专用，见 `verification.md`）。

## 3. 运行时开关（停用/恢复发布）

| 动作 | 操作 | 效果 | 恢复 |
|---|---|---|---|
| **暂停发布 / 关闭草稿写面** | `ENABLE_KNOWLEDGE_DRAFT=false`（默认即 false） | `/api/v1/knowledge-drafts` 整组不注册（404）；现有 ACTIVE 发布、问答读版本、语义发布 rollback 不变 | 改回 `true`（需重启/清 Settings 缓存） |
| 关闭语义发布 | `ENABLE_SEMANTIC_RELEASE=false` | 语义发布其余入口按既有开关行为 | 改回 true |
| 单个投影执行器断开 | `release_projection_service.unregisterProjector(target)`（运维/测试切口；无 env 开关） | 重放该目标记 `PENDING` + 原因，**不报成功** | `resetProjectors()` 或重启进程 |
| **回退发布指针** | `POST /api/v1/semantic/releases/{previousReleaseId}/rollback`（副本式，version 新） | 新副本 ACTIVE，当前 ACTIVE 归档；**历史行全部保留**；**不改授权/撤权表** | 再次 rollback 到目标版本 |
| 重放投影 | `POST /api/v1/knowledge-drafts/releases/{releaseId}/projections/replay`（body 可选 `targets`） | 失败可重试；重复重放幂等（同 `(release,target)` 一行；执行器 MERGE/只补缺失） | — |

## 4. 恢复步骤（发布回滚 + 投影重放）

1. 暂停草稿发布（`ENABLE_KNOWLEDGE_DRAFT=false`）。
2. 记录当前 ACTIVE `semantic_release.id/version/manifest_hash` 与 `release_projection_state`。
3. 调用回滚到**上一完整发布**（`POST /api/v1/semantic/releases/{上一完整releaseId}/rollback`，新 version）⇒ 得到副本 releaseId。
4. 对副本 releaseId 重放投影：`POST /api/v1/knowledge-drafts/releases/{副本id}/projections/replay`（GRAPH/VECTOR 走既有同步执行器；关系投影按该 release 绑定的草稿项幂等重放）。
5. 对账：
   - `GET /api/v1/knowledge-drafts/releases/{副本id}/projections` 核对 `status/sourceDigest/objectKeys/attempts/lastError`；
   - 核对 `semantic_release` 行数只增不删（历史保留）；
   - 核对撤权事实（如文档 `ai_context_enabled` / 权限授予表）**未被回退恢复**；
   - 核对 `audit_log` 无删除、新增回滚/激活审计。
6. 确认无误后恢复 `ENABLE_KNOWLEDGE_DRAFT=true`。

> 注意：`semantic_release.manifest_json` 不含语义关系/文档关联分区 ⇒ manifest 回滚不自动撤销
> `ontology_relation` / `document_entity_relation` 中已有改动；关系表需通过重放绑定草稿项或
> 业务侧单独处置（已在 `design.md §9` 登记为已知限制）。

## 5. 本包自测回退验证

- `test_回退保留历史与撤权事实并重放投影`：回滚后历史 4 行均在、ACTIVE 唯一、撤权文档仍停用、关闭开关后写面 404、投影重放 OK。
- `test_批次撤销保留其他草稿且不删历史`：`REVOKED` 行保留、其他 draftKey 不受影响、已发布 409。
- 迁移演练：见 `verification.md`（升级/降级/响亮失败/零改写）。
