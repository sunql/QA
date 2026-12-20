# ONT-05 回退与恢复记录

## 1. 回退顺序（不删隔离审计优先）

1. **关闭沙箱入口**：置 `ENABLE_ONTOLOGY_ACTIONS=false`（或删除 env）并刷新/重建后端镜像/进程
   ⇒ `/api/v1/ontology-actions/*` 整组不再注册（404）；即使误开，非 `APP_ENV=test` / 非 `qa_metadata_test*` 库也会在服务入口 403。
2. **撤销未决授权**：对 `ont05_grant.status='APPROVED'` 调 `POST /grants/{id}/revoke`（或在 DB 置 `REVOKED` + reason/time，保留行）；
   `PENDING` 可通过 `reject` 关闭或让其 TTL 到期。
3. **禁用测试绑定**：`PUT /bindings` 将受影响绑定 `enabled=false`（revision+1）或 `POST /capabilities/{id}/disable`；
   本包**没有进程内能力缓存**，禁用即生效；最终执行点与恢复点均 `populate_existing` 直读 DB。
4. **刷新缓存**：`agent_tool_config_registry`（既有工具）未存 ONT-05 数据；如需保险可重启进程；
   前端工作台页签探测 GET 404 后自动隐藏（`ObjectWorkbenchSections` 的 `probeActions`）。
5. **核对未决记录与模拟结果**：
   ```sql
   SELECT status, count(*) FROM ont05_intent GROUP BY status;
   SELECT status, count(*) FROM ont05_grant GROUP BY status;
   SELECT count(*) FROM ont05_simulation_result;
   SELECT count(*) FROM ont05_sandbox_audit;
   ```
   关注 `CLAIMED`（中断未决）→ 先 `POST /runs/{runId}/recover`（依赖已失效 ⇒ BLOCKED；不确定 ⇒ FROZEN 待核查），
   不得盲重试；`FROZEN` 保留待人工核查。
6. **保留脱敏审计**：保留 `ont05_sandbox_audit` / `ont05_run_event` / `evidence-capture.json`；仅清理本次隔离夹具
   （沙箱对象 `ont05_sandbox_object` / 测试能力与绑定 / 预览 / 意图）—— 本包未在生产创建任何夹具。
7. **迁移**：`0221_ont05_sandbox.py` 只新增 `ont05_*` 表；若必须 `alembic downgrade 0220` 会删除隔离审计与账本 ⇒
   **先从 `ont05_sandbox_audit` / `ont05_simulation_result` / `ont05_run_event` 导出脱敏证据**再降级。
   生产未部署该迁移，因此本包回退不涉及生产迁移。

## 2. 恢复前后对账（沙箱验收）

| 检查项 | 回退前 | 回退后 | 证据 |
|---|---|---|---|
| `/api/v1/ontology-actions/*` | 开关开：路由注册 | 开关关：整组 404 | `test_c12_关闭总开关整组404且既有只读功能不受影响` |
| 既有工作台只读 | 200 | 200 | 同上（`GET /object-workbench/modeling-check`） |
| 既有采购只读 | 200 | 200 | 同上（`GET /procurement/chase/drafts`） + `test_c12_采购入口与采购动作直调全部在处理前拒绝` |
| 既有工具权限 / 只读执行器 | `READ_ONLY_HANDLER_REFS` 未改 | 未改 | `git diff` 无该文件改动；D10 白名单守卫回归通过 |
| 未决授权 | APPROVED/PENDING | 经撤销/拒绝关闭 | `test_c03_撤销授权后执行失败且记录原因` |
| 已完成模拟结果 | 1 条 `ont05_simulation_result` + 审计 | 保留（撤销不能改写） | `test_c03_已完成模拟结果保留审计且撤销不能改写` |
| 已撤权 / 已禁用后旧链接 | —— | 执行/恢复均 409/阻塞，处理器 0 | C03 / C05 / C10 用例 |

## 3. 已知限制

- 生产未部署 ⇒ 没有生产回退演练数据；生产数量与生产账本差异记为 `unknown`（不写 0）。
- 若回退时仍有 `CLAIMED` 未决记录，须先 `recover` 或报告冻结待核查，禁止直接改状态为 COMMITTED。
- 回退不撤销任何既有采购/工作流权限或既有只读工具；本包从未放宽这些面。
