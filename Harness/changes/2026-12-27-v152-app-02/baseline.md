# V1.5.2 第二批首轮 · A6 · APP-02｜基线（baseline）

- **日期**：2026-12-27
- **worktree**：`/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v152-a6`
- **分支**：`feat/v152-a6`（`origin/main` = `fac5c55ffa6f9db48746f3b3da54d9d487b8208c`，已含第 1 批全部合并 + 第 12 次 CI 基线重算；未 rebase/merge）
- **迁移**：**本包零迁移**；基线迁移文件末位 `0233_v152_int02_semantic.py`（未新增/未修改）
- **开关**：`ENABLE_AI_APPLICATIONS`（`backend/app/config.py`）默认 **False**；`/api/v1/ai-applications` 与新增 `/api/v1/me/ai-applications` 均在该开关下整组注册（关 = 404）
- **隔离环境**：PostgreSQL `5434 / qa_metadata_test_v152_a6`、Neo4j `7688`；未触碰 5433 生产库、未 push / 未开 PR / 未合并 / 未动生产

## 1. 基线事实（T01 源码定位）

| 项 | 基线事实 | 位置 |
|---|---|---|
| 管理面 | `/api/v1/ai-applications` 仅管理员（`requireAdminUser`）；列表 `GET /`、详情/授权/版本发布/灰度/回退/停用/退役/设计器 | `backend/app/api/v1/ai_applications.py` |
| 运行面 | `GET /{appKey}/resolve`、`POST /{appKey}/sessions`、`GET/POST /{appKey}/sessions/{sessionId}/(resume)`、`POST /{appKey}/query`、`GET/POST /{appKey}/runs/{runId}/(resume|evidence)`、`GET /{appKey}/citations/{citationId}`、`POST /{appKey}/tools/guard` —— 全部 `getCurrentUser` + 服务端解析权限 | `backend/app/api/v1/ai_applications.py`、`services/ai_application_runtime.py` |
| 统一解析 | `resolveIdentity`（DB 权威角色/组织）→ 应用状态/授权/角色策略/组织范围/资源可用性 → 灰度受众优先否则稳定版 | `backend/app/services/ai_application_resolution.py` |
| 普通用户目录 | **基线不存在**（无 `/api/v1/me/*` 用户应用目录；管理列表对非管理员 403） | 全仓检索确认 |
| 会话/运行发现 | 基线**只有按 ID 查询**（`GET /sessions/{sessionId}` / `GET /runs/{runId}`），没有本人 + 当前应用范围内的分页索引 | `services/ai_application_runtime.py` |
| 前端 | 只有管理端 `AiApplicationsPage` / `api/aiApplications.ts`（管理 + 设计器）；`/home` 无「我的 AI 应用」；`/chat` 只有通用问答（`chatStore` 要求 `datasourceId`、走 `/chat/stream`） | `frontend/src/pages/HomeDashboardPage.tsx`、`ChatPage.tsx`、`stores/chatStore.ts` |
| 管理页中文化 | `#317` 另有在途 PR ⇒ 本包**未改** `AiApplicationsPage` / 管理面板组件 | 无 diff |

## 2. 测试身份 / 应用 / 版本（隔离夹具）

来源：`backend/app/tests/integration/_v14_p108_support.py`（真实 PG 行，经管理 API 建应用/授权/发布）：

| 身份别名 | 角色 | 组织 | 预期 |
|---|---|---|---|
| `p108-admin` | `admin` | `A` | 管理面可发布/授权/撤权 |
| `p108-proc` | `P108_PROC_VIEWER` | `A` | 采购应用可见；生产不可见 |
| `p108-proc-ab` | `P108_PROC_VIEWER` | `A`,`B` | 采购可见；看不到 `p108-proc` 的会话 |
| `p108-prod` | `P108_PROD_VIEWER` | `PLANT` | 生产应用可见；采购不可见 |
| `p108-dual` | `P108_PROC_VIEWER` + `P108_PROD_VIEWER` | `A`,`PLANT` | 采购（非灰度受众）+ 生产双可见 |
| `p108-none` | `viewer` | 无 | 目录空列表；运行面 403 |

发布应用键（夹具）：`procurement-readonly`（采购只读，D1–D7 数据集）、`production-plan-attainment`（生产达成率 110/150=73.33%，组织范围 `PLANT`）。
稳定/灰度版本：基线 v1 STABLE；测试中新建 v2 经 `gray`（受众 `userIds:["p108-proc"]`）→ 撤灰 → 发布 v3 / 退役 v1 用于版本快照与失效场景。

## 3. 已满足且有等效证据的条目（直接引用，未重写）

| 能力 | 既有证据 |
|---|---|
| 应用发布 / 授权 / 灰度 / 撤灰 / 回退 / 停用 / 撤权 | `backend/app/tests/integration/test_v15_int_04_apps.py`（C05/C08 等） |
| 统一解析与运行时权限（灰度命中、组织范围、资源可用） | `test_v15_int_04_apps.py`、`test_v14_p108_runtime.py` |
| 跨用户/跨应用会话/运行/证据拒绝 | `test_v15_int_04_apps.py::test_c04_exclusiveUsers_swapRunSessionEvidenceHandles_denied` |
| 运行契约 `manifestDigest` / 显式降级 | `test_v15_int_04_apps.py::test_v152_runContract_success_unauthorized_noData_traceable`、`ai_application_result_adapter.py` |
| 查询口径（采购 A=60 / 甲=30 / 生产 73.33%） | `ai_application_query.py` 与上述集成测试 |
| 通用问答 `/chat` 与 `/chat/stream` | 现有 `test_v15_chat_02_analysis.py`、前端 `ChatPage.test.tsx` 等回归 |

## 4. 本包识别的最小缺口（Δ）

1. 普通用户无应用目录（首页无卡片、选择器无数据源）；
2. `/chat` 无「通用问答 / 应用」模式切换与 `appKey` 深链，应用模式调度缺失（基线所有提问强制 `datasourceId` 走通用 SSE）；
3. 无本人 + 当前应用范围内的会话 / 运行分页索引，重登后无法从服务端找回；
4. 应用模式缺少请求代次/取消、防双击建会、版本变化提示、撤权清屏与版本失效显式新建；
5. 跨包交接件（RunRead 样例、访问轨迹、运行关联键）缺失。
