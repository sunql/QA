# D08 · 执行清单（tasks）

对应任务书 `D08_工具停用与目录状态_Harness_V1.4.md` §3 四项 + 总控 FIX-04（V5、V9）。

- [x] **D08.01**　隔离应用实例预热无副作用的计数工具 → 验证可用 → 正常管理流程停用 → 观察目录与实际调用计数
  - 计数工具 = 计数桩装配器（`v14_d08_tool_state_support.CountingToolAssembly`）：元数据照常真装配、handler 换无副作用计数桩，调用序列可观测（`counter` list）。
  - 用例：`test_layer1/2/3_*`（停用前计数 +1；停用后计数增量 0）。
  - 状态：**完成**（9/9 用例绿）。
- [x] **D08.02**　提交后事件、缓存命中与未命中；缺失时提交成功后精确失效并复用版本机制，回滚不发布
  - 既有事实：写路径只 flush + outbox，**无任何 invalidate**；`version` 乐观锁已在 `updateTool`。
  - 修复：API 层（`agent_tools.py`）四个写端点在 `commit()` **成功后** `_invalidateAfterCommit(name)`（精确按名失效；回滚/抛错不会走到失效）；执行前核验复用 `agent_tool_config.version`（装配快照 → 证据 `toolVersion`）。
  - 用例：`test_api_toggle_precisely_invalidates_registry`、`test_update_version_mismatch_no_broadcast`（回滚不广播：outbox 行数不变 + 原配置仍有效）。
  - 状态：**完成**。
- [x] **D08.03**　统一目录和执行的状态判据，核 Agent 状态、绑定、工具配置、许可；执行前不确定状态应停止；记录在途处置边界
  - 统一：`buildProcurementCatalog.runnable = (Agent status==ACTIVE) and (config enabled)`；执行面已有 status 门禁（409）+ 绑定门禁（409）+ 工具配置核验（本包补齐）+ ACL（既有 `_enforcePolicies`）。
  - 用例：`test_deprecated_agent_with_enabled_tool_is_not_runnable`、`test_draft_agent_with_enabled_tool_is_not_runnable` + 回归守卫 2 条。
  - 在途处置边界：执行前核验只覆盖「新请求」；**已在途的 handler 调用不会被中途打断**（无预抢占）。已知判据差异另见 `execution-policy.md` §4（`agent_registry_service.agentToRead` 的 runnable 未核工具 enabled —— 该文件不在本包 5 个定位文件内，按「只做本包代码」边界未动，已登记为下游候选）。
  - 状态：**完成**（在途边界已记录）。
- [x] **D08.04**　重新启用、同名更新、并发失效、跨实例；记录版本与审计；不操作真实业务工具
  - 重新启用：`test_reenable_executes_with_new_version`（停用窗口计数 0 → 重启用后计数 +1，`toolVersion` ≥ 新版本）。
  - 并发失效：`test_concurrent_resolves_under_lock_are_consistent`（8 并发 reload 全部一致；停用窗口内 8 并发全 409 无穿透 —— asyncio.Lock 幂等）。
  - 跨实例：`test_layer3_cross_process_disable_cache_hit_rejected`（子进程独立连接 = 另一实例写）。
  - 版本与审计：outbox 审计既有（`agent_tool_created/updated/deleted`），版本递增既有 + 本包把版本快照带进执行证据。
  - 未操作任何真实业务工具（计数桩 handler，无业务库连接）。
  - 状态：**完成**。

## 超出任务书 §3 的最小增量（FIX-04 要求）

- 工具执行证据带 A02 执行号：`_recordToolInvocationEvidence`（kind=`tool_invocation`，payload 只含 toolName/toolVersion/executionId，不含参数与结果原文）+ `AgentRunRead.toolVersion`。
- `reload_one` 加 `populate_existing=True`：跨进程停用后，同会话 identity map 若仍持有旧行（弱引用未 GC），默认 select 会保留旧 `enabled` ⇒ 停用静默失效。当前态核验不允许吃 identity map 旧值（对齐 MEMORY「weak-identity-map-gc」已知坑）。

## 未执行项

- 无。任务书 §3 四项全部执行；验收矩阵 4 项全部 PASS（见 verification.md）。
