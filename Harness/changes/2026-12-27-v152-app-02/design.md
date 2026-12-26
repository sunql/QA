# V1.5.2 第二批首轮 · A6 · APP-02｜设计（design）

边界（总控 §2.1）：本包独占 R6～R9（用户目录、首页入口、问答模式切换、应用会话与请求调度）；
**不重建**查询 / 授权判定 / 用量聚合；复用 `ai_application_resolution` 与 `ai_application_runtime`
的既有裁决与记录；向 A3 交 `RunRead`，向 D2 交版本与拒绝回执，向 D3 交运行关联键；不改 `#317` 管理端组件。

## 1. 后端

### 1.1 R6 普通用户目录 `GET /api/v1/me/ai-applications`

- 独立模块 `api/v1/me_ai_applications.py`，前缀 `/me/ai-applications`（**避开** `/api/v1/ai-applications/{appKey}` 动态段）；
- 注册在 `main.py` 与 `tests/_testapp.py` 的 `if settings.enableAiApplications:` 同一开关块；关 ⇒ 整组不注册（404，前端隐藏入口）；
- 鉴权 `getCurrentUser`（登录即可，权限由服务端 DB 身份解析），不放宽管理 GET；
- 服务 `services/me_ai_applications.py`：
  1. `resolveIdentity(session, user)` **只解析一次**（users / user_roles / user_organizations 各 1 次查询）；
  2. 批量加载 ACTIVE 应用、灰度/稳定版本、全部授权行（各 1 次查询，不逐卡重复加载身份或授权）；
  3. 纯内存预筛：版本命中规则与 `resolveApplication` 一致（灰度受众优先 → 稳定活动版）、
     `_grantMatches` / `_policyCheck` / `_authorizedOrganizations`；
  4. 通过预筛者复用同一 `_resolveAuthorized`（新增可选 `grants=` 参数避免重复查询）完成授权/角色/组织/
     资源可用性裁决；单应用领域异常（`PermissionDeniedError` / `ConflictError` / `NotFoundError`）隔离跳过，
     系统错误向上抛出（500，前端显式错误 + 重试）；
  5. 排序按 `app_key`；**先得到全部获准结果再计算 total 与分页**（未授权应用不进入计数）；
- 最小返回（`MyAiApplicationItem`）：`appKey` / `appName` / `versionNo` / `description`（可公开说明）；
  不暴露其他应用数量、完整清单、提示词、凭据、授权名单；
- 参数 `limit`（默认 20，1–100）/ `offset`（默认 0）；响应 `{items,total,limit,offset}`。

### 1.2 R9 本人会话 / 运行分页索引（复用现有表，不另建聊天存储）

- `GET /api/v1/ai-applications/{appKey}/sessions?limit=&offset=`（`SessionIndexRead`）：
  - 先 `resolveApplication` 重验当前权限/应用状态/资源可用性（撤权/停用/退役即拒绝）；
  - 按 `principal = 当前 DB 身份` + `app_key` 收窄；按 `created_time desc, id desc`；
  - 仅返回 `sessionId / appKey / versionNo / hitType / status / createdTime`（必要标识与时间）。
- `GET /api/v1/ai-applications/{appKey}/sessions/{sessionId}/runs?limit=&offset=`（`RunIndexRead`）：
  - 复用 `_loadSessionOwned`（本人 + 应用归属，不可见即 404）+ `authorizePinnedVersion`（原版本快照重验权限与资源）；
  - 仅返回 `runId / executionId / versionNo / status / createdTime / finishedTime`（必要标识与时间）；
    问题原文由 `GET /runs/{runId}`（`RunRead.question`，可为空）返回，旧运行缺正文时前端明确提示，不伪造。
- `RunRead` 增加可选 `question` 字段（`None` 默认）供恢复展示原问题；其余字段不变（交 A3 的契约保持原形状，新增字段向后兼容）。
- 无新迁移、无新表、无新列；会话/运行仍是既有 `ai_application_session` / `ai_application_run`。

### 1.3 既有行为复用与版本语义

- `resolveApplication` / `getSession` / `resumeSession` / `getRun` / `resumeRun` / `getRunEvidence` 语义不改；
- 恢复沿用会话/运行固定的版本快照；版本退役 (`VERSION_RETIRED`) / 资源失效 (`VERSION_RESOURCES_UNAVAILABLE`) /
  应用停用/退役为 409 领域码，前端显式提示新建会话（不静默迁移）；
- 撤灰后新会话按受众规则走稳定版；旧灰度会话按原快照重验（当前实现 `authorizePinnedVersion` 对 VALIDATED 版本
  仍可重验通过），新解析/新会话只走稳定版（已与 D2 交接口径）。

## 2. 前端

### 2.1 类型与 API（`types/aiApplications.ts`、`api/aiApplications.ts`）

新增普通用户运行时函数（全部经 `httpClient`，支持 `AbortSignal`，`appKey`/`sessionId`/`runId` 路径编码）：
`listMyAiApplications`、`resolveMyAiApplication`、`createMyAiApplicationSession`、`getMyAiApplicationSession`、
`queryMyAiApplication`、`listMyAiApplicationSessions`、`listMyAiApplicationRuns`、`getMyAiApplicationRun`、
`getMyAiApplicationRunEvidence`。管理端函数与管理页组件不改。

### 2.2 目录共享缓存（`stores/aiAppDirectoryStore.ts` + `hooks/useAiAppDirectory.ts`）

- 身份键 = `user.id : user.username : 排序后的 organizations`（`/auth/me` 未回时等待不发请求）；
- 同身份 `ensureLoaded` 用 in-flight promise 去重；首页与 `/chat` 选择器共用同一结果；
- 换账号 / 切组织（身份键变化）→ reset + 重新加载；`onUserSwitch`（登录/登出/401）→ reset；
- 404 = 开关关闭 ⇒ `disabled`（隐藏入口）；其他错误 ⇒ `error`（显式提示 + 重试）；
- **目录卡片只用于列表展示**：进入应用时必须再 `GET resolve`。

### 2.3 应用模式状态机（`stores/aiAppChatStore.ts` + `utils/aiAppRuntime.ts`）

- 与 `chatStore` 完全分离：不继承通用历史、不伪造 `datasourceId`、不复用通用 SSE；
- 调度：`GET resolve`（进入/深链/刷新/前进后退/换人均重新解析）→ 用户实际发送时才 `POST sessions`
  （`loading` 同步置位防双击/重渲染）→ `POST query`（仅 `sessionId` / `question` / 契约允许的 `filters` / `parameters`）；
- 请求代次 `appRequestGen` + 模块级 `AbortController`：切换应用 / 切换会话 / 新建会话 / 换人 / 登出时
  `abort` 并递增代次，所有 await 后检查代次丢弃迟到回包，同时清空消息 / 引用 / 证据 / 会话 / 加载态；
- 结果不明（网络/超时）回收：按会话运行索引读取**新出现**的运行（`GET runs/{runId}`）补回，**不重复 POST**；
  无新运行则显示显式错误；失败**不自动改走通用问答**；
- `RunRead` 映射（`mapRunToAssistantFields`）：只取服务端可展示 `answer` 文本与显式状态 / 降级原因；
  不自行算数、不制造可点击数字/下钻目标（A3 接管统一映射）；`result.answer` 缺失时显示明确状态/错误；
- 版本一致性：`resolve` 与目录卡片、`createSession`、`query` 的 `versionNo`/`manifestDigest` 不一致时以服务端实际结果为准，
  更新当前应用版本并显示提示；恢复历史时若原快照版本与当前版本不同，显示「按原版本 vN 恢复」，不与新版本结果混用；
- 恢复只读：`GET session`（重验）→ `GET sessions/{id}/runs` → 逐条 `GET runs/{runId}` → 末条 `GET evidence`；
  不调用 `POST sessions/query`，不新增运行；原版本失效（409）显示「原版本已失效，请新建会话」按钮，不静默迁移；
  无问题正文（`question=null`）显示明确占位，不伪造原问题；
- 撤权/资源失效/不可见（403/404/409 受限类）：清空当前消息/会话/历史并进入 `unavailable`（不泄露详情），
  提供「返回通用问答」；下一次访问重新解析/重验；
- `onUserSwitch` 重置应用状态与目录缓存；**不写 localStorage 保存会话正文或授权**。

### 2.4 页面与组件

- `HomeDashboardPage` 增加 `components/home/HomeMyApplicationsCard.tsx`（「我的 AI 应用」）：
  加载 / 空态 / 失败重试 / 中文提示 / 键盘可达（antd Button）；开关关闭隐藏；点击进入 `/chat?appKey=…`；
  不改动其他首页块与收藏逻辑；不增加应用收藏；
- `ChatPage` 增加「通用问答 / 可用应用」选择器（`ChatModeBar`）与 `?appKey=` 深链；无 `appKey` 时通用模式
  原样保留（`chatStore`、`/chat/stream`、历史面板、导出）；带 `appKey` 时只渲染应用模式：
  - 显示应用名称 / 版本 / 当前范围（授权组织 + 有效角色），**隐藏**数据源与模型覆盖项；
  - `AiAppMessageList` / `AiAppChatPanel` / `AiAppHistoryPanel` 三个小组件（页面文件保持可控）；
  - 不可用 → 非泄露提示 + 手动「返回通用问答」；解析系统错误 → 重试 + 返回；版本失效 → 新建会话；
- `i18n` zh-CN / en-US 同步新增 `aiApp.*` 键（含占位符文案）；未新增页面路由。

## 3. 跨包交接

- **A3**：`deliverables/run-samples.json`（正常 / 缺目标 / 降级 / 拒绝四份 `RunRead` 形状样例）；
- **D2**：`deliverables/access-trace.csv`（稳定 / 灰度 / 撤灰 / 撤权 + 无权限）、`deliverables/identity-samples.md`；
- **D3**：`deliverables/run-links.csv`（`appKey/versionNo/sessionId/runId/executionId/manifestDigest`，恢复不新增运行）、
  `deliverables/event-fields.md`。
