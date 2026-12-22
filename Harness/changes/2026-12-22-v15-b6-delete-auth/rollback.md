# B6 文档删除授权缺口 · V1.5.1 INT-07.Δ —— 回退与恢复（rollback）

## 1. 变更性质

- **零迁移**（无 DDL）、**零新开关**、**零配置默认值变更** ⇒ 回退仅涉及代码 revert。
- 数据面：被拒删除不产生任何副作用（元数据/索引/原件/审计不变，已由用例对账）；
  admin 合法删除的不可逆语义与修复前一致，不因本包引入新数据形态。

## 2. 回退步骤（隔离环境 / 发布回退）

1. `git revert <本包提交>`（或部署上一版镜像/构包）。
2. 重启后端进程（无缓存/开关需要清理；无迁移 downgrade 需要执行）。
3. 复跑 `backend/app/tests/integration/test_document_delete_v2_shadow.py` 与
   `backend/app/tests/unit/test_document_service.py` 确认基线。

## 3. 回退后果（显式登记）

- revert 后 `DELETE /api/v1/documents/{id}` 恢复为任意登录用户可删且不过密级闸
  （B6 HIGH 缺口回归）⇒ **仅在其他止血措施已就位时才允许回退**，不得把回退当常规操作。
- 若发布前需要保持旧版本运行：旧版本的 B6 缺口仍然存在，**禁止在生产试删**；
  需由发布负责人安排尽快合入本包并发布，或另行在网关层限制该路由（属发布负责人决策，
  本包未改动网关/部署配置）。

## 4. 恢复审计与数据核对

- 本包不删除任何历史数据、不改撤权记录与审计；回退不影响已有 `audit_log` 行。
- 若生产发生可疑删除，按既有 `audit_log`（`entity_type='document_catalog'`,
  `action='DELETE'`, `actor`）与 `document_parse_run`/`document_index_run` 对账口径核查；
  本包未新增对账脚本或数据修复动作。
