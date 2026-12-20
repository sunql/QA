# ONT-04 · Rollback / 恢复与对账

## 1. 触发条件

- 新面板启用后出现越权（实例/证据/制度泄漏）、错误数字（组织串单/关闭行误算）、
  或旧工作台/采购页回归 ⇒ 立即停止新入口，回到旧只读入口。
- 本包**无迁移、无表变更、无业务写**；回退只需关开关/回退代码，数据无需迁移或补偿。

## 2. 恢复步骤（最小动作，按顺序）

1. **停用新增实例与证据面板**：
   - 后端：`ENABLE_OBJECT_KNOWLEDGE=false`（或删除环境变量 = 默认 false）；
   - 重启后端（`main.py` 重新装载：`/api/v1/object-knowledge/*` 整组 404）；
   - 前端：页签探测 `getObjectKnowledge` 404 ⇒ 页签自动不显示（`objectWorkbenchSections.tsx`），
     工作台回落到既有 5 个页签；无需前端发版即可隐藏（探测失败不显示）。
2. **清理对应缓存**：
   - 进程内缓存 `object_instance_service.clearObjectInstanceCache()`（重启即清空；
     也可在运维脚本/单测中调用）；
   - 既有采购缓存 `pending_delivery_query.clearPendingResultCache()`（本包未改其键，
     但角色切换/回退时一并清）；
   - 数据权限缓存 `getDataPermissionService().clearCache()`；权限版本用权威表
     `permission_policy_version` 推进（`bumpPolicyVersion`）保证跨进程失效。
3. **恢复旧只读入口**：
   - 工作台：`GET /api/v1/object-workbench/{code}`（ONT-02）不变；
   - 采购只读：`GET /api/v1/procurement/pending-delivery/summary|lines|sites`、
     工具 `pending_delivery_query`（THBI 绑定不变）；
   - 证据旧入口：`GET /api/v1/evidences/{id}/target`（A03）不变。
4. **保留历史版本与审计**：
   - 不改/不删 `evidence`、`claim_evidence`、`document_entity_relation*`、`audit_log` 等
     既有历史行；本包未新增表/列 ⇒ 无数据形态损失。
5. **知识与语义回退分别交原发布方**：
   - 知识关联/候选回退归 P1-05 / A03；语义发布/生效版本回退归 ONT-03 与语义发布服务
     （副本式回滚 / Registry 缓存失效）；本包不做其回退。

## 3. 恢复前后对账

| 项 | 恢复前（开关开） | 恢复后（开关关） | 判定 |
|---|---|---|---|
| `GET /api/v1/object-knowledge/workbench/{code}/instances` | 200/403 业务响应 | **404**（整组不注册） | 对应 C12 |
| `GET /api/v1/object-workbench/{code}` | 200 | **200**（字段/能力位一致，工作台可用） | 对应 C12 |
| `GET /api/v1/procurement/pending-delivery/summary` | 200（既有 THBI 口径） | **200**（同前，未改既有工具） | 对应 C12 |
| 前端「实例与知识」页签 | 探测成功显示 | 探测失败 **不显示**，原 5 页签可用 | 验收 C12 |
| 业务副作用（催交草稿等） | `procurement_chase_draft = 0` | **0**（端点全 GET；测试断言 0→0） | 零外部副作用 |
| 缓存 | 实例/指标进程内 TTL 60s | 清空后无残留；权限版本可推进失效 | 无旧结果回放 |
| 历史/审计 | 原样 | 原样（无删改） | 保留 |

复测入口（恢复后应全绿）：
- `app/tests/integration/test_v14_ont04_knowledge_evidence.py::test_c12_switch_off_old_entries_work_and_no_side_effects`
- `frontend/src/tests/ont04Knowledge.test.tsx`「开关关闭（404）⇒ 显示未启用空态」「页签探测」
- `app/tests/integration/test_ont_02_acceptance.py`（旧工作台回归）

## 4. 遗留处理

- 关闭开关期间，生产若未补齐 THBI 绑定的组织键/状态键：新面板本就返回
  `UNAVAILABLE(BINDING_MISSING_ORG_KEY/MISSING_STATUS)`，不产生错误数字；
- C4 未交付：回退只影响本包 legacy 指标解释；不涉及 P1-04 状态；
- 服务端 403/404 状态与前端空态均为受控提示，无数据残留。
