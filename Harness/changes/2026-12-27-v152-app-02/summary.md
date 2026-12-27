# V1.5.2 第二批首轮 · A6 · APP-02｜总结（summary）

- **任务包**：V1.5.2 第二批（APP-02 增补版）· A6 · APP-02 已发布应用入口与智能问答贯通（P0 · 首轮）
- **分支**：`feat/v152-a6`（worktree `.worktrees/v152-a6`）—— **本地提交，未 push / 未开 PR / 未合并**
- **基线**：`origin/main` = `fac5c55ffa6f9db48746f3b3da54d9d487b8208c`（已含第 1 批全部合并 + 第 12 次 CI 基线重算）
- **提交**：代码 `4a914f0c（`feat(app02): 普通用户应用目录与会话索引 + /chat 应用模式贯通`）`（`feat(app02): …`）；归档 `docs(app02): …`
- **迁移**：**零迁移**（不新增/不修改 alembic；基线末位 0233）
- **开关**：未新增；`ENABLE_AI_APPLICATIONS` 默认 **关**（未改）；新增 `/api/v1/me/ai-applications` 沿用同一开关整组注册
- **隔离环境**：PG `5434 / qa_metadata_test_v152_a6`、Neo4j `7688`；未触碰 5433 生产库/生产环境
- **范围**：独占 R6～R9；**未重建**查询 / 授权判定 / 用量聚合；未改 `#317` 管理端组件（`AiApplicationsPage` 等）；未新增独立聊天页/应用市场

## 1. 一句话结论

补齐普通用户「已发布应用入口 → 智能问答贯通」的断点：新增最小返回的普通用户目录
`GET /api/v1/me/ai-applications` 与本人 + 当前应用范围内的会话/运行分页索引；
首页新增「我的 AI 应用」卡片、`/chat` 新增「通用问答 / 可用应用」切换与 `/chat?appKey=` 深链，应用模式独立调度
`GET resolve → POST sessions → POST query`（不伪造数据源、不复用通用 SSE、不继承通用历史），
具备请求代次/取消、防双击建会、版本变化提示、服务端历史恢复（只读不新增运行）、版本失效显式新建、
撤权清屏与返回通用问答等边界。R6～R9 隔离侧通过；A3/D2/D3 联验与真实浏览器现场**待验**（未代签）。

## 2. 复用 / 实际修改 / 剩余阻塞

### 2.1 复用（未重写）
- 既有运行时：`resolveApplication` / `authorizePinnedVersion` / `createSession` / `runQuery` / `getRun` / `getRunEvidence` 与
  `ai_application_query` 查询引擎（`ai_application_runtime.py`、`ai_application_resolution.py`）；
- 既有管理流程（发布/授权/灰度/撤灰/回退/停用/退役）与测试夹具（`_v14_p108_support.py`、`test_v15_int_04_apps.py`）；
- 既有通用问答 `/chat` + `/chat/stream` + `chatStore`（通用模式行为未改）；
- 既有首页聚合与收藏、i18n、列表分页模板守卫。

### 2.2 实际修改
- **后端**：
  - 新增 `api/v1/me_ai_applications.py`（`GET /api/v1/me/ai-applications`，避免动态 `/{appKey}`）；
    `main.py` 与 `tests/_testapp.py` 在 `ENABLE_AI_APPLICATIONS` 块内同步挂载；
  - 新增 `services/me_ai_applications.py`：身份只解析一次 + 应用/版本/授权批量加载 + 复用 `_resolveAuthorized`
    同一裁决（新增可选 `grants=` 避免重复查询）；单应用领域异常隔离；分页/total 只基于获准结果；本人会话/运行分页索引；
  - `api/v1/ai_applications.py` 新增 `GET /{appKey}/sessions`、`GET /{appKey}/sessions/{sessionId}/runs`（只读、重验）；
  - `ai_application_schemas.py`：新增目录/索引 DTO；`RunRead` 增可选 `question`；`ai_application_runtime._runToRead` 填 `question`；
  - `ai_application_resolution._resolveAuthorized` 增可选 `grants=`（向后兼容）；
  - 测试：新增 `tests/integration/test_v152_app02_entry.py`（6 例）；扩展 `tests/unit/test_feature_flags_two_state.py` 前缀。
- **前端**：
  - `types/aiApplications.ts` 增 APP-02 运行时类型；`api/aiApplications.ts` 增 9 个普通用户运行时函数（含 `AbortSignal`、路径编码），
    并在 `api/__tests__/aiApplications.test.ts` 直接测真实现（只 mock `httpClient`）；
  - 新增 `stores/aiAppDirectoryStore.ts` + `hooks/useAiAppDirectory.ts`（按身份隔离、in-flight 去重、404 隐藏、错误重试、换人/换组织清理）；
  - 新增 `stores/aiAppChatStore.ts` + `utils/aiAppRuntime.ts`（应用模式状态机、请求代次/abort、防双击建会、结果不明按运行索引恢复、
    只读历史恢复、版本提示、撤权清屏、`RunRead` 可展示内容映射）；
  - 新增 `components/home/HomeMyApplicationsCard.tsx`（首页「我的 AI 应用」）；
  - 新增 `components/chat/AiAppModeView.tsx` / `AiAppChatPanel.tsx` / `AiAppMessageList.tsx` / `AiAppHistoryPanel.tsx`；
  - `HomeDashboardPage.tsx` 接入首页卡片；`ChatPage.tsx` 接入模式选择器/深链（`/chat?appKey=…`）与应用模式视图；
    通用模式原逻辑保留；i18n zh-CN/en-US 同步新增 `aiApp.*`；
  - 测试：新增 `pages/__tests__/v152_app02_entry.test.tsx`（21 例）、`tests/aiAppChatStore.test.tsx`（9 例）、
    `tests/aiAppRuntime.test.ts`（5 例）。
- **归档 / 交接**：`Harness/changes/2026-12-27-v152-app-02/` 六件套 + `deliverables/`
  （`run-samples.json`、`access-trace.csv`、`run-links.csv`、`identity-samples.md`、`event-fields.md`）。

### 2.3 剩余阻塞（不清零、不代签）

| 阻塞项 | 责任方 | 复跑条件 |
|---|---|---|
| 统一消息映射 / analysisTarget / 点击 60 件得到 D1、D6 / 收藏与报告 | A3（R1/R2） | A3 交付映射签名与运行回执；A6 已交 `run-samples.json` |
| 三端（界面/开放 API/MCP）同发布号六份回执、真实 JWT、撤灰/撤权联合验收 | D2（R5） | D2 用同一发布号 + 普通/灰度/无权/撤权身份联验；A6 已交 `access-trace.csv` / `identity-samples.md` |
| 运营统计/重放/导出核对（恢复不重复计量） | D3（R11） | D3 消费 `run-links.csv` / `event-fields.md` 并单列 P1 |
| 真实浏览器抓取 C03/C04/C06/C08 脱敏回执 | 本包 / 发布负责人 | 起隔离前后端真实栈 + 真实模型/身份后按实操顺序执行（当前现场**待验**） |
| 真实模型输出 | A/B 线环境 | 隔离环境模型不可用时走显式 `LLM_UNAVAILABLE` 降级，未伪造回答 |
| CI 分片/基线 | B5 | **新增后端 integration 文件 1 个**：`backend/app/tests/integration/test_v152_app02_entry.py`（需计入基线；前端新增 3 个测试文件不在后端分片基线内） |

## 3. 下游交付与回执

| 接收方 | 交付物 | 状态 |
|---|---|---|
| A3 · CHAT-02 | `deliverables/run-samples.json`（正常/缺目标/降级/拒绝 `RunRead` 形状） | 待接收（首轮并行） |
| D2 · INT-05 | `deliverables/access-trace.csv`、`deliverables/identity-samples.md` | 待接收 |
| D3 · OPS-01 | `deliverables/run-links.csv`、`deliverables/event-fields.md` | 待接收 |

## 4. 测试与覆盖（详见 `verification.md`）

- 后端：新增 `test_v152_app02_entry.py` **6 passed（exit 0）**；合并回归 **183 passed（exit 0）**（含既有 INT-04 运行/灰度/撤权、
  开关两态、路由鉴权、治理写入口）。
- 前端：`tsc -b` exit 0；`npm run build` exit 0；定向回归 **11 文件 / 164 passed（exit 0）**；
  全量覆盖率 `npx vitest run --coverage --minWorkers=2 --maxWorkers=4`：**353 文件 / 3497 例通过**；All files Stmts **88.26%** / Branch **82.79%** / Funcs **82.08%** / Lines **88.26%**（退出码 0，摘要无 `Errors` 行）。
- 跳过 = 0；未调低阈值；未改 alembic / CI 工作流 / 基线文件；`git diff --check` 清洁。

## 5. 分别判断（不代签）

| 维度 | 结论 | 依据 |
|---|---|---|
| **可合并** | 是（本地分支自测通过；待负责人 review / push） | B1/B2/F1–F4 见 `verification.md`；未 push/合并 |
| **可联调** | **入口与契约就绪**；统一查询/映射联调待 A3 | 后端运行面/索引/拒绝语义就绪；`run-samples.json` 已交；A3 R1/R2 未完成 ⇒ 只签入口接通 |
| **可验收** | **部分（仅隔离）**：C01–C03/C05/C06/C09 隔离通过；C04/C07/C08 联验待 A3/D2/D3；现场浏览器待验 | `verification.md` §3；未签 G1–G5 |
| **可启用** | **否**：`ENABLE_AI_APPLICATIONS` 默认关；未部署/未放行流量；联合验收未完成 | 开关默认关；未触碰生产 |
