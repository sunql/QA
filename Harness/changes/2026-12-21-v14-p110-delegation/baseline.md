# 变更：v14-p110-delegation（P1-10 委托授权接线 · P1-10 ← P1-08）

- **日期**：2026-12-21
- **作者**：Claude（接线消费线执行）
- **Phase**：V1.4 · P1-10 委托授权接线（W4 阻塞解除后的补做）
- **工作区 / 分支**：`.worktrees/v14-deleg` / `fix/v14-p110-delegation`
- **基线**：`b0f71b71`（main；已 `git fetch origin main && git rebase origin/main`）
- **迁移版本**：**无新增**（`0225` 未启用；复用 P1-08 的 `0222` 表 + 接线消费线的 `0223`）
- **性质**：**只接线，不扩权**；委托未启用 / 应用未发布 / 版本停用 ⇒ 一律 403 或 503 拒绝。

## 1. 起点事实（接线前）

| 事实 | 证据 |
|---|---|
| 开放 API 的委托解析是**未配置占位** | `backend/app/services/open_api_adapter.py`：`UnconfiguredDelegationResolver.resolve()` 无条件抛 403 `CLIENT_NOT_AUTHORIZED` |
| 接线消费线 **W4 明确跳过**「P1-10 委托授权 ← P1-08」 | `Harness/changes/2026-12-20-v14-wiring/summary.md` §1 W4：⛔ 跳过（真实阻塞），理由 = P1-08 未合入 main |
| P1-10 原交付结论登记 T03 为**阻塞** | `Harness/changes/2026-12-20-v14-p110/summary.md` §2.4：T03 依赖「P1-08 应用版本（未开工）」 |
| **P1-08 现已合入 main** | `081c25c8 feat(p1-08): P1-08 · V1.4 AI 应用管理 … (#270)`；迁移 `0222_ai_applications.py`（`ai_application` / `ai_application_version` / `ai_application_grant` / `ai_application_session` / `ai_application_run` / `ai_application_gray_hit` / `ai_knowledge_snapshot` / `ai_application_eval_report` / `ai_application_dataset_row`） |
| P1-08 的授权解析已可用 | `app/services/ai_application_resolution.py`：`resolveApplication()`（灰度优先 → 稳定版；授权行 ∩ `rolePolicy.allowedRoles` ∩ 身份角色；组织范围；清单资源可用性） |
| 权威交接契约已就位 | `Harness/changes/2026-12-20-v14-p108/deliverables/p1-10-handoff.{md,json}` |

⇒ **W4 阻塞解除**：`UnconfiguredDelegationResolver` 从「唯一实现」降级为「未配置兜底」。

## 2. 接线前的行为基线（保持不变的部分）

| 面 | 接线前 | 接线后（开关关 / 无授权 / 应用不可用） |
|---|---|---|
| 开放 REST 主体解析 | 一律 403 `CLIENT_NOT_AUTHORIZED` | **逐字不变**（对外码与文案一致；内部审计原因码细化） |
| 领域端口 | `UnboundOpenApiDomainPort` ⇒ 503 | 不变（本包不绑定真实领域端口） |
| 外部 MCP 只读白名单 | `EXTERNAL_MCP_ALLOWED_TOOLS`（5 个只读工具） | **一字未改**（`mcp_external_guard` 未动） |
| 外部 MCP 身份 | `McpAuthMiddleware` → `authenticateBearer` | 不变（同一身份链路；禁用账号 401） |
| 路由表 | 353 条左右 | 路由面**不变**（未新增/删除路由） |

## 3. 环境（隔离）

| 项 | 值 |
|---|---|
| PostgreSQL | `postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v14deleg`（**禁用 5433**） |
| Neo4j | `bolt://localhost:7688`（**禁用 7687**） |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14deleg`；`MILVUS_URI=http://127.0.0.1:19531`（**未使用真实 Milvus**，本包只读路径不触达向量库） |
| pytest | 必须串行：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly ...` |
| 迁移 | `alembic upgrade head` ⇒ head = **0223**（0222 = P1-08，0223 = 接线消费线） |
