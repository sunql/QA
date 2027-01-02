# 变更：system-config-create

- **日期**：2027-01-02
- **作者**：Claude
- **Phase**：系统参数管理增强（方案 A）
- **状态**：in-review
- **关联变更**：[2027-01-02-release-0102-q4v1301](../2027-01-02-release-0102-q4v1301/runbook.md)（生产 §12 触发：`LLM_CONTROLLED_DATA_ALLOWED_MODELS` 只能靠 SQL 插入）
- **迁移版本**：无
- **MEMORY**：[qa-system-system-config-create-0102.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-system-config-create-0102.md)

## 1　需求

背景：2027-01-02 生产 P1-07 受控数据授权名单 `LLM_CONTROLLED_DATA_ALLOWED_MODELS` 首次写入只能靠
SQL —— 「系统参数」页只能编辑已存在 key 的 value（`PUT` 对不存在 key 返回 404），不能新增。

验收标准（用户视角）：
- 管理员在 `/admin/system-config` 点「新增参数」，填 key / 说明 / value 后可保存，列表刷新出现新行；
- 重复 key 返回明确冲突提示（409），不覆盖原值；非法 key 在表单即被拦下（无需等「填完才炸」）；
- 新增写 `audit_log`（`CREATE`，含 after 快照），与既有编辑（`UPDATE`）同口径；
- 非 admin 调 `POST` 返回 403。

## 2　设计评审

| 方案 | 说明 | 取舍 |
|---|---|---|
| **A. 通用 `POST /admin/system-config` + 页面「新增」按钮（采纳）** | 复用既有鉴权/审计/副作用路径；任何新 key 都能落库 | 与菜单管理（`POST/PUT /menu-config`）同形态；扩展性好 |
| B. 专属「受控数据模型」卡片 | 前端多选模型后 `PUT` 固定 key | 固定 key 不存在时 `PUT` 仍 404，需先有 SQL/seed；只治一个键、复用性差 |
| C. 让 `PUT` 兼任 upsert | 不存在则创建 | 破坏既有「不存在 ⇒ 404」契约与测试语义，且编辑/新建审计动作混淆；拒绝 |

最终决定：**A**（用户 2027-01-02 指定）。

## 3　数据模型变更

无（复用 `system_config` 表：`key VARCHAR(64) PK` / `value TEXT` / `description TEXT` / `updated_time`）。

## 4　接口契约变更

新增 `POST /api/v1/admin/system-config`（admin-only）：

- 请求体 `SystemConfigCreate`：`key`（必填，`^[A-Za-z][A-Za-z0-9_.-]*$`，≤64）、
  `value`（可选，≤4096，null/缺省 = 未配置）、`description`（可选，≤512）。
- 成功：`201` + `SystemConfigRead`（key/value/description/updatedTime）。
- 错误：`403` 非 admin；`409` key 已存在（不覆盖）；`422` 字段校验失败。
- 审计：同事务 `audit_log`（`entity_type=system_config`，`action=CREATE`，
  `before=null`，`after={key,value,description}`）。
- 运行时副作用：复用 `_applyRuntimeSideEffect(key, value)`。

前端：`createSystemConfig(payload)`（`frontend/src/api/systemConfig.ts`）；
`AdminSystemConfigPage` 新增「新增参数」按钮与新建模态（key 可输入、说明可填写，
key 规则前端同校验）。

## 5　实现要点

- `backend/app/domain/schemas.py`：`SYSTEM_CONFIG_KEY_PATTERN` + `SystemConfigCreate`。
- `backend/app/services/system_config_service.py`：`createRow`（预检存在 + `IntegrityError` 兜底并发 ⇒ `ConflictError`；audit CREATE）。
- `backend/app/api/v1/system_config.py`：`POST ""` → `201`，`getAdminOnlyActor`，commit + refresh + `_applyRuntimeSideEffect`。
- `frontend/src/api/systemConfig.ts`：`SystemConfigCreate` + `createSystemConfig`。
- `frontend/src/pages/AdminSystemConfigPage.tsx`：`modalMode: create|edit`；新建/编辑共用表单；
  key/说明在编辑态只读、新建态可填；提交按模式分流；`toNullableText` 统一空串→null。
- `frontend/src/i18n/zh-CN.ts` / `en-US.ts`：新增动作/标题/校验/成功失败文案；编辑态 key 说明
  改为「参数名为不可变主键，创建后不可修改」。

## 6　测试

- 后端（真实 PG + 完整 API 链路，`backend/app/tests/integration/test_system_config_admin.py`）：
  `TestSystemConfigCreate` 新增 12 例（201+持久化、audit CREATE、value/description 省略、
  重复 key 409 不覆盖、非 admin 403 不写入、6 组非法 key 422、value 超长 422）；
  该文件 `./scripts/run_local_tests.sh app/tests/integration/test_system_config_admin.py -q` ⇒ **21 passed**。
- 前端（Vitest）：`systemConfigApi.test.ts` +1（POST 契约）；`AdminSystemConfigPage.test.tsx` +3
  （新增按钮、新建流程调用 `createSystemConfig`、非法 key 拦截不发请求）⇒ **2 文件 15 passed**；`tsc -b` 0。
- 覆盖率：本次只跑定向用例；全量覆盖率门禁由 CI 分片给出（按《开发流程规范》执行纪律）。

## 7　安全审查

- 写接口 `GET/PUT` 同级：`getAdminOnlyActor`（非 admin 403）；router 级已有
  `mustChangePasswordGuard` / `rateLimitDep` / `getDataAccessScope`。
- 输入校验在 DTO 边界（长度 + 正则），拒绝空白/中文/数字开头/斜杠/超长；ORM 参数化，无拼接 SQL。
- 不返回敏感信息；审计留痕 CREATE（actor + after）。**未发现 CRITICAL/HIGH/MEDIUM**。

## 8　部署验证

- 无迁移、无新表/新列，无需 alembic。
- 发版后冒烟：`POST /api/v1/admin/system-config` 未登录 401/403、admin 201、
  重复 key 409（可用测试 key 后删除——本工具不提供 DELETE，测试时用一次性 key 或只做只读冒烟：
  admin GET 列表可见新增行；上线不预置任何 key）。
- 回滚：回退 backend/frontend 镜像即可（无数据模型改动；新增的行保留不影响旧版本，旧版本照常读）。

## 9　关联

- wiki：[admin-console-observability.md](../../../wiki/admin-console-observability.md)（端点表 / 鉴权分层 / 时序图 / API 约定）
- rules：[开发流程规范.md](../../../rules/开发流程规范.md)、[变更记录强制规范.md](../../../rules/变更记录强制规范.md)、[界面可用性与可理解性规范.md](../../../rules/界面可用性与可理解性规范.md)
- 关联变更：[2027-01-02-release-0102-q4v1301/runbook.md](../2027-01-02-release-0102-q4v1301/runbook.md) §12
- MEMORY：[qa-system-system-config-create-0102.md](../../../../../.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-system-config-create-0102.md)
