# P0-07 权限撤销与缓存 — 总结与交接

## 状态

**DONE_WITH_CONCERNS**：T01–T08 与 C01–C06 全部实测通过；两项边界需复核
（见「未闭环项」），不影响本包对 P0-08 的交接。

## 变更清单

| 类别 | 路径 |
|---|---|
| 迁移 | `backend/alembic/versions/0207_permission_policy_version.py` |
| 版本服务 | `backend/app/services/policy_version_service.py` |
| 监听/失效 | `backend/app/services/permission_cache_monitor.py` |
| 敏感复核 | `backend/app/services/sensitive_access_gate.py` |
| 缓存改造 | `backend/app/services/data_permission_service.py` |
| 执行边界 | `backend/app/services/data_access_guard.py`（legacy 改权威读） |
| 写入口 | `data_permission_grant_service.py`、`identity_service.py`、`datasource_service.py`、`p0_01_asset_key_backfill.py` |
| 敏感接点 | `api/v1/session.py`（导出）、`agent_scheduler_service.py`（调度）、`chat_stream_query.py`（流式） |
| 业务结果缓存 | `pending_delivery_query.py`（key 绑定 policyVersion） |
| 启动/关闭 | `backend/app/main.py`（lifespan 启停监听器） |
| 模型 | `backend/app/domain/models.py`（`PermissionPolicyVersion`） |
| 测试 | `app/tests/integration/test_p0_07_acceptance.py`、`.../p007_worker.py`；旧 TTL 断言 2 处 |
| 证据 | `Harness/changes/2026-12-12-p007-phase-a/evidence/p007_acceptance_run.txt` |

## 负责人

- 开发：phase3-reconciler（P0-07 开发 Agent）
- 待复核：测试负责人（用例/证据）、安全复核（权限撤销与敏感交付边界）、
  迁移复核（0207）

## 实测结果（摘要）

- 验收：**11 passed / 0 failed / 0 skipped / exit 0**（68.61s）。
- T06（每组 30 样本、0 超时）：
  - 正常 max **405.39ms** / P95 **322.63ms**；
  - 丢通知 max **1131.85ms** / P95 **1035.79ms**；
  - 重连 max **348.00ms** / P95 **337.44ms**。
  - 全部 <= 5000ms。
- C01–C06 逐项 PASS（详见 `verification.md`）。
- 迁移 0207 downgrade/upgrade exit 0；ORM SSOT 7 passed。
- 回归：21 个既有测试文件全部通过（见 `verification.md` §4）。

## 未闭环项（逐条诚实登记）

1. **文件交付的范围**：表权限版本闸接在「导出 + 已生成交付物领取」上；
   文档 `/source`、`/preview` 下载走**文档 ACL**（密级闸），与表级数据权限
   不同域，未接表版本闸。若后续要求文档下载也复核表权限，需先定义映射。
2. **历史引用**：P0-08 的 C05 需要「历史消息/引用按当前权限裁剪」。本包提供
   `sensitive_access_gate.revalidateSessionDataAccess(session, sessionId, userId)`
   作为复核入口，但历史**正文裁剪**仍归 P0-08（其 design §8 已声明）。
3. **生产监听器观测**：未在生产部署；监听健康率、跨副本延迟、DB 通知配额
   未实测（本包不含发版）。首次上线需观察 `PERMISSION_VERSION_*` 日志。
4. **资产口径的敏感复核**：`asset` 模式下按资产键复核所需表（按 object_name 匹配），
   但「交付物依赖的资产键」目前由调用方给出；现有导出没有资产级明细，故只在
   裸名口径做了精确 requiredTables 复核。
5. **流式**：受保护数据（SQL 结果）在执行边界已权威复核；发送后的 LLM token
   帧不是新的数据读取，不可撤回 —— 边界已记录。

## 跨包影响与交接

### P0-08 可以接什么

P0-08 的历史回放/导出二次授权可直接复用：

```python
from app.services.sensitive_access_gate import revalidateSessionDataAccess

await revalidateSessionDataAccess(session, sessionId=sessionId, userId=currentUser.dbUserId)
```

- 该函数读**权威版本**（新会话）+ 按会话 `session_query_state.datasource_id`
  逐源用**新会话 + authoritative** 重算有效授权；失去全部授权 ⇒
  `TableAccessDenied`（403），权威库不可用 ⇒ `TableAclUnavailable`（503）。
- 需要「引用级」更细粒度时，用 `assertSensitiveAccessCurrent(datasourceId,
  userId, requiredTables=…)` 传入该引用依赖的表。
- P0-08 的 C05 完整体（裁剪历史正文）仍是其自身工作，本包只提供版本复核基座。

### P0-01

- 契约语义未改；`PermissionDecision.policyVersion` 仍是纯函数指纹。
- 新增的是**单调版本**（持久化计数器），与指纹并存：指纹回答「输入是什么」，
  计数器回答「缓存是否过期」。

## 是否建议放行

- **代码自测**：建议进入测试负责人复核；安全复核重点为「执行边界改权威读」
  与「导出前逐源复核」，迁移复核重点为 0207。
- **生产发版/回填/push/合并**：不在本包范围，由主会话控制。
- **不建议**以任何理由恢复 60s 授权窗口（T08 硬约束）。
