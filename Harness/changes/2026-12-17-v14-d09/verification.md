# D09 · 验证记录（启动校验与路由去重）

> 环境：专用 PG `qa_metadata_test_v14d09`（localhost:**5434**）· Neo4j `bolt://localhost:7688` ·
> Milvus 库 `qa_v14d09` · alembic head **0218** · 分支 `feat/v14-d09`
> 代码 commit `7a1dd691`（基线 `55a8f2db`）· 全部 pytest 经 `/tmp/qa_pytest_lock.py` 串行锁

## 0. 复跑前置

```bash
cd <worktree>/backend
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14d09'
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI='bolt://localhost:7688'
export NEO4J_URI='bolt://localhost:7688'
export MILVUS_TEST_DB_NAME='qa_v14d09'
python3 /tmp/qa_pytest_lock.py ./.venv/bin/python -m pytest -q -p no:randomly <套件...>
```

## 1. D09.01 复现：重复注册（修复前）

工具（新增，**独立进程**枚举路由表）：

```bash
cd <worktree>/backend
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory \
  --out /tmp/d09_route_before.csv --check-duplicates
```

实测输出（**退出码 1**）：

```
[route_inventory] 路由清单已写入 /tmp/d09_route_before.csv（476 条 API 路由）
[route_inventory] API 路由数=476 重复注册组=5
  DUP GET /api/v1/auth/me × 2
  DUP GET /api/v1/auth/password-policy × 2
  DUP POST /api/v1/auth/login × 2
  DUP POST /api/v1/auth/logout × 2
  DUP PUT /api/v1/auth/me/password × 2
```

**依赖名差异**（同一 (method, path) 的两次注册，依赖集不同 —— 这是关键）：

| 路径 | 第一次注册（位置 ①，命中） | 第二次注册（位置 ②，被遮蔽） |
|---|---|---|
| `POST /api/v1/auth/login` | `rateLimitDep` + `_optionalCurrentUser` + `getDb` | **无 `rateLimitDep`** |
| `GET /api/v1/auth/me` | `rateLimitDep` + `getCurrentUser` + `getDb` | **无 `rateLimitDep`** |
| `GET /api/v1/auth/password-policy` | `rateLimitDep` | **无 `rateLimitDep`** |

⇒ ② 是一份**缺限流依赖**的影子路由。

### 1.1 为什么不能只看 OpenAPI / HTTP 次数（实测反证）

| 观测方式 | 修复前 | 修复后 | 能否判定「注册了两次」 |
|---|---|---|---|
| OpenAPI path 数 | 353 | 353 | **否**（重复被合并成一条） |
| OpenAPI 重复 operation id warning | **5 条** `UserWarning: Duplicate Operation ID` | **0 条** | 能，但只说明「id 撞了」，不说明依赖差异 |
| HTTP 请求计数 | 每次请求命中 1 条路由 | 同 | **否**（只反映被匹配到的那条） |
| **路由表枚举** | **476 条 / 5 组重复** | **471 条 / 0 组重复** | **能**（含依赖名） |

### 1.2 运行时到底命中了哪一条（实测）

`RATE_LIMIT_REQUESTS=3` 下连打 `POST /api/v1/auth/login` 6 次：

```
1 401 用户名或密码错误
2 401 用户名或密码错误
3 401 用户名或密码错误
4 429 请求过于频繁，请稍后再试
5 429 ...
6 429 ...
```

⇒ **当前限流生效**（命中 ①），重复注册**不是活跃的限流绕过**；
但 ② 的存在意味着「一旦 ① 被挪位/删除 ⇒ 限流静默消失」这一降级路径始终敞着。

## 2. D09.02 修复后核对

```bash
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory \
  --out /tmp/d09_route_after.csv --baseline /tmp/d09_route_before.csv \
  --diff-out /tmp/d09_route_diff.csv --check-duplicates
# 退出码 0
```

```
[route_inventory] API 路由数=471 重复注册组=0
[route_inventory] 差异行数：5
```

`deliverables/route-diff.csv` 全文（**只有 5 行**，全部是 auth 路由的「2 → 1」）：

| change | method | path | baseline_count | current_count |
|---|---|---|---:|---:|
| changed | POST | /api/v1/auth/login | 2 | 1 |
| changed | GET | /api/v1/auth/me | 2 | 1 |
| changed | POST | /api/v1/auth/logout | 2 | 1 |
| changed | PUT | /api/v1/auth/me/password | 2 | 1 |
| changed | GET | /api/v1/auth/password-policy | 2 | 1 |

**其余 471 条路由逐条未变**（差异表只有这 5 行 ⇒ 无「added」/「removed」）。

### 2.1 逐项核对（任务书 D09.02）

| 核对项 | 方法 | 结果 | 判定 |
|---|---|---|---|
| 白名单路径仍公开 | `test_route_auth_guard.py`（`PUBLIC_ROUTES` 集合相等 + 反向断言） | 通过 | PASS |
| 强制改密不误伤 auth | AST：唯一注册的 `dependencies` 不含 `mustChangePasswordGuard` | 通过 | PASS |
| 限流依赖不丢 | 运行时枚举：5 条 auth 路由生效依赖均含 `rateLimitDep` | 通过 | PASS |
| 路由生成不受影响 | OpenAPI path 数 353（前后一致）；重复 operation id warning 5 → **0** | 通过 | PASS |
| 其余路由不受影响 | `route-diff.csv` 只有 5 行 | 通过 | PASS |
| `_testapp.py` 两套 wiring 同构 | AST：`_testapp.py` 里认证 router 也恰好注册一次且带 `rateLimitDep` | 通过 | PASS |

### 2.2 两套 wiring 的**运行时**同构核对

源码形状（AST）之外，另做**运行时**核对：在同一进程里分别构建
`app.main.createApp()` 与 `app.tests._testapp.buildTestApp(None)`，
用 `iter_route_contexts()` 取**生效**依赖，比对认证路由集合与限流/改密守卫：

```
main.py auth routes: 5
_testapp auth routes: 5
same keys: True
  GET   /api/v1/auth/me                main(rateLimit=True,pwdGuard=False) test(rateLimit=True)
  GET   /api/v1/auth/password-policy   main(rateLimit=True,pwdGuard=False) test(rateLimit=True)
  POST  /api/v1/auth/login             main(rateLimit=True,pwdGuard=False) test(rateLimit=True)
  POST  /api/v1/auth/logout            main(rateLimit=True,pwdGuard=False) test(rateLimit=True)
  PUT   /api/v1/auth/me/password       main(rateLimit=True,pwdGuard=False) test(rateLimit=True)
```

⇒ 两套装配**完全同构**：路径集合一致、都带 `rateLimitDep`、都不带
`mustChangePasswordGuard`。

**更强的一条**（全量路由表逐条比对）：修复后 `main.py` 与 `_testapp.py` 的
**(方法, 路径) 集合完全相同** ——

```
main.py 路由数: 471   _testapp 路由数: 471
只在 main.py: 0
只在 _testapp: 0
_testapp 重复注册组: 0
```

⇒ 修前 `main.py` 是 **476** 条（多出 5 条重复）、`_testapp.py` 是 **471** 条；
修后两边**一模一样**。这既证明「重复注册只在 `main.py` 一侧」，
也证明**修复没有动到任何一条路由的语义**。

### 2.3 全量扫描：除 auth 外**没有第二处**重复注册

`route_inventory` 对**整个应用**（非只看 auth）枚举：修复后 **471 条 API 路由、
0 组重复** ⇒ 唯一的一处重复就是 auth。

**只登记不改**：`backend/app/api/v1/router.py` 定义了一个聚合 router
（内含 5 个子 router 的 `include_router`），但**全仓无任何地方 import 或挂载它**
（只在 `main.py` / `_testapp.py` 的**注释**里作为「FastAPI 0.141 prefix 双重叠加」
的历史说明出现）⇒ 死代码。若将来有人挂它，会在 5 个前缀上产生重复条目，
且其子路由**不带** `mustChangePasswordGuard`/`rateLimitDep`
⇒ **丢限流与鉴权**。本包**不动它**，只登记（守卫会立刻变红）。

## 3. D09.03 启动校验矩阵

完整矩阵见 `deliverables/startup-matrix.csv`（18 行）。摘要：

### 3.1 硬闸（**启动拒绝**，`raise ProductionConfigError` ⇒ 进程起不来）

仅在 `APP_ENV=production` 生效；任一不合规即拒绝：

| 校验项 | 不合规形态 | 证据 |
|---|---|---|
| `AUTH_MODE` | ≠ `real`（**漏设即默认 stub**，最常见形态） | `test_错误生产配置被拒绝[AUTH_MODE 非 real]` + `test_startup_gate.py::test_stub_mode_blocked` |
| `AUTH_STUB_ENABLED` | = `true`（策略闸，刻意比暴露面严） | 同上 + `test_stub_enabled_blocked` |
| `JWT_SECRET` | 为空 / `dev-secret-change-me` / `change-me-in-production` | 同上 + `test_default_jwt_secret_blocked` |
| `FERNET_KEY` | 未设置 | 同上 + `test_missing_fernet_key_blocked` |

合规模拟生产配置 ⇒ `validateProduction()` 返回 `None`（通过纯校验）。

### 3.2 软闸（**模块告警**，`logger.error`，**不阻塞启动**）

| 自检函数 | 触发条件 | 处置 |
|---|---|---|
| `productionAuthMisconfiguration` | 生产 + stub 鉴权 | 告警 |
| `semanticReleaseAuthMisconfiguration` | `ENABLE_SEMANTIC_RELEASE=1` + stub 头可达 | 告警 |
| `semanticRegistryNl2sqlAuthMisconfiguration` | `ENABLE_SEMANTIC_REGISTRY_NL2SQL=1` + stub 头可达 | 告警 |
| `semanticRegistryRagAuthMisconfiguration` | `ENABLE_SEMANTIC_REGISTRY_RAG=1` + stub 头可达 | 告警 |
| `knowledgeFacadeAuthMisconfiguration` | `ENABLE_KNOWLEDGE_FACADE=1` + stub 头可达 | 告警 |
| `workflowAuthMisconfiguration` | `ENABLE_WORKFLOW=1` + stub 头可达 | 告警 |

断言：6 条函数**只返回原因字符串、绝不抛异常**（`test_软闸只返回原因不抛异常`）；
`main.py` **同时**接线了硬闸与 6 条软闸（`test_main接线了硬闸与全部软闸`）。

### 3.3 只登记不改（2 条）

1. **`validateProduction` 读进程环境变量而非 `Settings`**：若 `APP_ENV=production`
   只写在 `.env`（未导出到进程环境），硬闸看到 `development` ⇒ 不拒绝启动，
   与 `settings.appEnv=production` 口径不一致。**生产部署不受影响**
   （compose / systemd 以环境变量注入）⇒ 登记，**不改**；
   交付给 D07 在生产条件核对时确认「`APP_ENV` 由环境变量注入」。
   用例：`TestValidateProductionReadsProcessEnvNotSettings::test_仅在进程环境变量中才生效`。
2. **本体发现域级自检已删除**（安全审查 LOW-1，与硬闸同条件 ⇒ 纯冗余）
   ⇒ 维持删除，不加回。既有守卫
   `test_production_auth_guard.py::test_本体发现域不再有独立的鉴权自检` 继续守。

### 3.4 验收矩阵（任务书 §4）

| 用例 | 条件与动作 | 预期 | 实测 | 判定 |
|---|---|---|---|---|
| D09-C01 | 认证路由方法与路径组合 | 每种注册唯一且依赖不丢 | 5 条 auth 路由各 1 条；生效依赖均含 `rateLimitDep`；AST 断言恰好 include 一次 | **PASS** |
| D09-C02 | 已允许的公开路径 | 正常，受限操作仍受原约束 | `test_route_auth_guard.py` 全绿（`PUBLIC_ROUTES` 集合相等 + 反向断言「白名单必须真的没挂鉴权」） | **PASS** |
| D09-C03 | 错误生产配置 | 全局校验拒绝，合规模拟配置通过纯校验 | 4 项逐项 `ProductionConfigError`；合规配置返回 `None`；非生产不校验 | **PASS** |
| D09-C04 | 开关启停 | 工作流入口与现有约定一致 | 关：471 条、0 条 workflow 路径；开：494 条、新增 23 条全部落在 workflow/rfqs 前缀；**通用入口逐条一致** | **PASS** |

## 4. D09.04 工作流开关对照（只对照，不拆分采购配置）

```bash
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory --out .../route-inventory-workflow-OFF.csv
APP_ENV=development ENABLE_WORKFLOW=1 ./.venv/bin/python -m scripts.route_inventory \
  --out .../route-inventory-workflow-ON.csv --baseline .../route-inventory-workflow-OFF.csv \
  --diff-out .../workflow-flag-diff.csv
```

| 指标 | 关 | 开 |
|---|---:|---:|
| API 路由数 | 471 | 494 |
| 重复注册组 | 0 | 0 |
| `/api/v1/workflow*` 路径数 | 0 | 14 |
| `/api/v1/procurement/rfqs*` 路径数 | 0 | 9 |
| **通用入口（其余 471 条）** | — | **逐条一致（零增零删）** |

`workflow-flag-diff.csv`：**23 行，全部 `added`，无 `removed`**，
且全部落在上述两个前缀之下。

**「拆分采购配置」的历史残留 → 只登记不改**：`procurement_rfqs`（询价单）当前与
工作流审批面**共用** `ENABLE_WORKFLOW` 开关；本包**不拆**，并把现状钉成断言
（`test_采购配置仍与工作流同开关_仅登记不改`）。

**无其他功能变更**：本包 diff 不含 `app/services/workflow*`、`app/api/v1/workflow*`、
`app/api/v1/procurement_rfqs*`；工作流审批状态机 / 命令端口 / 补偿逻辑一行未动。

## 5. 防回退守卫 + 变异反证

### 5.1 守卫清单

| 守卫 | 文件 | 断言 |
|---|---|---|
| 认证 router 恰好注册一次（源码级 AST） | `app/tests/unit/test_v14_d09_route_dedup.py` | `main.py` 里 `include_router(<authAlias>.router, ...)` 调用数 == 1 |
| 那一次携带限流 | 同上 | 该调用的 `dependencies` 含 `Depends(rateLimitDep)` |
| 那一次不挂强制改密 | 同上 | 该调用的 `dependencies` **不含** `Depends(mustChangePasswordGuard)` |
| `_testapp.py` 同构 | 同上 | `_testapp.py` 里同样恰好 1 次且带 `rateLimitDep` |
| 路由表无重复（unit） | 同上 | 真实 app 路由表里 (method, path) 不重复；枚举 ≥ 300 条 |
| 认证路由唯一且带限流（unit） | 同上 | 5 条 auth 路由各 1 次；生效依赖含 `rateLimitDep` |
| 路由表无重复（integration） | `app/tests/integration/test_app_wiring.py` | 同上（真实 PG 链路上） |
| 认证路由唯一且带限流（integration） | 同上 | 同上 |

### 5.2 变异反证（证明守卫**非空集**）

把第二份注册**塞回** `main.py`（模拟回归）：

```
5 failed, 1 passed    退出码 = 1
FAILED test_v14_d09_route_dedup.py::TestMainAuthRouterRegisteredExactlyOnce::test_认证路由只被注册一次
FAILED test_v14_d09_route_dedup.py::TestMainAuthRouterRegisteredExactlyOnce::test_唯一那次注册携带限流依赖
FAILED test_v14_d09_route_dedup.py::TestMainAuthRouterRegisteredExactlyOnce::test_认证路由不挂强制改密守卫
FAILED test_app_wiring.py::TestRealAppNoDuplicateRouteRegistration::test_路由表无重复注册
FAILED test_app_wiring.py::TestRealAppNoDuplicateRouteRegistration::test_认证路由唯一且携带限流
```

还原后：**6 passed，退出码 0**。

## 6. 套件与退出码

| # | 套件 | 用例数 | 退出码 | 耗时 |
|---|---|---:|---:|---:|
| 1 | `unit/test_v14_d09_route_dedup.py` | 6 passed | 0 | 3.08 s |
| 2 | `unit/test_v14_d09_startup_validation.py` | 22 passed | 0 | 7.88 s |
| 3 | `integration/test_app_wiring.py`（4 既有 + 2 新增） | 6 passed | 0 | 8.71 s |
| 4 | 定向回归组 A（见下） | **83 passed** | **0** | 35.62 s |
| 5 | 定向回归组 B（见下） | **111 passed** | **0** | 73.17 s |
| 6 | 定向回归组 C（见下） | **112 passed** | **0** | 127.09 s |
| — | 变异反证 | 5 failed / 1 passed | **1** | 3.19 s |

**组 A**（路由装配 + 启动闸 + 配置自检）：
`unit/test_v14_d09_route_dedup.py`、`unit/test_v14_d09_startup_validation.py`、
`integration/test_app_wiring.py`、`integration/test_route_auth_guard.py`、
`integration/test_startup_gate.py`、`unit/test_production_auth_guard.py`、
`unit/test_knowledge_facade_auth_config.py`、`unit/test_semantic_release_config.py`、
`unit/test_semantic_registry_rag_config.py`、`unit/test_v13_a01_route_diff.py`

**组 B**（认证 / 鉴权 / 路由策略集成）：
`integration/test_auth_endpoints.py`、`test_auth_status_codes.py`、
`test_auth_login_real_mode.py`、`test_rate_limit_chat_route.py`、`test_mcp_auth.py`、
`test_governance_write_route_auth.py`、`test_semantic_release_route_auth.py`、
`test_agent_orchestration_route_auth.py`、`test_v13_d04_route_policy.py`、
`test_p0_01_execution_wiring.py`

**组 C**（工作流 + 触及路由表的面）：
`unit/test_branding_service.py`、`unit/test_feature_flags_two_state.py`、
`unit/test_workflow_write_gate.py`、`unit/test_workflow_approval_api.py`、
`unit/test_workflow_list_api.py`、`unit/test_workflow_definition_admin_api.py`、
`unit/test_workflow_cancel_api.py`、`unit/test_workflow_approval_sweep.py`

### 6.1 静态检查

```bash
./.venv/bin/python -m ruff check --output-format=concise \
  app/main.py app/tests/unit/test_v14_d09_route_dedup.py \
  app/tests/unit/test_v14_d09_startup_validation.py \
  app/tests/integration/test_app_wiring.py scripts/route_inventory.py
# 8 errors —— 全部是 main.py 的既有项（I001 × 7 + SIM117 × 1）
```

对照 HEAD 版本 `main.py`：**同样 8 项、同样位置** ⇒ 本次改动**零新增** lint 问题；
3 个新文件**零 lint 问题**。

```bash
git diff --check   # 退出码 0（无尾随空白 / 空白错误）
```

## 7. 覆盖率

本包新增用例覆盖 `main.py` 的**装配面**与 `config.py` 的**启动校验面**；
未跑全量 coverage（仓库 CI 无 coverage 门禁，且全量 unit 套件已知 IO 挂起）。
新增/改写的关键分支（认证唯一注册、限流依赖、强制改密、四项硬闸、六条软闸、
工作流开关启停）**全部有用例命中**。

## 8. 未执行 / 外部待验

| 项 | 状态 | 原因 | 复跑步骤 |
|---|---|---|---|
| 生产真实启动冒烟 | **未执行** | 禁止部署生产；需生产凭据 | 部署负责人按 `Harness/rules/部署与访问规范.md` 执行 |
| 生产 `APP_ENV` 注入方式核对 | **外部待验**（D07） | 需生产环境 | 生产容器内 `python -c "import os;print(os.getenv('APP_ENV'))"` |
| 全量 unit / integration 套件 | **未执行** | 仓库已知 IO 挂起（全量 unit 不可作门禁）+ 分片耗时超窗口 | 见 CI 分片 |
| Milvus / Neo4j 业务数据 | **未触碰** | 本包无数据模型变更 | — |
| 迁移 | **无** | alembic head 保持 0218 | — |

## 9. 评审轮次处理（code-reviewer + security-reviewer）

### 9.1 code-reviewer 结论

**APPROVE** ｜ CRITICAL **0** ｜ HIGH **0** ｜ MEDIUM **4** ｜ LOW **5**

评审独立复现了 pre-fix / post-fix 路由表逐条比对，确认「保留的就是原生效注册
⇒ 行为零变化」，并确认守卫**非空集**（pre-fix 10 个 auth 上下文 vs post-fix 5 个）。

### 9.2 逐条处理

| 编号 | 问题 | 处理 | 状态 |
|---|---|---|---|
| MEDIUM-1 | 新守卫与既有测试 1:1 重复（路由去重守卫两份拷贝；硬闸矩阵与 `test_startup_gate.py` 重复） | **已收敛**：① 路由去重守卫**只留一份运行时**（`integration/test_app_wiring.py`），unit 文件只守 **AST 源码形状**（两者互补不重复）；② 硬闸**单项行为**回归既有 `integration/test_startup_gate.py`（本包不再重复），本包只补**增量**：4 项**一次性报出全部** + 非生产作用域 | ✅ 已改 |
| MEDIUM-2 | 「认证路由不得挂强制改密守卫」只覆盖了 main.py 的 `include_router(dependencies=...)`，**看不到 `auth.py` 内部路由级依赖** ⇒ 有人给 auth.py 挂守卫时全套守卫无一声响 | **已补**：运行时守卫（integration）追加 `assert "mustChangePasswordGuard" not in deps`。**变异反证已做**：给 `auth.py` 的 `APIRouter` 挂 `mustChangePasswordGuard` ⇒ 该守卫转红（退出码 1） | ✅ 已改 + 变异已证 |
| MEDIUM-3 | 启动接线守卫只验「标识符出现过」，不验「**被调用过**」 ⇒ 删掉 `validateProduction()` 调用、保留 import 时守卫仍绿 | **已改**：改用 AST 判定「存在 `ast.Call` 且被调函数名 == 目标名」。**变异反证已做**：删掉 `main.py` 的 `validateProduction()` 调用（保留 import）⇒ 守卫转红（退出码 1） | ✅ 已改 + 变异已证 |
| MEDIUM-4 | 任务书 §6 交付物（`Harness/changes/...-v14-d09/` + 两个 CSV）缺失 | **已解决**：评审快照早于归档提交；现已提交（含 `route-diff.csv` / `startup-matrix.csv` + 4 份全量清单 + `route-manifest.md`） | ✅ 已解决 |
| LOW-1 | 新注释固化了**已过期**的白名单路径 `/auth/change-password`（真实端点是 `/api/v1/auth/me/password`） | **已改**：注释改为真实端点；并**登记**既有债：`app/dependencies.py` 的 `ALLOWED_PATHS_WHEN_MUST_CHANGE` 仍列着不存在的 `/api/v1/auth/change-password`（因认证路由**根本不挂**该守卫，该条目当前无害） | ✅ 已改 + 已登记 |
| LOW-2 | 展开失效下限不一致（工具 200 vs 守卫 300） | **已改**：工具统一为 **300**，并加单测 `test_枚举下限与守卫同源` 把两边钉死 | ✅ 已改 |
| LOW-3 | `route_inventory.py` 的纯函数无单测（它是交付物生成器） | **已补**：新增 `TestRouteInventoryTool` 4 个用例（重复项依赖集合合并 / 完全一致无差异 / 新增与移除分别标记 / 下限同源） | ✅ 已补 |
| LOW-4 | 清单产物无来源指纹 ⇒ 事后无法自证是哪份 checkout 产出的 | **已改**：CSV 增 `source_fingerprint` 列（= `main.py` 内容 sha256 前 12 位，**不用 git SHA** —— 本包的「修前」清单正是由**临时检出**的旧 `main.py` 产出，git SHA 会撒谎），并为每份清单生成 `*.csv.meta.json` sidecar（`main_py_sha256` / `git_sha` + `git_dirty` / fastapi & app & python 版本 / 5 个开关的实际取值）；差异 CSV 增 `baseline_fingerprint` / `current_fingerprint` 两列 | ✅ 已改 |
| LOW-5 | 注释里的守卫路径写错/写漏 | **已改**：注释改为两个真实路径（unit + integration） | ✅ 已改 |

### 9.3 评审轮次后的复跑

| 套件 | 结果 | 退出码 |
|---|---|---:|
| D09 定向 + 鉴权/路由/配置回归（19 个套件合并） | **192 passed** | **0** |
| `ruff`（4 个改动文件） | 8 项，**全部是 `main.py` 的既有项**（与 HEAD 逐条相同）；新文件零告警 | — |
| `git diff --check` | 通过 | 0 |

### 9.4 交付物 CSV 的行尾修正（评审附带发现）

`csv.DictWriter` 默认写 **CRLF** ⇒ `git diff --check` 会把每行判成
「trailing whitespace」⇒ 交付物过不了仓库的空白门禁。
⇒ 工具已改为 `lineterminator="\n"`；**全部 7 份 CSV 重新生成并复验 CRLF=0**。

## 10. 安全审查轮次处理（security-reviewer）

### 10.1 结论

**未发现新的鉴权绕过 / 限流绕过 / 公开面扩大**：

- 修前/修后**匿名可达集合逐条一致**（5 条：`login`、`password-policy`、`branding`、
  `share/{token}`、`health`）；**OpenAPI schema 逐字节 diff = 0 行**；
- 修前被遮蔽的那条**从未被命中**（实测两侧都 429）⇒ 本次改动是**消除潜在降级路径**，
  不是修一个活跃绕过；
- `route_inventory.py` **不写库、不连生产库**（`createApp()` 不触发 lifespan，
  实测零 DB 连接尝试）；输出为路径/依赖名元数据，**不含凭据**。

### 10.2 逐条处理

| 编号 | 问题 | 处理 | 状态 |
|---|---|---|---|
| MEDIUM-1 | AST 守卫只认 `from app.api.v1 import auth`；改成 `from app.api.v1.auth import router as X` ⇒ 别名集合为空 ⇒ **空集假绿**（unit 层 8 项全绿） | **已改**：`_authRouterAliases` 改为返回 `(moduleAliases, directAliases)`，**两种导入写法都认**；`_isAuthRouterArg` 同时支持 `alias.router` 与裸 `alias`。**变异反证已做**：换导入写法 + 重复注册 ⇒ unit 层 **3 failed**（改前是全绿） | ✅ 已改 + 变异已证 |
| MEDIUM-2 | 若 `app/api/v1/router.py` 被**替换**挂载（而非追加），路由 471→382、**92** 条丢改密守卫、**89** 条丢限流，而**18 项守卫全绿** | **已改**：新增 `TestRealAppGuardCoverageFloor::test_守卫覆盖量未塌缩`（总数 ≥ 450 / 改密守卫 ≥ 400 / 限流 ≥ 420）。**变异反证已做**：替换为聚合 router ⇒ 该守卫转红（退出码 1） | ✅ 已改 + 变异已证 |
| MEDIUM-3 | 来源指纹取的是**脚本自身目录**下的 `main.py`，不是**实际被 import 的** `app.main.__file__` ⇒ `PYTHONPATH` 指向另一份 checkout 时**指纹撒谎** | **已改**：新增 `_importedMainPyPath()`，指纹绑定 `sys.modules["app.main"].__file__`。**实测**：改动 `main.py` 内容 ⇒ 指纹随之变化（`main.py:0afe1df9e01a` → `main.py:557c8eb13960`），还原后复原 | ✅ 已改 + 已实测 |
| MEDIUM-4 | 交付的 `*.csv.meta.json` 把**本地绝对路径（含开发者用户名）**提交进版本库；且 `git_dirty=true` 时 `git_sha` 不可作来源凭据 | **已改**：meta 去掉 `main_py_path`，改存 `main_py_relpath`（相对 backend 根，如 `app/main.py`）+ `main_py_sha256`（内容身份）；**7 份 meta 全部重新生成**并复验无绝对路径 | ✅ 已改 + 已重生成 |
| LOW-1 | 归档引用了**已被移动**的测试位置（`test_v14_d09_route_dedup.py::TestRealAppHasNoDuplicateRouteRegistration` 已移至 `test_app_wiring.py`）⇒ 复现命令指向不存在的用例 | **已改**：task.md / verification.md 的引用全部更新为当前真实路径 | ✅ 已改 |
| LOW-2 | `ALLOWED_PATHS_WHEN_MUST_CHANGE` 含死路径 `/api/v1/auth/change-password` | **只登记不改**（修前即存在）：认证路由**不挂**该守卫 ⇒ 当前无害；未来若有人把守卫挂到认证路由会把待改密用户锁死 | 📋 已登记（见 §3.3） |
| LOW-3 | **限流桶键在反代后塌缩为单一来源 IP** | **只登记不改（交 D07）** —— 详见 §10.3 | 📋 **已登记 · D07 待处理** |

### 10.3 LOW-3 登记：限流桶粒度在反代后塌缩（**本包范围外，交 D07**）

**已复现的完整链条**（全部来自本仓源码 + 部署配置，非推测）：

1. `docker/nginx.conf:50-51` —— nginx **正确**地设置
   `X-Real-IP` / `X-Forwarded-For`；
2. `docker/Dockerfile.backend:71` —— 后端启动命令是
   `uvicorn app.main:app --host 0.0.0.0 --port 8000`，
   **没有** `--proxy-headers`、**没有** `FORWARDED_ALLOW_IPS`；
   全仓 grep `FORWARDED_ALLOW_IPS` / `forwarded_allow` **零命中**；
3. uvicorn 默认 `proxy_headers=True`，但
   `forwarded_allow_ips = os.environ.get("FORWARDED_ALLOW_IPS", "127.0.0.1")`
   ⇒ 只信任 `127.0.0.1`；
4. `docker/docker-compose.yml` —— nginx 在 **`frontend` 容器**（`qa-frontend`），
   后端在 **`backend` 容器**（`qa-backend`）⇒ nginx 的来源 IP 是 docker 网桥地址
   （`172.x.x.x`）⇒ **不在信任列表** ⇒ `ProxyHeadersMiddleware` **不改写**
   `scope["client"]` ⇒ `request.client.host` 恒为 **nginx 容器 IP**；
5. `app/infrastructure/rate_limit.py:127` —— `get_remote_address(request)` 只读
   `request.client.host`，**不读** `X-Forwarded-For`；
6. ⇒ **默认策略 `ip`**（`app/main.py:123`：`row_map.get("RATE_LIMIT_KEY_STRATEGY") or "ip"`）
   下，**所有用户共用一个限流桶**；
   即便策略改成 `user_id`，**匿名**请求（登录端点就是匿名）会落到
   `_extract_user_key` 的 `"anonymous"` 桶 ⇒ **同样是全局一个桶**。

**后果**：登录端点的「每 IP 限流」实际是「**全局限流**」——
既挡不住分布式爆破，又让单个客户端能锁死全体用户登录。

**为什么本包不改**：
- 该缺陷**修前即存在**，且位于 `app/infrastructure/rate_limit.py` 与**部署环境变量**
  （`FORWARDED_ALLOW_IPS` 需按**实际生产网络拓扑**取值）⇒ 属**别的包的领域**；
- 任务书明确「不得替业务签核、部署或扩大生产流量」，且 V1.4 总控把
  「拆分采购配置」等项移出范围 ⇒ D09 **只做路由去重与启动校验**；
- D09 的修复让 `rateLimitDep` 成为认证路由的**唯一**限流防线，
  把这条既有粒度缺陷**放大为登录爆破面的实际弱点** ⇒ **必须让 D07 知情**。

**⇒ 交付给 D07 的待处理项（建议列为 G1 门禁的「生产条件」项）**：
生产部署需确认 `FORWARDED_ALLOW_IPS` 已按实际反代来源设置（nginx 与 backend
**同容器/同 loopback** 时可留默认；**分容器**时必须设置为 nginx 的网段或地址），
否则登录端点的限流在生产上**不按客户端 IP 生效**。

**复跑命令**（只读）：

```bash
cd <worktree>/backend
grep -rn 'FORWARDED_ALLOW_IPS\|forwarded_allow\|--proxy-headers' app/ ../docker/ 2>/dev/null
grep -n 'proxy_set_header X-Forwarded-For\|proxy_set_header X-Real-IP' ../docker/nginx.conf
grep -n 'CMD ' ../docker/Dockerfile.backend
```
