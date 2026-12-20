# P1-08 设计（契约 / 配置 / 迁移决策）

## 1. 决策总览

| # | 决策 | 采纳 | 否决项与理由 |
|---|---|---|---|
| D1 | 应用数据模型落点 | 新增 `0222_ai_applications.py`（`ai_application*` + `ai_knowledge_snapshot`） | ❌ 改 `agent_orchestration_run` 加应用列（会破坏既有 run 语义/测试与“保留原运行记录”边界）；❌ 只存 JSON 文件（无真实 DB 对象/并发/审计） |
| D2 | 开关 | 新增独立 `ENABLE_AI_APPLICATIONS`（默认 `False`）；关闭时整组 `/api/v1/ai-applications` 不注册（404） | ❌ 复用 `ENABLE_AGENT_ORCHESTRATION`（会连带影响旧 Copilot 入口）；❌ 无开关 |
| D3 | 清单摘要 | 递归规范 JSON：dict 键排序 + 数组按规范化元素排序，紧凑 JSON SHA-256 | ❌ 原始文本/键序哈希（C02 键顺序不变摘要不变）；❌ 逐项拼串（易漂移） |
| D4 | 评测报告标识 | 报告单独存 `candidate_digest`（清单去掉 `evaluationReports` 分区后的摘要）；清单只存 `reportId` | ❌ 清单内嵌自身摘要（自引用无法稳定）；❌ 只比 reportId（改工具版本后旧评分仍可放行） |
| D5 | 空集语义 | 所有资源分区为空必须提供非空 `emptyReason`（空集永不代表全量） | ❌ 缺省分区=全量（越权面）；❌ 空数组合法无说明（歧义） |
| D6 | 工具只读校验 | 复用 P1-06 `READ_ONLY_HANDLER_REFS` + `handler_kind=BUILTIN` + enabled + 版本精确匹配；显式写类 marker 拒绝；要求 `blockedCategories` 覆盖 `RFQ/CHASE/APPROVAL/SEND/WRITE`；`actions.items` 必须为空 | ❌ 另建工具白名单（漂移）；❌ 只靠前端隐藏 |
| D7 | 状态机与并发 | 版本 `DRAFT→VALIDATED→GRAY→PUBLISHED`（可 `RETIRED`）；应用 `ACTIVE→DISABLED→ACTIVE`/`RETIRED`；所有状态切换行锁 + `expectedRevision`，冲突 409 `REVISION_CONFLICT` | ❌ 只靠前端版本号；❌ 无条件 `UPDATE`（C04 并发双发布） |
| D8 | 撤灰 / 发布 / 回退 | 撤灰：灰度版本回 `VALIDATED`、清指针，稳定版不变；发布：旧 PUBLISHED 保留历史（指针唯一）、目标 `PUBLISHED`；回退：仅切活动指针，目标失效保持当前安全版或停用 | ❌ 撤灰删版本（丢候选）；❌ 回退原地改旧行（破坏不可变） |
| D9 | 权限交集 | 身份来自真实 DB（`users/user_roles/user_organizations`）；有效角色 = DB 角色 ∩ 清单 `rolePolicy.allowedRoles` ∩ 授权行（ROLE/USER/ORG）；授权组织 = DB 组织 ∩ 应用 `organization_scope`；请求筛选只能收窄 | ❌ 信任 `CurrentUser.roles`/请求头（前端角色伪造）；❌ 请求组织作为授权依据 |
| D10 | 统一解析与快照 | 解析命中灰度受众优先否则活动稳定版；会话与运行固定 `appKey/versionNo/manifestDigest`；每次读取/恢复重验当前权限 + 清单资源可用性；旧会话无可靠归属 404 不自动绑定 | ❌ 只按会话创建时缓存权限；❌ 未知会话自动绑定到当前应用 |
| D11 | 查询引擎 | 通用 `query.kind` 配置分派：`OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`；数据来自 `ai_application_dataset_row`（dataset_key + org_code + JSONB payload）；**核心无按应用编码分支**（单测 AST 资产） | ❌ `if app_key == ...` 写死两个应用（违反 T06）；❌ 改写既有采购 SQL/Agent/检索 |
| D12 | 缓存隔离 | 结果缓存键 = 授权组织 + appKey + versionId + versionNo + digest + 有效角色 + principal + filters/parameters；状态切换/撤灰/回退/授权变更按 appKey 失效 | ❌ 只按问题缓存（C09 跨应用污染）；❌ 跨权限复用 |
| D13 | 审计 | 复用 `OutboxService` → `audit_outbox`（`entity_type=ai_application`，`action` 在 payload），操作历史读取该表；不写密钥/业务正文/连接串 | ❌ 直接写 `audit_log`（绕过既有 outbox 消费链）；❌ 另建审计表 |
| D14 | 迁移导入 | 导出旧采购配置为只读清单（只收只读工具、屏蔽写类别、空集带原因）；预览不写库；导入按 `manifestDigest` 幂等（同摘要不新建版本），只落到草稿/校验不自动发布 | ❌ 自动发布（禁止占位值放行）；❌ 重复导入新建重复版本 |
| D15 | 灰度受众 | 清单版本 GRAY + 应用 `gray_version_id`/`gray_audience{roles,userIds,organizations}`；命中记 `ai_application_gray_hit` | ❌ 写死在代码；❌ 无命中记录（T08 导出缺证据） |
| D16 | 前端 | 独立 `/admin/ai-applications` 页面（卡片+详情+版本+校验+差异+历史+灰/发布/回退/停用/退役）；菜单脚本显式播种不并入默认 seed | ❌ 改 `/procurement/copilot`（保留原入口）；❌ 并入默认菜单 seed（默认关功能提前出现） |

## 2. 数据模型（迁移 `0222_ai_applications.py`，`down_revision="0221"`，单 head）

| 表 | 关键字段 / 约束 | 用途 |
|---|---|---|
| `ai_application` | `app_key` UNIQUE、`organization_scope`、`status` CHECK ACTIVE/DISABLED/RETIRED、`active_version_id`/`gray_version_id`、`gray_audience` JSONB、`revision≥1`、原因字段 | 应用头/稳定键/组织范围/指针/乐观锁 |
| `ai_application_version` | `(application_id, version_no)` UNIQUE、`parent_version_id`（自 FK SET NULL）、`status` CHECK DRAFT/VALIDATED/GRAY/PUBLISHED/RETIRED、`manifest` JSONB、`manifest_digest` 64hex CHECK、`validation_status` CHECK、`validated_digest`/`validation_result`、`published_*`/`retired_*`、`revision≥1` | 不可变版本（父版本/变更原因/摘要/发布人时） |
| `ai_application_grant` | `(application_id, subject_type, subject_key)` UNIQUE、`subject_type` CHECK ROLE/USER/ORG、`permission` CHECK READ | 应用授权 |
| `ai_knowledge_snapshot` | `(snapshot_id, item_key)` UNIQUE、`document_id/version_id/locator/text`、`status` CHECK VALID/REVOKED/EXPIRED、`effective_to` | 知识快照引用（失效即校验失败） |
| `ai_application_eval_report` | `report_id` UNIQUE、`candidate_digest` 64hex CHECK、`status` CHECK RECORDED/APPROVED/REVOKED、`sample_count/approved_count` | 报告与候选摘要单独关联（避免自引用） |
| `ai_application_dataset_row` | `(dataset_key, org_code, row_key)` UNIQUE、`payload` JSONB | 通用只读数据集（D1–D7 / 生产两行） |
| `ai_application_session` | `session_id` UNIQUE、`application_id`/`version_id` FK、`version_no`/`manifest_digest`、`principal`/`roles_snapshot`/`org_scope`、`hit_type` STABLE/GRAY、`status` | 会话固定快照 |
| `ai_application_run` | `run_id` UNIQUE、`execution_id`、`session_id`、`app_key`/`version_no`/`manifest_digest`、`principal`/`roles_snapshot`/`org_scope`、`status` CHECK、`result`/`evidence_locator`/`error_*`、时间 | 运行记录（appId/appVersion/digest/executionId/证据定位） |
| `ai_application_gray_hit` | `application_id`/`version_id` FK、`principal`、`route` CHECK RESOLVE/SESSION/QUERY、`session_id`、`hit_time` | 灰度命中记录（T08 导出） |

**迁移决定**：零数据写入；仅新增表/索引/约束，不修改任何既有表列；`downgrade` 逆序 drop 新表；
迁移单 head=0222；旧数据兼容（既有表/运行/会话不受影响）。ORM `app/domain/ai_application_models.py`
在 `app/domain/models.py` 末尾 import，CHECK 表达式/索引/约束名与迁移逐字一致。

## 3. 清单契约（`ai-app-manifest/v1`）

必需字段：`schemaVersion`、`appKey`（=应用稳定键）、可选 `organizationScope`（=应用组织范围）、
`semanticRelease`、`objects`、`metrics`、`knowledgeSnapshots`、`tools`、`modelConfigs`、
`promptTemplates`、`rolePolicy`、`evaluationReports`、`actions`、`query`。

- 引用分区统一形状：`{"items": [...] , "emptyReason": null | "非空原因"}`；为空必须有原因。
- 校验逐个解析真实 DB 引用与状态：
  - 语义发布：存在 + `version/manifestHash` 一致 + 状态 ACTIVE/ARCHIVED；
  - 对象：`business_object.code` 存在 + 头部本体类版本一致；
  - 指标：`kpi_catalog` (`kpi_code`,`version`) 存在 + `PUBLISHED`（非 DEPRECATED）；
  - 知识快照：存在 + 所有条目 VALID 且未过期 + 可选 `snapshotDigest` 一致；
  - 工具：`agent_tool_config` 存在/启用/BUILTIN/在 `READ_ONLY_HANDLER_REFS`/版本一致/非写类 marker；`blockedCategories` 覆盖五类；`actions.items` 必须为空；
  - 模型：`llm_config` 存在/启用/chat|vision、名称一致；
  - 提示模板：templateId/version/content 非空；
  - 评测报告：`report_id` 存在 + `candidate_digest == candidateDigest(manifest)` + 非 REVOKED；
  - 查询配置：kind ∈ `OVERDUE_OPEN_LINES`/`RATIO_AGGREGATE`；RATIO 的 `metricCode` 在 `metrics.items` 内。
- 校验错误返回 `{field, reason, message, fixEntry}`；发布/灰度前服务端重验，失败不切流。
- **摘要算法**：`manifestDigest` = 规范化 JSON SHA-256；`candidateDigest` = 去掉 `evaluationReports`
  后的摘要；知识快照摘要 = 条目集合规范化 SHA-256。键/数组顺序变化摘要不变；工具版本变化摘要改变。

## 4. API 契约（`/api/v1/ai-applications`，`ENABLE_AI_APPLICATIONS` 默认关）

管理面（DB 级 admin；`requireAdminUser` 读真实 DB 角色，请求头 `X-User-Roles` 无效）：

| 方法/路径 | 说明 |
|---|---|
| `POST /` / `GET /` / `GET /{appKey}` | 创建/列表卡片/详情（版本+校验+授权） |
| `POST /{appKey}/grants` / `DELETE /{appKey}/grants/{grantId}` | 授权增删（revision+1） |
| `POST /{appKey}/versions` | 创建草稿或从 `sourceVersionId` 复制草稿（不改线上指针） |
| `PUT /{appKey}/versions/{versionNo}` | 编辑草稿/已校验版本（作废旧校验；GRAY/PUBLISHED/RETIRED 409 `VERSION_IMMUTABLE`） |
| `POST /{appKey}/versions/{versionNo}/validate` | 逐项校验并持久化结果（VALID→VALIDATED；INVALID→DRAFT） |
| `POST /{appKey}/versions/{versionNo}/gray` / `POST /{appKey}/gray/withdraw` | 灰度（受众非空）/ 撤灰（保留稳定版） |
| `POST /{appKey}/versions/{versionNo}/publish` | 期望修订号原子切换 + 重验资源 + 重验校验摘要 |
| `POST /{appKey}/versions/{versionNo}/retire` | 退役非活动版本 |
| `POST /{appKey}/disable` / `enable` / `retire` / `rollback` | 停用（阻新运行）/ 恢复 / 退役（保留历史）/ 回退 |
| `GET /{appKey}/diff?fromVersionNo=&toVersionNo=` | 字段路径差异（before/after） |
| `GET /{appKey}/history` | 操作历史（audit_outbox） |
| `POST /procurement-migration/{export,preview,import}` | 旧配置导出只读清单 / 预览（不写库）/ 幂等导入 |

运行面（登录用户，服务端解析权限）：

| 方法/路径 | 说明 |
|---|---|
| `GET /{appKey}/resolve` | 统一解析：授权应用 + 命中版本（灰度受众优先）+ 有效角色/组织/工具/引用；记录灰度命中 |
| `POST /{appKey}/sessions` / `GET .../{sessionId}` / `POST .../resume` | 会话快照创建/读取/恢复（每次重验当前权限与资源；跨用户/应用/旧会话 404） |
| `POST /{appKey}/query` | 只读查询（固定版本快照、清单驱动引擎、缓存隔离、运行记录+证据定位） |
| `GET /{appKey}/runs/{runId}` / `POST .../resume` / `GET .../evidence` | 运行读取/恢复/证据（重验权限与资源；不混版） |
| `GET /{appKey}/citations/{citationId}?versionNo=` | 条款/证据定位回查（仅清单内快照） |
| `POST /{appKey}/tools/guard` | 工具执行前只读守卫（写/催交/询价/审批/发送拒绝，不执行 handler、零写入） |

请求体统一 `extra="forbid"`（`userId`/`roles`/`organization` 等未登记字段 422）；`organizationCodes`
筛选仅在授权组织内收窄，越权 403 `ORGANIZATION_OUT_OF_SCOPE`。

## 5. 通用查询引擎契约（T06：无应用编码分支）

- **OVERDUE_OPEN_LINES**：参数 `asOfDate`（默认清单 `defaultAsOfDate`）；数据行含 `orderStatus/expectedDate/orderQty/receipts[]/supplierCode/unit`；
  净收货 = 汇总 receipts（含负数冲销）；未交 = max(0, 订单量-净收货)；关闭状态排除；无日期单列 `anomaliesNoDate`；
  未到期不逾期；按单位汇总 `overdueByUnit[]`（多单位不直接加总 `overdueQty=null`）。
- **RATIO_AGGREGATE**：按 `periodField/siteField/unitField` 过滤（`requiredParameters` 必填）；
  分子=Σ`numeratorMetric`，分母=Σ`denominatorMetric`；分母≤0 或空 → `status=NO_DATA,value=null,displayText="无数据"`；
  否则 `value = round(分子/分母*100, scale)`（110/150 → `73.33`）、返回期间/基地/单位/分子/分母/证据行/引用。
- 结果附加 `citations[]`（来自清单知识快照）、`appKey/versionNo/manifestDigest`、`dataset`；
  证据定位 = `{runId, dataset, citationIds, resultDigest, generatedAt}`。

## 6. 配置与迁移

- `app/config.py`：`enableAiApplications: bool = Field(default=False, alias="ENABLE_AI_APPLICATIONS")`。
- `app/main.py` 与 `app/tests/_testapp.py` 平行挂载 `/api/v1/ai-applications`（`mustChangePasswordGuard` + `rateLimitDep` + `getDataAccessScope`）。
- `app/tests/unit/test_feature_flags_two_state.py` 登记 `ENABLE_AI_APPLICATIONS` 两态路由闸门。
- 新增菜单播种脚本 `scripts/seed_ai_applications_menu.py`（显式灰度；不并入 `seed_menu_config.ITEMS`，不改 D10 基线数字）。

## 7. 已知取舍与未覆盖

- 应用运行面为清单驱动的确定性只读评估（不调用真实 LLM/Agent 执行器；正式问答联验依赖 G1/G2 与真实模型链路）；
- P1-09 正式批准题=0 ⇒ 评测报告行记录 `approvedCount=0`/`RECORDED`，**不计入 G3**；
- 真实双应用生产环境、真实外部委托客户端（P1-10）、真实采购/生产数据与负责人签署：**阻塞/待确认**。
