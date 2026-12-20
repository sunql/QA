# P1-08 恢复命令与对账（隔离环境已执行；生产未执行）

> **禁止**：在未获发布负责人批准、未取得 G1/G2 签署前对生产执行任何切换/部署/流量放行。
> 以下命令仅用于隔离测试库（`qa_metadata_test*`）/ 空白复跑环境；凭据从环境变量读取，不写入脚本/日志。

## 1. 应用级回退（单应用活动版本切换）

前提：调用者必须是 DB 级 admin（`users` + `user_roles` 中 `admin` 角色），请求头不在授权依据内。

```bash
BASE="http://localhost:8000/api/v1/ai-applications"
APP="procurement-readonly"

# 1) 读取当前应用状态与 revision（脱敏摘要）
curl -s -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE/$APP" | jq '{appKey,status,revision,activeVersionNo,grayVersionNo,versions:[.versions[]|{versionNo,status,validationStatus,manifestDigest}]}'

# 2) 回退到目标已发布版本（目标失效会返回 409 ROLLBACK_TARGET_INVALID 并保持当前安全版；
#    目标与当前均失效 → 409 ROLLBACK_DISABLED 且应用 DISABLED）
REV=$(curl -s -H "Authorization: Bearer $ADMIN_TOKEN" "$BASE/$APP" | jq .revision)
curl -s -X POST -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d "{\"targetVersionNo\":1,\"expectedRevision\":$REV}" "$BASE/$APP/rollback" \
  | jq '{appKey,status,revision,activeVersionNo,grayVersionNo}'

# 3) 撤灰（仅清灰度指针，稳定版不变）
curl -s -X POST -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d "{\"expectedRevision\":$REV}" "$BASE/$APP/gray/withdraw" | jq '{grayVersionNo,activeVersionNo,revision}'

# 4) 停用（阻止新运行/会话恢复；保留历史）
curl -s -X POST -H "Authorization: Bearer $ADMIN_TOKEN" -H "Content-Type: application/json" \
  -d "{\"expectedRevision\":$REV,\"reason\":\"rollback drill\"}" "$BASE/$APP/disable" | jq '{status,disabledReason,revision}'
```

## 2. 只读对账 SQL（真实 PG）

```sql
-- 应用指针/修订号/状态
SELECT app_key, status, revision, active_version_id, gray_version_id, disabled_reason, retired_reason
FROM ai_application ORDER BY app_key;

-- 版本摘要与状态
SELECT a.app_key, v.version_no, v.status, v.validation_status, v.manifest_digest,
       v.published_by, v.published_time, v.retired_by, v.retired_time
FROM ai_application_version v JOIN ai_application a ON a.id = v.application_id
ORDER BY a.app_key, v.version_no;

-- 运行快照（不混版证据：app/version/digest/executionId/证据定位）
SELECT run_id, execution_id, app_key, version_no, manifest_digest, principal, status,
       evidence_locator->>'resultDigest' AS result_digest
FROM ai_application_run ORDER BY created_time DESC LIMIT 20;

-- 审计（操作历史）
SELECT id, event_type, actor, payload->>'action' AS action, created_at
FROM audit_outbox WHERE entity_type = 'ai_application'
ORDER BY id DESC LIMIT 50;
```

## 3. 隔离测试执行结果（2026-12-20，`qa_metadata_test_v14p108`）

| 检查项 | 结果 | 证据（测试节点） |
|---|---|---|
| 采购 v1→v2→v1 回退期间生产持续查询 | 生产 digest/73.33/110/150 不变；审计含 `rolled_back` | `test_v14_p108_runtime.py::test_c11_procurementRollback_keepsProductionStable_auditVisible` |
| 回退目标已退役 | 409 `ROLLBACK_TARGET_INVALID`，保持当前 v2，revision 不变 | `test_v14_p108_runtime.py::test_t07_rollbackTargetRetired_keepsCurrentSafeVersion` |
| 回退目标与当前均失效 | 409 `ROLLBACK_DISABLED`，应用 `DISABLED`（`ROLLBACK_TARGET_AND_CURRENT_INVALID`） | `test_v14_p108_runtime.py::test_t07_rollbackBothTargetAndCurrentInvalid_disablesApplication` |
| 停用/退役后旧链接与重放发布 | 409 拒绝、无重复版本、审计可查 | `test_v14_p108_management.py::test_c12_disableRetire_oldLinksRejected_replayPublishNoDuplicate_audit` |
| 运行中切版 + 撤权 | 旧运行仍为 v1（不混版）；撤权后读取/恢复/证据/查询全部 403 | `test_v14_p108_runtime.py::test_c10_versionSwitchMidRun_noMix_revokeDeniesReadAndResume` |

**对账结论**：
- 指针/摘要前后一致（见 `rollback-reconciliation.csv`）；
- 撤灰后新请求只走稳定版（C03）；撤权不会因回退或缓存恢复（C10/C11）；
- 生产环境恢复演练 **未执行**（发布负责人/G1/G2 阻塞），不得以隔离结果替代。
