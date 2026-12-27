# D2 · INT-05 设计（design）：开放调用三端联验

## 1. 目标与边界

**目标**：在 A1、B1、D1 合并后的实际契约上，验证「两个应用（采购 / 生产）× 三端
（内部 / REST / MCP）」的**授权交集、运行号、行键、单位、证据版本**一致，补真实
受限客户端与凭据撤销证据，交付 `two-apps-three-ends.csv`、`revocation.md` 及拒绝样例。

**边界（硬约束）**

| 约束 | 落实 |
|---|---|
| 不重写既有功能 | 复用 INT-05（#294）只读端口 / 委托解析 / 适配器 / MCP 工具 / 出站连接器；复用 A1 源表夹具与 `runContract`；**唯一生产代码改动** = MCP 业务拒绝携带 reason code（1 处） |
| 真实 PG + 完整 API 链路 | 集成测试走 `pgApiClient`（真实 PG + `buildTestApp`）+ 真实 `/mcp/`；探针走真实隔离 uvicorn + 真实 HTTP/MCP + 真实子进程 SDK 样例 |
| 同快照 | 与 A1 `deliverables/source-map.csv` 同一 `v15_int04_src` 源表与 `src-1` / `plan-1` 版本、同一 D1–D7 / 生产两行样本 |
| 真实受限身份 | 真实 Bearer JWT（验签 + `user_sessions` 未吊销 + DB 角色/组织权威）；自报角色/组织/时点一律不生效 |
| 默认拒绝 | `ENABLE_OPEN_API_DOMAIN_PORT` **且** `ENABLE_AI_APPLICATIONS` 同时成立才装配真实执行端口；否则 503 `DOMAIN_PORT_UNBOUND` / 403 `CLIENT_NOT_AUTHORIZED` |
| 不代签 | 六份回执来自**隔离环境**（真实代码路径 + 真实 PG + 真实 Bearer）⇒ 不替代正式生产身份、不作 G4 签署；不触碰生产 |
| 零迁移 | head 仍 `0233`（唯一）；本包无表/列/迁移变更 |

## 2. 协议版本与交接契约

- **协议版本**：`v152-int05-three-ends-v1`（本包交付的三端/拒绝样例口径版本）
- **运行契约版本**：A1 `int04-run-contract-v1`（`RunRead.result.runContract`）
- **三端对照字段**（同应用、同快照、同身份）：

| 维度 | 内部入口 | REST 开放面 | MCP 工具 |
|---|---|---|---|
| 业务真值 | `result.rows[].openQty` / `result.value` | `facts[].value` | `tools/call` JSON 文本内 `facts[].value` |
| 行键 | `result.rows[].rowKey` / `evidenceRows` | `facts[].rowKey` | `facts[].rowKey` |
| 单位 | `rows[].unit` / `displayText` 推导 | `facts[].unit` | `facts[].unit` |
| 运行号 | `runId` / `executionId` | `runId` / `executionId` | `runId` / `executionId` |
| 授权交集 | `runContract.authorizationScope` | 同左（按 `runId` 回读内部运行） | 同左（按 `runId` 回读内部运行） |
| 证据版本 | `runContract.sourceVersions` / `evidence.citations` | `citations[]` + `evidence.items[]` | `citations[]` + `app_evidence.items[]` |
| 应用版本 | `versionNo` | `appVersion` | `appVersion` |
| 快照/源版本 | `runContract.snapshotIds` / `datasetSnapshot` | 按 `runId` 回读同一 `runContract` | 同左 |
| 降级原因 | `runContract.degradation.reasons` | 同左（按 `runId` 回读） | 同左 |

**运行号对照方式**：三端各自生成独立 `runId`/`executionId`（不复用缓存/运行），
再以内部 `GET /api/v1/ai-applications/{appKey}/runs/{runId}` 回读并比较
`runContract`（同快照 ⇒ 除运行号/时间戳外逐字段相等）。

**降级不是成功**：A1 已明示 `UNIFIED_QUERY_NOT_BOUND`（B1 `ai_application` 入口尚未接线）；
模型不可用时 `answer` 为空字符串且 `runContract.degradation.reasons` 含
`ANSWER_LLM_UNAVAILABLE`，事实仍给真实值——本包**不把降级当全量成功**。

## 3. 本轮确认差异与最小修复

### 3.1 差异（已确认）

- REST 失败信封有机器可读 `details.code`（`APPLICATION_NOT_AUTHORIZED` /
  `APP_DISABLED` / `DOMAIN_PORT_UNBOUND` / `VERSION_RESOURCES_UNAVAILABLE`…）；
- MCP 工具业务拒绝（`result.isError=true`）文案仅为 `[CATEGORY] message`
  ⇒ `code` 丢失：
  - `[SCOPE_INSUFFICIENT] 应用不存在或无权访问` 无法与通用 `SCOPE_INSUFFICIENT` 区分；
  - `[DEPENDENCY_UNAVAILABLE] 应用版本引用的资源当前不可用` 与
    「未绑定 503」同属 `DEPENDENCY_UNAVAILABLE`，无法逐码对照；
- ⇒ 违反「两应用三端…拒绝语义一致」与「区分未绑定 503 和业务依赖不可用」。

### 3.2 最小修复（`backend/app/services/open_api_errors.py::toMcpToolError`）

```python
failure = classifyException(exc)
if failure.code and failure.code != failure.category.value:
    return ToolError(f"[{failure.category.value}] {failure.code}: {failure.message}")
return ToolError(f"[{failure.category.value}] {failure.message}")
```

- `[CATEGORY]` 方括号前缀**保持不变** ⇒ `open_api_normalizer._parseCategoryFromText`
  与既有断言（`"SCOPE_INSUFFICIENT" in text` 等）逐字兼容；
- `code == category` 时**逐字不变**（`RESOURCE_NOT_VISIBLE` / `INVALID_ARGUMENT` 等）；
- `code != category` 时 REST `details.code` 与 MCP 拒绝文本**逐码一致**。

### 3.3 上游缺陷只交复现 + 消费端契约测试（不修上游）

| 上游缺口 | 责任方 | 本包动作 |
|---|---|---|
| B1 统一查询 `ai_application` 入口未接线（`UNIFIED_QUERY_NOT_BOUND` 恒在） | A1/B1 | 消费端契约测试断言三端 degradation 一致且显式包含该原因；**不改** A1/B1 代码 |
| 应用直读数据集（`APP_DATASET_DIRECT_READ`） | A1 | 同上；回执逐行标 `degradationReasons` |
| 真实生产/外部授权环境未就绪 | 发布负责人 / 平台管理员 | 保留「隔离环境通过 + 正式环境待验」双列；不伪造成功 |

## 4. 拒绝样例口径（T02）

| 场景 | 输入 | REST | MCP 发现 | MCP 执行 |
|---|---|---|---|---|
| 领域端口未配置（默认） | 有效 Bearer + 应用 | 503 `DOMAIN_PORT_UNBOUND`（`DEPENDENCY_UNAVAILABLE`） | 隐藏 `app_query`/`app_evidence` | `isError` 含 `MCP_TOOL_NOT_ALLOWED` + 原文案 |
| 委托未启用 | `ENABLE_AI_APPLICATIONS=false` | 403 `CLIENT_NOT_AUTHORIZED` | 隐藏开放面工具 | — |
| 越权（无角色/无授权） | 无权用户 Bearer | 403 `APPLICATION_NOT_AUTHORIZED` | 工具可见（开关开） | `isError` 含 `APPLICATION_NOT_AUTHORIZED` |
| 无委托（授权行被撤） | 撤 `ai_application_grant` 后同身份 | 403 `APPLICATION_NOT_AUTHORIZED` | 同上 | 同上；审计记 `DENY reasonCode=APPLICATION_NOT_AUTHORIZED` |
| 已停用身份 | `users.enabled=false` | 401 `AUTH_DISABLED` | 握手 401 | 握手 401 |
| 应用已停用 | `ai_application.status=DISABLED` | 403 `APP_DISABLED` | 工具可见 | `isError` 含 `APP_DISABLED` |
| 业务依赖不可用 | 清单引用模型/工具停用 | 503 `VERSION_RESOURCES_UNAVAILABLE` | 工具可见 | `isError` 含 `VERSION_RESOURCES_UNAVAILABLE` |
| 冒用组织 | `filters.organizationCodes=["B"]` | 403 `SCOPE_INSUFFICIENT` | — | `isError` 含 `SCOPE_INSUFFICIENT` |
| 客户端自报 `validityAt` | 请求体/筛选带 `validityAt` | 422 `INVALID_ARGUMENT` | — | `isError` 含 `INVALID_ARGUMENT` |
| 已停用会话 | `user_sessions.revoked_at` 置位 | 401 `AUTH_EXPIRED` | 握手 401 | 握手 401 |

**拒绝路径零业务执行**：以上拒绝均不创建 `ai_application_run` 行（被拒测试断言）；
例外：端口未绑定的审计 ALLOW 行照常落 `audit_outbox`（委托解析通过后才到端口），
但**零运行/零业务执行**。

## 5. 撤销与恢复演练（T04 / C06 / C08）

1. 撤销客户端甲授权行 → 甲 REST/MCP/历史取证全部 `APPLICATION_NOT_AUTHORIZED`；
   乙与内部应用入口正常；
2. 管理面停用客户端甲（`POST /ai-applications/{key}/disable`）→ `APP_DISABLED`；
   重新启用但不补授权 → 仍 `APPLICATION_NOT_AUTHORIZED`（**已撤授权不复活**）；
3. 恢复授权 → 正例恢复（同真值 2 行 60 件 / 73.33%）；
4. 终止旧会话（`user_sessions.revoked_at`）→ 旧 Bearer 401；乙与内网正常；
   重新签发新会话恢复；
5. 关闭端口（`ENABLE_OPEN_API_DOMAIN_PORT` 关，重启）→ 开放面 503
   `DOMAIN_PORT_UNBOUND` / MCP 开放面工具不可见；**内部入口保持 200**（内网独立）；
   恢复端口 → 正反例重跑；
6. 审计保留（`open_api_delegation_created` 的 ALLOW/DENY 原因码）、无明文令牌、
   零 `external_tool_*` 事件（零外发）、业务表计数不变（零业务写入）、
   运行 `writeToolCalls=0` / `toolCalls=[]`。

## 6. 当前可用范围与交接字段

- **可用（隔离环境）**：两应用 × 三端成功路径、拒绝路径、撤销/恢复、SDK 样例子进程；
- **待验（正式环境）**：真实生产/外部授权客户端与凭据、真实运维撤权动作、正式
  Oracle/MES 业务源与业务口径签署；
- **交接给 A1**：`two-apps-three-ends.csv`（与 `run-contract.json` / `source-map.csv`
  同快照的六份回执，含 `runId`/`executionId`/`rowKeysDigest`/源版本摘要）、
  B1 `UNIFIED_QUERY_NOT_BOUND` 消费契约断言；
- **交接给 D1**：拒绝样例与权限矩阵开放 API 行对齐（真实 Bearer 拒绝对照）；
- **交接给发布负责人**：`two-apps-three-ends.csv`、`revocation.md`、`deliverables/*.json`、
  MCP reason code 加性变更与回退方式。


## 7. R5 · 撤权、无主与未知依赖（APP-02 增补 · D2 唯一主责）

**策略 × 角色 × 入口** 证据统一收敛到 `permission-replay.csv`（列策略、角色、入口、回执），
复用 D1 `J04-decision.md` / `permission-matrix.csv` 与同代码既有测试节点；**不改变现行策略**。

| 策略 | 入口 | 关键断言 |
|---|---|---|
| 只关闭 AI 上下文（`ai_context_enabled=false`，即只撤原件） | 历史 `/sessions/{id}/messages`、导出 `/export.pdf` | 存量引用历史**整条隔离**（条款与数字一并隐藏）；数据授权仍在（数据面回答保留，续问不重捞失权引用）——两条路径**分别留证**，J04 裁决前不切策略 |
| 撤原件读取 / 密级 | 文档读取 `/documents/{id}`、引用直链下载 | 失权引用直链下载被拒；L3 非 admin 403、admin 200（密级闸） |
| 撤组织 / 数据权限 | 历史/续问/复制；采购工作台；开放面 | 组织 A+B→仅 A 时旧 140 件隔离（新查 30 件）；完全失权读历史 403 不交旧正文；数据列收窄旧回答整条隔离 |
| 无主会话（J07） | `/sessions/{id}/messages` | 无主/非本人 403 `MSG_SESSION_NOT_OWNED` 不自动认领；admin 读需 `SESSION_ACCESS` 审计（失败 503 fail-closed）；治理角色不存在（D-02）如实登记 |
| 未知依赖（J08） | 历史/续问/运行面 | 缺指纹消息 `policyStatus=unknown`（不标 complete）；撤权不凭旧缓存放行；恢复后按最新权限重判、不伪造/回填历史指纹 |
| 复制失败 / 并发副本 | 复制接口 | 归属登记失败/并发复制无残留（事务回滚 + 归属一致）；复制后撤权按当前权限重判依赖 |
| 生成后取件前撤权 | 导出交付前 / `SensitiveArtifactRegistry.claim` | 403 `TABLE_ACCESS_DENIED`、0 字节无 `%PDF`、`consumed=False`；流式分段屏障与 Agent 步屏障拒绝 |
| 依赖补齐后重验 | 五面（消息/列表/用量/导出/续问） | 恢复授权后统一可见集恢复；**恢复不重授权限**（撤权状态不被回退/恢复动作覆盖） |
| 开放面撤权 / 停用 / 会话终止 / 跨用户 | REST/MCP/internal | 撤授权/停用/会话终止后历史取证 403/401（不取旧证据）；同应用跨用户运行/会话/证据 404 同形（不泄露存在性） |
| 撤灰（R10） | resolve / REST / MCP | 灰度受众命中 v2（GRAY）且真值不变；非受众仍 v1（STABLE）；撤灰后新请求回 v1，旧灰度运行按钉住版本重验 |

**未决场景不签 G1**：J04 策略（整条隔离 vs 保留授权事实+授权重算）保持待签；
J07 治理角色、J08 存量口径照 D1 登记；本包不代签。

## 8. R10 · 发布及撤权（APP-02 增补）

- **发布/灰度**：`POST /versions` → `validate` → `gray(audience)` / `gray/withdraw` / `publish` / `rollback`；
  开放面每次请求重新解析当前发布版本（`appVersion`/`versionNo` 跟随），与内部入口同源。
- **六份回执**：`two-apps-three-ends.csv` 的 `end=internal` 即**界面/应用内入口**共用运行服务的
  后端回执（APP-02 浏览器走查由其自身交付；本包不改问答入口/不建用户目录）；
  `end=rest` 为开放 API，`end=mcp` 为 MCP 工具；同一发布号（v1）+ 同快照（src-1 / plan-1）。
- **身份样例**：`identity-samples.csv` / `deliverables/identity-samples.json`
  （普通 p108-proc / 双组织 p108-proc-ab / 灰度受众 p108-proc（v2 GRAY） / 非受众（v1 STABLE） /
  撤灰后 / 无权 p108-none / 撤授权 / 停用应用 / 会话终止）。
