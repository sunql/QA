# V1.5.2 第二批首轮 · A6 · APP-02｜验证记录（verification）

- **任务包**：V1.5.2 · 第二批首轮 · A 线 · A6 · APP-02 已发布应用入口与智能问答贯通（P0）
- **分支 / 提交**：`feat/v152-a6`（基线 `fac5c55ffa6f9db48746f3b3da54d9d487b8208c`；代码提交 `4a914f0c`；本地，**未 push / 未开 PR / 未合并**）
- **迁移**：本包零迁移（不新增/不修改 alembic；基线末位迁移 `0233_v152_int02_semantic.py`）
- **开关**：`ENABLE_AI_APPLICATIONS` 默认关（未改默认值）；`/api/v1/ai-applications` 与新增 `/api/v1/me/ai-applications` 同开关整组注册
- **隔离环境**：
  - PG：`postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a6`（`qa-pg-a1` 独立库；未触碰 5433 生产库）
  - Neo4j：`bolt://localhost:7688`
  - 测试串行：`/tmp/qa_pytest_lock.py`（同机同刻仅一个 pytest）
  - 前端：Vitest jsdom（`setup.ts` 真实 i18n；无浏览器现场抓取 ⇒ 见 §4）

## 0. 测试证据总表

| # | 命令（工作目录） | 退出码 | 结果 | 备注 |
|---|---|---|---|---|
| B1 | `TEST_DATABASE_URL=…/qa_metadata_test_v152_a6 APP_ENV=test TEST_NEO4J_URI=bolt://localhost:7688 pytest -q -p no:randomly app/tests/integration/test_v152_app02_entry.py`（`backend`，经 lock） | **0** | **6 passed**（14.58s） | APP-02 新增真实 PG + 完整 API 链路测试（含分页用例） |
| B2 | `pytest -q -p no:randomly app/tests/integration/test_v152_app02_entry.py app/tests/unit/test_feature_flags_two_state.py app/tests/integration/test_v15_int_04_apps.py app/tests/integration/test_v14_p108_runtime.py app/tests/integration/test_route_auth_guard.py app/tests/integration/test_governance_write_route_auth.py app/tests/unit/test_v15_int_04_contract.py`（`backend`，经 lock） | **0** | **183 passed**（140.64s，1 warning = pymilvus `pkg_resources` 弃用） | 新增文件 5 例（当时）+ 既有回归；之后仅补 1 个分页用例并在 B1 单跑通过（代码未变） |
| B3 | `.venv/bin/ruff check app/services/me_ai_applications.py app/api/v1/me_ai_applications.py app/api/v1/ai_applications.py app/services/ai_application_resolution.py app/services/ai_application_runtime.py app/domain/ai_application_schemas.py app/tests/integration/test_v152_app02_entry.py`（`backend`） | **0** | All checks passed | 本包新增/改动逻辑文件；`main.py` / `_testapp.py` / 既有单测文件的 import 排序为基线既有风格，未顺手重排 |
| F1 | `npx tsc -b`（`frontend`） | **0** | 无错误 | 类型检查（含新增测试文件） |
| F2 | `npm run build`（`frontend`） | **0** | `✓ built in 4.63s`（4568 modules） | 生产构建 |
| F3 | `npx vitest run src/pages/__tests__/v152_app02_entry.test.tsx src/tests/aiAppChatStore.test.tsx src/tests/aiAppRuntime.test.ts src/api/__tests__/aiApplications.test.ts src/tests/ChatPage.test.tsx src/tests/HomeDashboardPage.test.tsx src/tests/pages.test.tsx src/pages/__tests__/v15_chat_02.test.tsx src/pages/__tests__/p1_08.test.tsx src/i18n/i18n.test.ts src/tests/listPaginationTemplate.test.ts`（`frontend`） | **0** | **11 文件 / 164 passed** | 新增 + 直接受影响回归（含 i18n 双语、分页模板守卫、既有 ChatPage/Home/pages/管理页） |
| F4 | `npx vitest run --coverage --minWorkers=2 --maxWorkers=4 > /tmp/a6_frontend_coverage_final.log 2>&1; echo $?`（`frontend`） | **0** | **353 文件 / 3497 例通过**（199.12s）；All files Stmts **88.26%** / Branch **82.79%** / Funcs **82.08%** / Lines **88.26%**；摘要无 `Errors` 行 | 全量覆盖率（funcs ≥ 80%）；摘要无 `Errors` 行 |
| G1 | `git diff --check`（worktree 根） | **0** | 无空白错误 | — |

> **重试记录**：第一次全量覆盖率按默认并行度运行（机器上同时有多条工作区 pytest / 前端任务），出现 5 个**与本站无关**的用例 15s 超时
> （`DataQualityPage.extra.test.tsx` 2 例、`KpiCatalogPage.test.tsx` 1 例、`OntologyPage.test.tsx` 2 例；`ProcurementPendingDeliveryPage` 已知 flaky 未触发）；
> 单独重跑这三个文件 **3 文件 / 102 passed（退出码 0）** 确认与本站改动无关；最终覆盖率以 F4 记录为准。

## 1. 后端（真实 PostgreSQL + 完整 API 链路）

新增 `backend/app/tests/integration/test_v152_app02_entry.py`（**新增 integration 文件 = 1，需 B5 计入 CI 分片/基线**；
另修改既有 `app/tests/unit/test_feature_flags_two_state.py` 的开关表，无新增 unit 文件）。覆盖：

1. **R6 目录授权 / 分页 / 管理面不变**（`test_r6_directory_authorization_pagination_and_admin_unchanged`）：
   - `p108-proc` 目录只含 `procurement-readonly`（`appKey/appName/versionNo/description` 最小字段，
     无提示词/授权名单/凭据/其他应用计数），`total=1`；`p108-prod` 只见生产；`p108-none` 空列表 `total=0`；
   - 普通用户 `GET /api/v1/ai-applications` 仍 `403`；
   - 第二授权应用后 `limit=1&offset=0/1/5` 分页与 `total=2` 只基于获准结果，`p108-none` 仍 `0`。
2. **R6 灰度 / 停用 / 单应用异常隔离**（`test_r6_directory_gray_disabled_and_single_app_isolation`）：
   - 灰度受众 `p108-proc` 目录 `versionNo=2`；非受众 `p108-dual` 稳定 v1；撤灰后回 v1；
   - 发布后资源失效应用（缺失知识快照）被隔离跳过，其他应用 `total=1`；
   - 停用应用不进入目录（`items=[] total=0`）。
3. **R6 查询次数**（`test_r6_directory_query_count_no_per_card_identity_reload`）：
   - 用 SQLAlchemy `before_cursor_execute` 统计：1 个获准应用 vs 2 个获准应用，`users` / `user_roles` /
     `user_organizations` / `ai_application_version` 查询次数**保持不变**；`ai_application` 与 `ai_application_grant` 各恒为 1 次；
     身份表查询有界（不随卡片重复加载）。
4. **R9 会话/运行索引、跨用户/跨应用、撤权与不新增运行**（`test_r9_session_index_ownership_cross_app_revocation_and_no_new_run`）：
   - 会话索引只返回必要标识与时间（字段集合断言）；`p108-proc-ab` 同角色看不到 `p108-proc` 会话（`total=0`）；
   - 跨用户/跨应用访问会话/运行/证据 ⇒ `404`（不泄露）；未授权应用列表 ⇒ `403`；
   - 运行索引无问题正文；恢复只读（`GET session` / `GET runs index` / `GET run` / `POST resume` / `GET evidence`）
     前后 `ai_application_run` 行数相等；`GET run` 的 `question` 保留原问题；
   - 撤权后：目录 `[] total=0`；`resolve` / `sessions` / `runs` / `run` / `evidence` / `resume` 全部 `403`；生产应用不受影响。
5. **R9 灰度、撤灰、版本变化与退役**（`test_r9_gray_withdraw_version_pinning_and_retired_version`）：
   - 灰度受众新会话命中 v2；非受众 v1；撤灰后新解析/新会话只走稳定 v1；旧灰度会话与旧运行按原版本快照重验可读（`versionNo=2`，不静默迁移）；
   - 发布 v3 后新解析 v3；旧会话查询沿用 v1 快照；`resolve` 与新建运行 `manifestDigest` 一致、与旧版本不同；
   - 退役 v1 后旧会话/旧运行 `409 VERSION_RETIRED`（前端显式提示新建）。
6. **R9 索引分页**（`test_r9_session_and_run_index_pagination`）：
   - 两会话 `limit=1&offset=0/1` 返回不同会话、`total=2`；超界 `offset=9` 空 items、total 不变；会话内运行索引按 session 收窄。

既有回归（B2，**183 passed**）覆盖：INT-04 真实运行/灰度/撤权（`test_v15_int_04_apps.py`、`test_v14_p108_runtime.py`）、
统一解析/计划/运行契约（`test_v15_int_04_contract.py`）、开关两态表（含新增 `/api/v1/me/ai-applications` 开/关前缀）、
路由鉴权守卫（`test_route_auth_guard.py`）、治理写入口鉴权（`test_governance_write_route_auth.py`）。

## 2. 前端

### 2.1 类型与构建

- `npx tsc -b` 退出码 0；`npm run build` 退出码 0（`✓ built in 4.63s`，4568 modules）。
- 未新增 `api/*.ts` 导出函数而未测：新增的 9 个普通用户运行时 API 函数在既有
  `src/api/__tests__/aiApplications.test.ts` 中**直接 import 真实现 + 只 mock `httpClient`** 逐项断言（方法/URL 编码/payload/signal）。

### 2.2 定向测试（164 passed）

- `src/pages/__tests__/v152_app02_entry.test.tsx`（新增，21 例）：
  - R8 首页卡片（授权/空态/失败重试/404 隐藏/加载/超出数量提示/键盘进入 `/chat?appKey=`）；
  - R7 深链进入应用（名称/版本/范围、隐藏数据源与模型、resolve→sessions→query 顺序与载荷、不带 model/version/授权范围/SQL、
    不走通用 SSE、不制造可点击数字）；双击/并发只建一会；结果不明按运行索引恢复不重复 POST；失败显式错误不改走通用问答；
    解析错误重试；版本变化（目录 vs resolve / session vs run）提示；服务端无回答/运行失败明确状态；
  - R9 服务端索引恢复（原版本快照、已恢复标记、无新会话/新运行）、无问题正文占位、原版本失效显式新建、
    撤权清空并返回通用问答、历史分页加载更多、直达/浏览器前进后退同一解析逻辑、迟到回包按代次丢弃、换账号/切组织清缓存重载。
- `src/tests/aiAppChatStore.test.tsx`（新增，9 例）：证据非权限失败不阻塞回答、query 版本变化提示、恢复系统错误/撤权/空运行、
  历史加载失败/撤权/重试、恢复失败不重复 POST、消息列表兜底/恢复中/恢复错误空态、历史面板错误/加载态、输入面板空/加载/Enter。
- `src/tests/aiAppRuntime.test.ts`（新增，5 例）：`RunRead` 映射（answer / 缺失 / 失败 / 降级原因过滤）、错误分类（中止/403/404/409/版本/未知）、
  引用提取、身份键（组织排序、无用户）。
- 回归：`ChatPage.test.tsx` 20、`HomeDashboardPage.test.tsx` 9、`pages.test.tsx` 5、`v15_chat_02.test.tsx` 7、
  `p1_08.test.tsx` 15（管理页未改）、`i18n.test.ts` 25（zh/en 键集一致）、`listPaginationTemplate.test.ts` 9（无新增硬编码分页）。
- 覆盖率定向观察（仅新文件）：`utils/aiAppRuntime.ts` 100%、`stores/aiAppChatStore.ts` 语句/函数 100%、`AiApp*` 组件 99.7% 语句、
  `HomeMyApplicationsCard.tsx` 100%、`useAiAppDirectory.ts` 91.3%；全量门禁见 F4。

### 2.3 全量覆盖率门禁

```bash
cd frontend
npx vitest run --coverage --minWorkers=2 --maxWorkers=4 > /tmp/a6_frontend_coverage_final.log 2>&1
echo $?
```

**结果：退出码 0 · Test Files 353 passed (353) · Tests 3497 passed (3497)**（199.12s，`--minWorkers=2 --maxWorkers=4`）。

覆盖率 All files：Stmts **88.26%** / Branch **82.79%** / Funcs **82.08%** / Lines **88.26%**（functions ≥ 80% 达标）；
摘要**无 `Errors` 行**；未触发已知 flaky。

新文件覆盖率（定向观察）：`utils/aiAppRuntime.ts` 100%（语句/分支/函数/行）、`stores/aiAppChatStore.ts` 语句/行/函数 100%、
`components/chat/AiApp*` 99.7% 语句、`components/home/HomeMyApplicationsCard.tsx` 100%、`hooks/useAiAppDirectory.ts` 91.3%、
`api/aiApplications.ts` 全量口径 96.55% 语句 / 100% 函数（新增 9 个运行时函数均已直接 import 真实现测试）。

> 重试说明：更早一次按默认并行度的全量运行因机器同时跑多条工作区任务，有 5 个与本站无关的用例 15s 超时
> （`DataQualityPage.extra.test.tsx` 2 例、`KpiCatalogPage.test.tsx` 1 例、`OntologyPage.test.tsx` 2 例）；
> 那 3 个文件单独重跑 **102 passed（退出码 0）**；随后用 `--minWorkers=2 --maxWorkers=4` 重跑全量覆盖率，**353 文件 / 3497 例全绿、退出码 0**。

## 3. 验收矩阵（APP-02.C01～C09）逐条结论

| 编号 | 类型 | A6/隔离侧结论 | 证据 | 阻塞 / 待验 |
|---|---|---|---|---|
| APP-02.C01 | 改 | **隔离通过** | 后端 `test_r6_directory_authorization_*` / F3 首页卡片测试：甲见采购、乙空列表 `total=0` 无计数泄漏、普通用户管理 GET 403 | 真实浏览器现场抓取待验；#317 管理页中文化另 PR 未改 |
| APP-02.C02 | 改 | **隔离通过** | F3 首页点击/键盘、深链直达/刷新/前进后退、无效键非泄露提示+返回通用、进入不建会不自动发送 | 浏览器现场抓取待验 |
| APP-02.C03 | 改 | **隔离通过（入口接通）** | F3 应用模式无 datasourceId 校验、隐藏数据源/模型、resolve→sessions→query、响应含 versionNo/runId/executionId；后端 `test_v152_app02_entry` | 统一查询/真实回答映射归 A3（R1/R2 未完成 ⇒ 只签入口接通） |
| APP-02.C04 | 联 | **A6 侧样例就绪；联验待 A3** | 既有 `test_v15_int_04_apps.py` C02（60→30）/C03（73.33%）；`deliverables/run-samples.json` 正常/缺目标/降级/拒绝；显式降级 `degradation.degraded/reasons` | A3 统一映射/点击 D1、D6/证据同权（R1/R2）待回执 |
| APP-02.C05 | 改 | **隔离通过** | F3 切换应用/新会话取消并递增代次丢弃迟到回包、三类历史分离（app store 与 chatStore 分离）、双授权目录/解析后端测试；生产 73.33% 既有回归 | 真实浏览器双应用联动走查待验 |
| APP-02.C06 | 改 | **隔离通过** | 后端恢复只读不新增运行（行数相等）、跨用户/跨应用 404；F3 服务端索引恢复原快照/换账号清缓存/伪造他人会话拒绝；无 localStorage 正文/授权落盘 | 真实登出再登录浏览器流程待验 |
| APP-02.C07 | 联 | **A6 隔离部分通过；联验待 D2** | 后端灰度受众/非受众、撤灰后新会话稳定 v1、旧会话重验原快照；目录灰度版本号；F3 版本提示 | D2 用灰度/普通身份跨界面/开放 API/MCP 联验与回执 |
| APP-02.C08 | 联 | **A6 隔离部分通过；联验待 D2/A3** | 后端撤权后目录/resolve/会话/运行/证据/resume 全部拒绝；前端撤权清空受限内容并提示不可用；版本失效显式新建 | 收藏与报告/下载/受限摘要由 A3/D2 覆盖；浏览器待验 |
| APP-02.C09 | 验 | **A6 隔离通过；D3 统计待 D3** | 开关关闭 404 隐藏入口/旧链接明确不可用；网络错误可控且不重复 POST；双击只建一会；恢复不新增运行；F3 原首页/通用问答/管理页回归；F4 全量覆盖率 | D3 统计核对（运行不增计）待 D3；浏览器/部署现场待验 |

## 4. 未执行 / 待验项（不伪造外部证据）

- **真实浏览器抓取 C03/C04/C06/C08 脱敏回执**：未在隔离前后端真实栈 + 真实身份/模型上执行（缺现场环境与 A3/D2 回执）；
  当前以真实 PG 集成 + jsdom 组件/状态测试为「隔离通过」，现场**待验**。
- **A3 统一消息映射 / 下钻 / 收藏 / 报告下载**：本包只交 `RunRead` 样例与入口调度，未重建映射（R1/R2 待 A3）。
- **D2 三端（界面/开放 API/MCP）同发布号六份回执、真实 JWT**：待 D2。
- **D3 统计/重放/导出核对**：待 D3（已交 `run-links.csv` / `event-fields.md`）。
- **真实模型输出**：隔离环境模型不可用场景以既有 `LLM_UNAVAILABLE` 显式降级覆盖，未伪造回答。

## 5. 复跑条件

```bash
# 后端（独立测试库；不可指向 5433）
docker exec qa-pg-a1 sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE IF EXISTS qa_metadata_test_v152_a6;" -c "CREATE DATABASE qa_metadata_test_v152_a6 OWNER qa_user;"'
cd <worktree>/backend
APP_ENV=test TEST_NEO4J_URI='bolt://localhost:7688' \
TEST_DATABASE_URL='postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5434/qa_metadata_test_v152_a6' \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v152_app02_entry.py

# 前端
cd <worktree>/frontend
npx vitest run src/pages/__tests__/v152_app02_entry.test.tsx src/tests/aiAppChatStore.test.tsx src/tests/aiAppRuntime.test.ts src/api/__tests__/aiApplications.test.ts
npx vitest run --coverage --minWorkers=2 --maxWorkers=4 > /tmp/a6_cov.log 2>&1; echo $?
```
