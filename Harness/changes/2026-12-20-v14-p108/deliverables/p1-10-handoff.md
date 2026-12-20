# P1-08 → P1-10 交接：应用身份、只读授权、版本与错误映射样例

- **来源**：V1.4 第六批 P1-08（分支 `feat/v14-p1-08`，基线 `58b3d15c`）
- **状态**：隔离测试已核验（真实 PG + 完整 API 链路）；**正式签署/G3 未完成（待确认）**
- **同步 JSON**：`deliverables/p1-10-handoff.json`
- **边界**：本包不实现在线委托客户端，不代签 G1/G2/G3；P1-10 的 `OpenApiDelegationResolver`
  可按下表把服务端解析结果映射为主体并从**服务端**获取 `appVersion`/权限，不接受调用方自报。

## 1. 应用身份与版本标识（服务端解析）

| 字段 | 来源 | 样例（采购只读） | 样例（生产计划达成率） |
|---|---|---|---|
| `appId` / `appKey` | `ai_application.app_key` | `procurement-readonly` | `production-plan-attainment` |
| `appVersion` | 解析命中版本 `versionNo`（字符串化） | `1` | `1` |
| `manifestDigest` | `ai_application_version.manifest_digest` | 见 `manifest-digests.json` | 见 `manifest-digests.json` |
| `hitType` | `STABLE` / `GRAY`（灰度受众命中） | `STABLE` | `STABLE` |
| `organizationScope` | `ai_application.organization_scope` | `null`（按用户 DB 组织） | `PLANT` |
| `semanticRelease` | 清单 `semanticRelease.items[0]` | `releaseId=1 / 2026.12.1` | 同左 |
| `evaluationReportId` | 清单 `evaluationReports.items[0]` | `EVAL-P108-PROC-V1` | `EVAL-P108-PROD-V1` |
| `executionId` / `runId` | `ai_application_run.execution_id / run_id` | 运行创建时生成 | 同左 |
| `evidenceLocator` | `ai_application_run.evidence_locator` | `dataset/citationIds/resultDigest` | 同左 |

**授权依据**：一律服务端从真实 DB 读取身份（`users`/`user_roles`/`user_organizations`）→
应用授权行 `ai_application_grant`（ROLE/USER/ORG）→ 清单 `rolePolicy.allowedRoles`
交集；**禁止**使用前端传入的 `roles` / `organization` / `userId` 作为授权依据。

**只读授权样例**（隔离夹具）：

| 身份（DB 用户名） | DB 角色 | DB 组织 | 采购应用 | 生产应用 | 有效角色（采购/生产） | 有效组织 |
|---|---|---|---|---|---|---|
| `p108-proc` | `P108_PROC_VIEWER` | `A` | 允许 | 拒绝（403） | `P108_PROC_VIEWER` / — | `A` |
| `p108-proc-ab` | `P108_PROC_VIEWER` | `A`,`B` | 允许 | 拒绝（403） | `P108_PROC_VIEWER` / — | `A`,`B` |
| `p108-prod` | `P108_PROD_VIEWER` | `PLANT` | 拒绝（403） | 允许 | — / `P108_PROD_VIEWER` | `PLANT` |
| `p108-dual` | `P108_PROC_VIEWER`,`P108_PROD_VIEWER` | `A`,`PLANT` | 允许 | 允许 | 按当前应用收窄 | 按当前应用收窄 |
| `p108-none` | `viewer` | （空） | 拒绝（403） | 拒绝（403） | — | — |
| 撤销后 `p108-proc` | 移除 `P108_PROC_VIEWER` | `A` | 拒绝（403） | 拒绝 | — | — |

## 2. 版本与稳定指针

- 版本状态机：`DRAFT → VALIDATED → GRAY → PUBLISHED`；任一阶段可 `RETIRED`。
- 应用头：`ACTIVE → DISABLED → ACTIVE`（恢复）/ `RETIRED`。
- 管理操作使用 `expectedRevision` 乐观锁；冲突 `409` `details.code=REVISION_CONFLICT`
  并附 `currentRevision`。并发发布仅一次成功（C04）。
- 会话/运行固定 `appKey/versionNo/manifestDigest` 快照；版本切换后既有运行不混版（C10）。
- 旧会话无可靠归属（未知 ID / 未绑定应用 / 跨用户或跨应用）→ `404` 不泄露存在性，不自动绑定（C08）。

## 3. 错误映射（P1-10 统一错误分类可复用）

| `details.code` | HTTP | 适用场景 | 对外文案（脱敏） |
|---|---|---|---|
| `APPLICATION_NOT_AUTHORIZED` | 403 | 未知/未授权应用、应用授权或角色策略不匹配 | 应用不存在或无权访问 |
| `IDENTITY_UNTRUSTED` | 403 | 无 DB 身份 / 用户停用 | 身份无效或未启用 |
| `ORGANIZATION_OUT_OF_SCOPE` | 403 | 组织筛选超出授权范围 / 无可用组织 | 请求的组织超出授权范围 |
| `TOOL_WRITE_CATEGORY` | 403 | 诱导调用询价/催交/审批/发送/写工具 | 写/审批/催交/询价/发送类工具被应用只读边界拒绝 |
| `TOOL_NOT_IN_MANIFEST` | 403 | 工具不在当前清单白名单 | 工具未在当前应用清单中授权 |
| `TOOL_DISABLED` / `TOOL_NOT_READONLY` / `TOOL_VERSION_MISMATCH` | 403 | 工具停用 / 非只读 / 版本漂移 | 工具当前不可用 / 不在只读白名单 / 版本与清单不一致 |
| `APP_DISABLED` / `APP_RETIRED` | 409 | 停用/退役后新运行、旧会话/运行读取/恢复 | 应用已停用 / 应用已退役 |
| `NO_ACTIVE_VERSION` | 409 | 尚未发布可用版本 | 应用尚未发布可用版本 |
| `VERSION_NOT_VALIDATED` | 409 | 未校验/校验失效版本发布 | 只有校验通过的草稿/灰度版本可以发布 |
| `VERSION_IMMUTABLE` | 409 | 发布后原地编辑/重新校验 | 已发布/灰度/退役版本不可原地修改，请复制草稿 |
| `VERSION_RESOURCES_UNAVAILABLE` | 409 | 引用的语义发布/对象/指标/知识/工具/模型/报告当前不可用 | 应用版本引用的资源当前不可用 |
| `REVISION_CONFLICT` | 409 | expectedRevision 不匹配（并发切换） | 修订号冲突，请刷新后重试 |
| `ROLLBACK_TARGET_INVALID` | 409 | 回退目标已失效（保持当前安全版） | 回退目标版本已失效，保持当前安全版本 |
| `ROLLBACK_DISABLED` | 409 | 回退目标与当前版均失效（应用停用） | 回退目标与当前版本均失效，应用已停用 |
| `ROLLBACK_TARGET_NOT_FOUND` | 409 | 目标版本号不存在 | 回退目标版本不存在 |
| `APP_NOT_ACTIVE` / `APP_NOT_DISABLED` / `APP_RETIRED` | 409 | 管理状态非法 | 应用当前状态不允许该操作 |
| 清单校验（`details.errors[]`，422） | 422 | `field` + `reason` + `message` + `fixEntry`（见下） | 清单校验未通过 |

**清单校验原因码（节选）**：`SEMANTIC_RELEASE_NOT_FOUND` / `SEMANTIC_RELEASE_NOT_PUBLISHED` /
`SEMANTIC_RELEASE_HASH_MISMATCH`、`EMPTY_REASON_REQUIRED`、`OBJECT_NOT_FOUND` /
`OBJECT_VERSION_MISMATCH`、`METRIC_NOT_FOUND` / `METRIC_NOT_PUBLISHED`、
`KNOWLEDGE_SNAPSHOT_NOT_FOUND` / `KNOWLEDGE_REF_INVALID` / `KNOWLEDGE_DIGEST_MISMATCH`、
`TOOL_NOT_FOUND` / `TOOL_DISABLED` / `TOOL_NOT_READONLY` / `TOOL_WRITE_CATEGORY` /
`TOOL_VERSION_MISMATCH`、`MODEL_NOT_FOUND` / `MODEL_DISABLED` / `MODEL_NOT_CHAT`、
`PROMPT_TEMPLATE_INVALID`、`EVAL_REPORT_NOT_FOUND` / `EVAL_REPORT_REVOKED` /
`EVAL_REPORT_CANDIDATE_MISMATCH`、`ACTIONS_NOT_ALLOWED`、`ORG_SCOPE_MISMATCH`。

## 4. P1-10 消费建议（未代签）

1. 真实 `OpenApiDelegationResolver` 接入时，从本包 `resolveApplication` /
   `authorizePinnedVersion` 的服务端结果取 `appVersion`、`manifestDigest`、有效角色与组织，
   不要把客户端 body/header 的 `appVersion`/`roles` 作为事实来源；
2. 委托撤销后调用本包任一读取/恢复入口均应得到 `403 APPLICATION_NOT_AUTHORIZED`（C10）；
3. 跨应用 `runId` / `sessionId` 换取统一 `404`（`MSG_RESOURCE_NOT_VISIBLE`），不泄露存在性；
4. 开放 REST 只读端口应绑定本包 `query`（只读查询）与 `evidence`（证据+条款回查），
   且按 `appKey/versionNo/manifestDigest` 记录审计；
5. **正式联验**依赖真实双应用生产/采购负责人签署 + P1-09 正式批准题（当前=0）+ G1/G2，
   本交接仅提供隔离证据，不替代 G4 对照/签署。
