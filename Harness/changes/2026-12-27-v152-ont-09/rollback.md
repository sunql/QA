# V1.5.2 C3 · ONT-09 导入确认到草稿发布 · 回退（rollback）

- 状态：本包**未 push、未开 PR、未合并、未部署、未连生产**；无迁移、无 schema 变更。
- 回退不影响既有本体直写 API / 预览 / 导出 / C1 草稿能力（本包只在 `apply*` 与前端弹窗增量接入）。

## 1. 代码层回退

```bash
# 未推送/未合并：删分支或 revert 本包提交（勿改已发布历史）
git revert <本包代码提交>
git revert <本包归档提交>
```

| 回退对象 | 操作 | 影响 |
|---|---|---|
| `apply` / `apply-xlsx` 新契约 | revert `api/v1/ontology_templates.py`、`schemas/ontology_template.py`、`services/ontology_template_service.py`、`services/ontology_template_digest.py`、`services/ontology_template_import_plan.py`、`services/ontology_import_*.py` | 恢复为旧 409 `ONT09_DRAFT_WRITE_PENDING_INT02` 行为（或旧版契约）；预览/导出/模板目录不变 |
| 预览响应新字段 | revert `schemas/ontology_template.py` + `ontology_template_service.py` | 旧响应字段仍可用（新增字段为 additive） |
| 前端导入弹窗 | revert `OntologyPage.tsx`、`components/ontology/OntologyImport*.tsx`、`ontologyImportApi.ts`、`types/ontologyImport.ts`、i18n 两词典片段 | 本体页恢复原头部按钮；无其他页面受影响 |
| 测试 | 删除新增测试文件 / 还原既有测试断言；合并后交 B5 重算 CI 基线 | 无生产影响 |

无迁移 ⇒ 无需 schema downgrade；`alembic head` 保持 `0233`。无新增开关 / 配置。

## 2. 行为层：停用导入（保留预览）

1. **运行开关**：将 `ENABLE_KNOWLEDGE_DRAFT=false`（默认值）即停用确认路径：
   - `POST /ontology/import/apply` / `apply-xlsx` → **409 `ONT09_DRAFT_DISABLED`**（`writesPerformed=0`，零写入）；
   - 预检 `POST /ontology/import/preview*` **仍可用**（只读、零写入；`apply.available=false`、`blocker=ENABLE_KNOWLEDGE_DRAFT`）；
   - `knowledge-drafts` 路由整组不注册（404）⇒ 无法审批/发布/撤销；
   - 已创建草稿行 / 审计行保留（不删历史）。
2. 若需彻底下线路由：移除 `ontology_templates.py` 中 `apply*` 路由或整体 revert 前端入口。

## 3. 撤销指定批次未发布草稿（保留其他用户修改）

```bash
# admin 身份；仅按 draftKey（一次导入 = 一个批次）作用域撤销
curl -X POST "$BASE/api/v1/knowledge-drafts/{draftKey}/revoke" \
  -H "Authorization: Bearer <token>"
```

- 整批未发布草稿置 `REVOKED`，保留行与 `reviewed_by` 审计；**不删除行 / 不删历史**。
- 只影响该 `draftKey`：其他操作者 / 其他批次的草稿与后续修订保持不变（测试覆盖）。
- 已发布批次撤销 ⇒ **409 `DRAFT_ALREADY_PUBLISHED`**（禁止删除历史版本；回退走发布版本回滚）。
- 发布中 ⇒ 409 `DRAFT_PUBLISH_BUSY`；幂等重复撤销返回 200 原状态。
- 撤销后再提交同一文件 ⇒ 自动分配新后缀批次键（`-r2`…），旧批次 `REVOKED` 历史保留。

## 4. 中断 / 异常恢复

- `apply` 预检/校验失败：零草稿行；拒绝原因写 `audit_log`（`ONTOLOGY_IMPORT / REJECT`）；
- `openDraft` 上游异常：先 `rollback` 再写拒绝审计 → 409 `ONT09_DRAFT_UPSTREAM_FAILED`
  （`writesPerformed=0`）；同一请求重试可成功（不产生重复行 / 重复发布）。
- 已发布草稿重放同一请求：返回既有 `PUBLISHED` 批次（含 `releaseId`），不重复发布会话。
- 生效版仅在 C1 `approve` + `publish` 后变化；本包不写 `ontology_*` 生效表。

## 5. 越权 / 泄露处置

- 非 admin 调 `apply*` ⇒ 403（路由 `requireAdmin`）；预览后撤权提交同样 403。
- 导出脱敏与权限收窄沿用既有实现；若发现泄露/越权：立即设置 `ENABLE_KNOWLEDGE_DRAFT=false`
  停用确认（保留预览只读），隔离下载件/草稿批次，按 `draftKey` 撤销受影响未发布草稿，
  保留最新撤权与审计，修复后再启用；不删除历史。

## 6. 恢复后复跑（关键正反例）

```bash
cd backend
TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_c3' \
MILVUS_TEST_DB_NAME=qa_v152_c3 APP_ENV=test \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_09_template_preview.py \
  app/tests/integration/test_v152_ont_09_import_apply.py \
  app/tests/unit/test_v15_ont_09_templates.py
```

- 正向：模板下载 → 上传 → 预览 → 确认生成草稿 → 审批 → 发布 → 导出再预览（关系样本）；
- 反向：非 admin 403、陈旧摘要/基线漂移 409、JOIN/不支持字段 409、开关关闭 409 且预览可用、
  上游异常 409 零草稿；撤销批次保留其他草稿；停用后预览仍可读。

## 7. R4 追加：同批发布与关系恢复回退

| 场景 | 操作 | 结果 / 约束 |
|---|---|---|
| 回退本批已发布版本（恢复前版） | `POST /api/v1/semantic/releases/{目标前版id}/rollback`（admin，body `{version, note?}`） | 副本式新版本 ACTIVE；仅当前 ACTIVE 是目标的直接后继时放行（否则 409 `ROLLBACK_BLOCKED_BY_NEWER_RELEASE`）；先校验当前权威关系/类状态（外部直写 ⇒ 409 `RELATION_RECOVERY_CONFLICT`，零覆盖）；同事务恢复 `ontology_relation`/`ontology_class`、写回滚副本可逆差异与 4 投影（SEMANTIC/DOC OK、GRAPH/VECTOR PENDING）、缓存失效。 |
| 验证恢复结果 | `GET /api/v1/knowledge-drafts/releases/{回滚副本id}/projections`；`POST .../projections/replay {"targets":["SEMANTIC_RELATION"]}` 两次 | 投影 4 行唯一；SEMANTIC 状态 OK、`attempts=2`、`objectKeys` 为恢复关系键、关系表不重复；`semanticRegistry.getActive` 返回回滚副本。 |
| 拒绝覆盖他批后续变更 | 若存在其他批次在目标之后发布（含关系/类差异） | 回滚前校验直接前驱失败 ⇒ 409；先审批/回滚中间批次或经业务裁决，不修改校验放行。 |
| 撤销未发布批次（与发布后恢复分开） | `POST /api/v1/knowledge-drafts/{draftKey}/revoke`（admin） | 整批置 `REVOKED`，不产生类/关系/版本；保留行/审计；不影响其他 draftKey。 |
| 停用导入 / 回退代码 | `ENABLE_KNOWLEDGE_DRAFT=false`（默认）或按 §1 revert 提交 | 确认 409 `ONT09_DRAFT_DISABLED`；预览仍只读可用；无迁移需降级；已发布版本与历史保留（不删）。 |
| 残留限制 | PROPERTY 未落治理表、JOIN 无草稿类型（C1-3） | 显式拒绝 `ONT09_DRAFT_NOT_SUPPORTED` / 预检失败；不静默降级。 |
