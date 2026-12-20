# ONT-05 · 规则函数与动作绑定 — 基线与复用判断

- **日期**：2026-12-20
- **工作区**：`.worktrees/v14-ont05`（分支 `feat/v14-ont-05`）
- **任务书标注基线**：`9b375b1f`（V1.4 批次基线）；**实际 HEAD（以此为准）**：`e8a82983`（最新 main，P0-06 第四次 CI 基线重算）
  ⇒ 任务书基线已过期；本包全部改动/取证均在 `e8a82983` 之上，未触碰 main。
- **本包提交**：
  - `3eda7f2b` feat(ont05)：隔离沙箱后端（迁移 0221 / 服务 / API / 开关）
  - `16f6c0c5` test(ont05)：C01–C12 隔离验收 + 探针 + 并发/故障注入
  - `82eaca38` feat(ont05)：对象工作台规则/函数/动作配置页签 + i18n + 前端测试
  - 归档提交（本提交，`docs(ont05)`）

## 上游状态（已合入 main 的，直接引用）

| 上游 | 引用点 | 本包处理 |
|---|---|---|
| ONT-02 对象工作台（`e8a82983` 之前） | `object_workbench_service.py` / `api/v1/object_workbench.py` | 直接复用工作台页签注册机制 `EXTRA_WORKBENCH_SECTIONS`；不改原字段/指标端点 |
| D08 工具停用三层次（`reload_one` + `populate_existing`） | `agent_tool_config_registry.py` | 本包能力/绑定**不做进程内缓存**；执行点/恢复点一律 `populate_existing` 直读 DB（同款防 identity map 旧值口径） |
| D09 启动校验与路由去重 | `main.py` / `_testapp.py` | 新增独立 router，主入口与测试 app 同开关、同前缀、同依赖；不改既有挂载段 |
| D10 文档/菜单/工具白名单守卫 | `READ_ONLY_HANDLER_REFS` | **未放宽**通用只读执行器；本包独立 `WHITELISTED_HANDLERS`（仅 3 个沙箱内置 handler），不加入编排白名单 |
| A02 执行上下文 / P1-03 证据链 | 既有 execution/run 模型 | 本包只消费通用「运行标识独立 + 脱敏」口径；真实 P1-06 执行上下文尚未交付（见任务书阻塞） |
| C03 研究任务租约 / C01、C02、B01 等 | —— | HEAD 组成，无直接依赖 |
| 催货/工作流参考实现 | `procurement_chase_service.py`（`computeChasePayloadHash` / `chaseIdempotencyKey` / `createDraftFromPending`）、`workflow.py` `requestApproval` | **仅对照校验与并发口径**；本包**不调用**这些业务提交链，只用隔离测试账本 |
| D07/C03 路由与基线守卫 | `test_route_auth_guard.py` / `test_app_wiring.py` / `test_check_schema_drift.py` | 本包新增路由全程 `getCurrentUser`；迁移 0221 单 head；已回归通过 |

## 复用判断（已有等价实现 / 证据充分的直接引用）

| 组件 | 位置 | 判断 |
|---|---|---|
| 业务对象工作台读模型 + revision + 共享类禁写 | `object_workbench_service.py` | **复用**；本包不改其语义 |
| `ToolResult` / `AgentToolContext` / 工具边界 | `agent_tool_types.py`、`agent_orchestration_tool_executor.py` | **复用其边界口径**（只读白名单 / prepare-invoke 分离）；**未修改、未放宽** |
| 运行时间线脱敏口径（不泄露内部值） | 既有错误脱敏 / audit 口径 | 本包在 `ont05_policy.redactRefs` 以不可逆短摘要实现；时间线仅存摘要 |
| 测试夹具（真实 PG + 完整 HTTP 链路 + TRUNCATE 隔离） | `integration/conftest.py` / `_pg_support.py` | **复用**；本包只在测试模块内覆盖 `client` 以先开开关再建 app |
| 能力/绑定乐观并发 `expectedRevision` | `object_workbench_service.updateField` 同款口径 | **复用模式**；本包 `ont05_object_binding.revision` |

## 明确未复用 / 不重造（避免误以为已覆盖）

- **通用只读执行器未放宽**：`READ_ONLY_HANDLER_REFS` 一行未改；采购/执行写链路没有接入新能力。
- **采购草稿去重不作为通用幂等证据**：`chaseIdempotencyKey` 只绑供应商/行/期限；本包按任务书 T06 自建**跨入口**幂等账本（沙箱+组织+主体+动作+规范摘要+服务端签发意图 id），不依赖 `requestId`。
- **没有 ONT-04 授权实例**：沙箱授权凭据（`ont05_grant`）是本包隔离实现，**不代表** ONT-04 授权实例已交付；真实联调标阻塞。
- **没有 P1-04 语义版本 / P1-06 执行上下文 / P1-08 应用清单**：T03 与双入口真实联调、版本解析、应用动作集合均未接上游。
- **没有部署生产**：任务书禁止生产变更；本包只在独立测试库（5434 / `qa_metadata_test_v14ont05`）与隔离 Neo4j（7688）/Milvus 逻辑库取数。
