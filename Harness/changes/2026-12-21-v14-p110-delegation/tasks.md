# P1-10 · 委托授权接线（任务对照表 / 矩阵编号 · 现状 · 处置 · 验收节点）

- **日期**：2026-12-21
- **基线**：`b0f71b71`（main，含 P1-08 PR #270 / 迁移 0222 与接线消费线 PR #271 / 迁移 0223）
- **分支 / 工作区**：`.worktrees/v14-deleg` / `fix/v14-p110-delegation`
- **迁移版本**：**无新增**（复用 P1-08 既有 `ai_application` / `ai_application_version` /
  `ai_application_grant` 等表；不建第二份权威表 ⇒ **0225 不启用**）

## 0. W4 阻塞解除的依据

| 事实 | 证据 |
|---|---|
| 接线消费线 W4 曾跳过「P1-10 委托授权 ← P1-08」 | `Harness/changes/2026-12-20-v14-wiring/summary.md` §1 W4：⛔ 跳过（真实阻塞），理由 = P1-08 未合入 main |
| P1-08 已合入 main | `git log --oneline` → `081c25c8 feat(p1-08): P1-08 · V1.4 AI 应用管理 … (#270)`；迁移 `0222_ai_applications.py` |
| 接线消费线自身已合入 main | `b0f71b71 feat(wiring): ONT-04 … + ONT-05 … (迁移 0223) (#271)` |
| 权威交接契约已就位 | `Harness/changes/2026-12-20-v14-p108/deliverables/p1-10-handoff.{md,json}`（应用身份 / 版本标识 / 错误映射 / 授权口径） |
| ⇒ 结论 | **W4 阻塞解除**：本包按 P1-08 交接契约实现真实委托解析器，**不另造契约** |

## 1. 任务对照表（T03 拆分）

| 编号 | 事项 | 现状（接线前） | 处置 | 验收节点 |
|---|---|---|---|---|
| **T03-1** | 委托链实现 | `UnconfiguredDelegationResolver` 一律 403 `CLIENT_NOT_AUTHORIZED`（P1-08 未交付时期的 fail-closed 占位） | 新增 `AiApplicationDelegationResolver`：客户端凭据 → 最终用户身份 → 受托应用 → 当前发布版本 → 受托范围，四要素取交集 | C03 集成（授权用户放行 / 越权 403） |
| **T03-2** | 身份权威 | 请求头可自报角色（stub 模式 `X-User-Roles`） | 只认真实 Bearer（`isRealIdentity`）+ P1-08 `resolveIdentity`（DB：users / user_roles / user_organizations） | C03 集成（伪造角色头被拒） |
| **T03-3** | 版本钉住 | 无 | 受托版本由服务端解析（`version_no` + `manifestDigest`）；客户端不得自报 `appVersion`（DTO `extra=forbid` ⇒ 422） | C03 集成（`appVersion` 入参 422） |
| **T03-4** | fail-closed 分支 | 仅「未配置」一条 | 补齐分支清单：委托未启用 / 应用停用 / 应用退役 / 无可用版本 / 版本退役 / 引用资源不可用 ⇒ **403 或 503**，**不回落**服务账号或全域默认 | C02 / C12 集成 |
| **T03-5** | 审计 | 无委托审计 | `audit_outbox`（复用 `OutboxService`）：`actor` = 最终用户；payload 分列 `clientId`（受托应用）与 `userId`（最终用户）；**无明文令牌** | C09 集成（审计行可查） |
| **T03-6** | 外部 MCP 面身份绑定 | 已是同一条 `authenticateBearer` 身份链路 | **不改** `mcp_external_guard` 白名单；只补「外部面身份 = 服务端校验的 DB 身份」证据 | C09 集成（撤权后 MCP 401） |
| **T03-7** | 领域执行端口 | `UnboundOpenApiDomainPort` ⇒ 503 | **不在本包范围**（T04 真实领域端口绑定仍阻塞于 P1-06 / A01-A03），保持 503 fail-closed；本包只保证**授权先于端口执行** | C03 集成（拒绝路径端口调用数 = 0） |

## 2. 验收矩阵（C01–C12 中与委托相关的项）

| 编号 | 判定 | 本包处置 | 落点（既有集成套件补断言） |
|---|---|---|---|
| **C02** | 有效客户端缺最终用户或委托过期 | 缺最终用户：非真实身份（stub 头 / 匿名）⇒ 403，零端口调用；委托过期：凭据到期 ⇒ 401（既有认证协议），解析器再兜底 `DELEGATION_EXPIRED` | `test_v14_p110_open_api_mcp.py`（集成）+ `test_v14_p110_open_api_adapter.py`（单测） |
| **C03** | A 用户请求 B 或伪造角色 | 真实解析器 + 真实授权行：角色策略/授权行不匹配 ⇒ 403 `APPLICATION_NOT_AUTHORIZED`；请求体 `roles` / `userId` / `sql` / `appVersion` ⇒ 422；**授权先于端口执行** | `test_v14_p110_open_api_mcp.py` |
| **C04** | 采购身份访问生产应用或交换 runId | 跨应用：采购主体访问生产应用 ⇒ 403（不泄露存在性）；跨应用 runId 交换 ⇒ 统一 404 | `test_v14_p110_open_api_mcp.py` |
| **C08** | 证据失权后按旧句柄查询 | 撤销授权后，同一 runId 的证据查询 ⇒ 403（每次请求重解析主体） | `test_v14_p110_open_api_mcp.py` |
| **C09** | 保持 MCP 会话并撤销客户端，再发 REST | 客户端凭据撤销 ⇒ **两端下一次调用均被拒**（REST 401 / MCP 401）；委托决策审计可查 | `test_v14_p110_open_api_mcp.py` + `test_v14_p110_external_tools.py` |
| **C12** | 停客户端甲并回退工具版本 | 停客户端甲（受托应用 DISABLED）⇒ 甲 403、乙（另一受托应用）不受影响；回退后旧版本不再被解析（旧凭据不恢复） | `test_v14_p110_external_tools.py` |

> C01 / C05 / C10 / C11 保持既有断言不变（本次未改动对应行为）；C06 / C07 / T07 三端联验仍为真实阻塞（需 P1-09 正式批准样本与真实双应用环境），**未执行、未代签**。

## 3. 交付纪律核对

| 纪律 | 落地 |
|---|---|
| 不代签 G1/G2/G3 | 本包无签署动作；隔离结果不计入 G3 |
| 未知写 `unknown` 不写 0 | 无发布版本 ⇒ 503 `NO_ACTIVE_VERSION`（**不写 0**） |
| 不部署生产 / 不放行流量 | 未 push / 未开 PR / 未合并；未触碰生产库 |
| 采购只做脱敏只读演示 | 采购面沿用 P1-08 只读数据集；无催交 / 发送 / ERP 写回 |
| 测试真实 PG + 完整 API 链路 | 真实 PostgreSQL（专用库 `qa_metadata_test_v14deleg`）+ `buildTestApp` 完整链路；无 sqlite；Milvus 未使用 |
