# R15 · 回退说明

## 1. 代码回退（本地分支）

- **无数据库迁移**：alembic head 保持 `0233`；本单未新增/修改表、列、约束或数据。回退不涉及 schema/数据回滚。
- 生产/共享分支回退方式：按仓库既有流程 revert 本单提交（`fix(r15)` / `test(r15)` / `docs(r15)`），或单独 revert 最小代码文件：
  - `backend/app/services/knowledge/draft_change_service.py`：仅 4 行分支（`_toGroupView` 的 `STATUS_PUBLISHING`）；回退后发布占用期组状态会回落 `DRAFT`（缺陷复发，无状态机风险，写面仍 409）。
  - `frontend/src/components/ontology/drafts/DraftProjectionsPanel.tsx`：回退后投影重放不再取消旧请求（迟到响应可回写，既有组件行为）。
  - 其余为测试文件改动，可随代码一并保留或回退，不影响运行时。
- 回退命令（在部署/合并环境执行，本 worktree 未执行）：
  ```bash
  git revert --no-edit <fix(r15) SHA> <test(r15) SHA> <docs(r15) SHA>
  ```
- 回退后核验：
  - 后端：`pytest app/tests/integration/test_governance_write_route_auth.py app/tests/integration/test_v152_int02_projection.py -q`
  - 前端：`npx vitest run src/tests/DraftManagementTab.test.tsx src/tests/DraftProjectionsPanel.test.tsx`
  - 预期：若只回退修复提交而保留测试提交，新增的 `PUBLISHING` 与前端取消用例会变红（这正是缺陷回归检测）；一并回退则回到基线 `fe2fe77e` 状态。

## 2. 语义版本恢复（T08 现有恢复流程，未改）

- 已知稳定语义版恢复沿用现有 **副本式** 回滚：`POST /api/v1/semantic/releases/{releaseId}/rollback`（`{version, note}`）。
  - 新建目标历史版本内容的副本（`manifest_hash` 与源逐字相同）→ DRAFT → VALIDATED → ACTIVE；同作用域旧 ACTIVE 归档。
  - **禁止删除发布历史**：所有历史行保留（ARCHIVED 为终态，不复活不删除）。
  - 恢复后按版本核对四项投影（`GET /api/v1/knowledge-drafts/releases/{releaseId}/projections`，无记录为「缺项（未记录）」），失败目标用 `POST …/projections/replay` 指定目标重放（幂等、不重复）。
  - 回滚路由整组挂 `requireAdmin`（`main.py` include 依赖）；普通用户/未授权角色 403（本单补断言）。
- 已执行证据（隔离环境）：`test_v152_int02_projection.py::test_回退保留历史与撤权事实并重放投影`、`test_v152_r4_batch_recovery.py::TestR4RollbackRecovery::test_草稿撤销与发布后恢复分开留证`（关系/类权威状态、缓存失效、4 投影、SEMANTIC 重放两次 4 行且关系不重复、不覆盖他批后续变更/外部直写）。
- 权限复查：恢复流程与投影重放仅 admin；普通用户读面保持只读；撤权事实不回退（文档 `ai_context_enabled=false` 保留）。
- 生产恢复演练 / 真实登录走查：**待验**（本单无生产授权与隔离登录环境；责任人 A5/A4/B4 + 发布负责人，复跑条件见 `verification.md` §3）。

## 3. 残留限制

- 四项缺口（审批时间/变更前原文/画布来源/预检影响面）无存储列，回退不回涉及（本单未改）；若后续 P1 加列迁移，应按迁移流程另行评估。
- JOIN 不可草稿化保持现状（显式 409 拒绝，不静默）；回退不影响 `/api/v1/ontology/joins` 既有维护路径。
- 本单未 push/未开 PR/未合并/未部署；分支与主仓其他线独立。
