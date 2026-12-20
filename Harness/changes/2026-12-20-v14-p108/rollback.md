# P1-08 回退与恢复（rollback）

## 1. 回退原则

1. **总开关回退**：`ENABLE_AI_APPLICATIONS` 默认 `False`；关闭后整组
   `/api/v1/ai-applications` 不注册（404）。既有采购 Copilot / 编排 / Agent 运行入口**不受影响**。
2. **单应用回退**：只切换目标应用的活动版本指针（`POST /{appKey}/rollback`，期望修订号原子切换），
   按应用失效结果缓存（`invalidateApplicationCache`），不触碰其它应用。
3. **失败不切流**：回退目标失效（RETIRED/不存在/资源不可用）→ 409 `ROLLBACK_TARGET_INVALID`
   保持当前安全版本；目标与当前均失效 → 409 `ROLLBACK_DISABLED` 并 `DISABLED` 应用。
4. **不绕过权限**：回退/恢复时重新校验当前身份、授权、角色策略、组织范围与清单资源可用性；
   已撤销权限不会因回退或缓存恢复；无法恢复时保持停用，禁止回落到旧写入口或全域默认配置。
5. **保留历史**：运行、证据、授权、审计（`audit_outbox`）全部保留；不执行数据删除。

## 2. 应用/版本回退操作（隔离已演练）

- 撤灰：`POST /{appKey}/gray/withdraw`（灰度版本 → VALIDATED，清灰度指针；稳定版不变）；
- 回退：`POST /{appKey}/rollback {targetVersionNo, expectedRevision}`（仅 `PUBLISHED` 非退役版本）；
- 停用/恢复/退役：`POST /{appKey}/{disable,enable,retire}`；
- 版本退役：`POST /{appKey}/versions/{versionNo}/retire`（不允许退役当前活动版本）；
- 命令与只读对账 SQL 见 `deliverables/recovery-commands.md`；
- 前后对账见 `deliverables/rollback-reconciliation.csv`。

### 隔离演练结果（真实 PG + 完整 API 链路）

| 场景 | 结果 | 测试节点 |
|---|---|---|
| 采购 v1→v2→v1 回退期间生产持续查询 | 生产 `manifestDigest` / 73.33% / 110 / 150 不变；采购回退审计 `rolled_back` 可查；采购活动版本回到 v1 且摘要=原 v1 | `test_v14_p108_runtime.py::test_c11_procurementRollback_keepsProductionStable_auditVisible` |
| 回退目标已退役 | 409 `ROLLBACK_TARGET_INVALID`，保持当前 v2（revision 不变，活动版本仍可解析） | `::test_t07_rollbackTargetRetired_keepsCurrentSafeVersion` |
| 回退目标与当前版均失效 | 409 `ROLLBACK_DISABLED`，应用 `DISABLED`，原因 `ROLLBACK_TARGET_AND_CURRENT_INVALID`，后续解析 409 `APP_DISABLED` | `::test_t07_rollbackBothTargetAndCurrentInvalid_disablesApplication` |
| 停用/退役后重开旧链接 / 重放发布 | 新运行/旧会话/运行读取/恢复 409；重放发布 409 无重复版本；审计含 disabled/enabled/retired | `test_v14_p108_management.py::test_c12_disableRetire_oldLinksRejected_replayPublishNoDuplicate_audit` |
| 运行中切版 + 撤权 | 旧运行固定 v1 不混版；撤权后读取/恢复/证据/查询全部 403 | `test_v14_p108_runtime.py::test_c10_versionSwitchMidRun_noMix_revokeDeniesReadAndResume` |
| 撤灰后新请求 | 只走稳定版（v1） | `test_v14_p108_management.py::test_c03_grayAudience_hitsCandidate_normalHitsStable_withdrawOnlyStable` |

## 3. 迁移回退（`0222_ai_applications.py`）

- 仅新增 9 张表；不改既有表列/约束/索引 ⇒ 旧数据兼容；`downgrade()` 逆序 drop 全部新表。
- 唯一 head = `0222`（`down_revision="0221"`）。
- 回退建议：优先关开关 + 保留新表/审计（不丢失操作历史）；仅在可销毁测试/未启用环境做 `alembic downgrade 0221`。
- 迁移升级/降级已演练（专用测试库）：`alembic downgrade 0221` → 运行成功；`alembic upgrade head` → 运行成功；`current/heads=0222`（详见 `verification.md` §2.4）。

## 4. 前端回退

- 回退本分支提交即可移除 `/admin/ai-applications` 页面与 API 封装；路由在开关关闭时无数据面。
- 菜单入口由独立脚本 `scripts/seed_ai_applications_menu.py` 显式播种（不并入默认 seed）；
  如需下线可隐藏菜单（按既有 UI 规则不删除用户菜单行）。
- 未部署生产、未放行流量；发布前须完成 G1/G2/G3 与真实双应用联验。
