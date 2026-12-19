# D09 · FIX-01 任务执行记录（V1 / V2 / V25）

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D09_启动校验与路由去重_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`（§3 FIX-01：V1、V2、V25 → D09；§1：V2 只保留工作流开关对照）
- 基线：`55a8f2db`（origin/main；**注意**：任务书写的基线是 `29e189eb`，实际开工 HEAD 已前移到 `55a8f2db`，差异为 B04/A05/C01 三个包，不涉及本包领域）
- 工作区：`.worktrees/v14-d09`，分支 `feat/v14-d09`
- 专用 PG：`qa_metadata_test_v14d09`（localhost:**5434**，端口 5433 在本机被占用；守卫 R4）→ `alembic upgrade head` 到 **0218**
- Neo4j：`TEST_NEO4J_URI=bolt://localhost:7688`；Milvus：`MILVUS_TEST_DB_NAME=qa_v14d09`
- pytest 串行锁：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest ...`
- 代码 commit：`7a1dd691`（基线 `55a8f2db`）
- 交付物（给 D07 / C03）：`deliverables/route-diff.csv`、`deliverables/startup-matrix.csv`
  （另有 4 份全量路由清单 CSV，见 `deliverables/README.md`）

## 执行清单逐项

### D09.01 核实重复注册 — DONE（先复现，后修）
- **复现方式**：新增 `backend/scripts/route_inventory.py`，在**独立进程**里 `createApp()`，
  用公开 API `fastapi.routing.iter_route_contexts()` 展平路由表，按
  **（请求方法, 规范路径, 依赖名）** 统计。
- **实测结果（修复前）**：API 路由 **476** 条，其中 **5 组** (method, path) 重复：
  `POST /api/v1/auth/login`、`GET /api/v1/auth/me`、`POST /api/v1/auth/logout`、
  `PUT /api/v1/auth/me/password`、`GET /api/v1/auth/password-policy` —— 各 ×2。
- **不用 OpenAPI / HTTP 次数下结论的原因**（已实测）：
  - OpenAPI：修复前 `app.openapi()` 触发 **5 条** `UserWarning: Duplicate Operation ID`，
    但 path 数（353）与修复后**完全相同** ⇒ OpenAPI 把重复路径合并成一条，看不出「注册了两次」；
  - HTTP 次数：Starlette 按注册顺序匹配，实际命中的是**先注册**的那条 ⇒ 只反映被匹配到的一条，
    看不到被遮蔽的那条丢了哪些依赖。
- **重复挂载的后果**（三层）：① 路由表污染（下游 D07/C03 的路由清单不可信）；
  ② OpenAPI 重复 operation id；③ **限流静默降级地雷** —— 被遮蔽的那次注册**不带
  `rateLimitDep`**，一旦先注册的那次被挪动/删除/被前序路由遮蔽，它就会接管，
  登录等公开端点的限流凭空消失。**当前不是活跃的限流绕过**（实测 HTTP 仍 429，见
  verification.md §2），但是随时可引爆的静默降级。
- **注册来源**：两处 include 的是**同一个 router 对象**
  （`backend/app/api/v1/auth.py` 的 `router = APIRouter(tags=["auth"])`），
  main.py 里分别以 `auth.router`（第 606 行 import 块内）与 `authRouter.router`
  （第 980 行再次 `from app.api.v1 import auth as authRouter`）注册。
- **全量扫描结论**（`route_inventory` 全表枚举，非只看 auth）：
  修复后**整个应用 471 条 API 路由、0 组重复** ⇒ 除 auth 外**没有第二处**重复注册。
- **只登记不改的一条**：`backend/app/api/v1/router.py` 定义了一个聚合 router
  （`router = APIRouter()`，内含 `modelConfigRouter` / `sessionRouter` /
  `ontologyRouter` / `documentsRouter` / `messagesRouter` 的 `include_router`），
  但**全仓无任何地方 import 或挂载它**（只在 `main.py` 与 `_testapp.py` 的
  **注释**里被提到，作为「FastAPI 0.141 prefix 双重叠加」的历史说明）
  ⇒ 它是**死代码**，挂上去反而会**制造重复注册**。
  本包**不动它**（删除死代码超出本包范围，且可能与「装配方式演进」的历史决策
  相关）⇒ **只登记**：若将来有人 `include_router(app.api.v1.router.router)`，
  会在 5 个前缀上产生重复条目（且它们的依赖与 main.py 的逐条挂载**不一致**
  ——`router.py` 里的子路由**不带** `mustChangePasswordGuard`/`rateLimitDep`
  ⇒ 直接挂载会**丢限流与鉴权**）。
  ⚠️ **守卫覆盖范围要分清**（security-review MEDIUM-2 实测）：
  - **追加**挂载（逐条挂载仍在 + 聚合 router 也挂上）⇒
    `app/tests/integration/test_app_wiring.py::TestRealAppNoDuplicateRouteRegistration::test_路由表无重复注册`
    会立刻变红（出现重复项）；
  - **替换**挂载（逐条挂载被撤掉、只挂聚合 router）⇒ 路由总数 471 → **382**，
    **92** 条业务路由丢 `mustChangePasswordGuard`、**89** 条丢 `rateLimitDep`
    ⇒ 重复检测**不**会红（没有重复项），必须靠
    `app/tests/integration/test_app_wiring.py::TestRealAppGuardCoverageFloor::test_守卫覆盖量未塌缩`
    的**覆盖量下限**（总数 ≥ 450 / 改密守卫 ≥ 400 / 限流 ≥ 420）拦下。
    ⇒ 本包已补该守卫（变异实测转红）。

### D09.02 保留携带限流的唯一注册 — DONE
- **决定**：删除**不带依赖**的第二次注册（第 979–984 行），保留**带
  `dependencies=[Depends(rateLimitDep)]`** 的那次（第 968–969 行）。
  ⇒ 任务书「保留携带所需限流的唯一注册」逐字落实。
- **核对项**：
  - **白名单路径**：`test_route_auth_guard.py`（`PUBLIC_ROUTES` 集合相等型守卫）
    通过 ⇒ `POST /api/v1/auth/login`、`GET /api/v1/auth/password-policy` 仍匿名可达；
  - **强制改密**：AST 断言认证路由的唯一注册**不挂** `mustChangePasswordGuard`
    ⇒ 待改密用户仍能 `/auth/logout` 与 `/auth/me/password`；
  - **路由生成**：OpenAPI path 数 353（修复前后一致）⇒ 对外契约零变化；
    重复 operation id warning 5 → 0；
  - **不影响其余路由**：路由表差异 **只有 5 行**（全部是 auth 路由的「2 条 → 1 条」），
    见 `deliverables/route-diff.csv`。
- **防回退守卫（源码级）**：
  - `backend/app/tests/unit/test_v14_d09_route_dedup.py`
    —— 用 **Python `ast`**（不是正则/字符串）解析 `backend/app/main.py` 与
    `backend/app/tests/_testapp.py`，断言「认证 router 恰好被 `include_router` 一次」
    且「那一次带 `rateLimitDep`」「不带 `mustChangePasswordGuard`」；
  - 同文件 + `backend/app/tests/integration/test_app_wiring.py`
    —— 真实 app **路由表枚举**：同一 (method, path) 不得出现两次；
    认证路由必须唯一且生效依赖里含 `rateLimitDep`；
  - **非空集保护**：枚举下限 300 条（unit）/ 200 条（inventory 工具），
    展开失效时守卫必须变红而不是「枚举不到 ⇒ 通过」；
    AST 守卫另有「别名集合非空」正向锚点。
- **变异反证（证明守卫非空集）**：把第二份注册**塞回** `main.py` ⇒
  5 个用例转红（退出码 1）；还原后 6/6 绿。详见 verification.md §4。

### D09.03 启动校验覆盖 — DONE（矩阵化；未改校验语义）
- **硬闸（启动拒绝）**：`validateProduction()` 在 `APP_ENV=production` 下校验 4 项：
  `AUTH_MODE=real` / `AUTH_STUB_ENABLED=false` / `JWT_SECRET` 非默认值 / `FERNET_KEY` 已设；
  不合规 ⇒ `raise ProductionConfigError` ⇒ **进程起不来**。
- **软闸（模块告警，不阻塞）**：6 条
  `productionAuthMisconfiguration` / `semanticReleaseAuthMisconfiguration` /
  `semanticRegistryNl2sqlAuthMisconfiguration` / `semanticRegistryRagAuthMisconfiguration` /
  `knowledgeFacadeAuthMisconfiguration` / `workflowAuthMisconfiguration`
  —— 只 `logger.error`（本地/测试依赖 stub 鉴权，不能阻塞）。
- **本包只登记不改的两条**：
  1. `validateProduction()` 用 `os.getenv` 直读**进程环境变量**，而应用其余部分走
     `Settings`（Pydantic，会合并 `.env` 文件）⇒ 若 `APP_ENV=production` **只写在
     `.env` 里**（未导出到进程环境），硬闸看到 `development` ⇒ 不拒绝启动，
     与 `settings.appEnv=production` 口径不一致。**生产部署不受影响**
     （compose/systemd 以环境变量注入）⇒ 只登记，交给 D07 在生产条件核对时确认。
  2. 本体发现域级自检 `ontologyDiscoveryAuthMisconfiguration` 早已删除（安全审查 LOW-1，
     与硬闸同条件 ⇒ 纯冗余）⇒ 维持删除，不加回。
- 完整矩阵（18 行，含「不该动」的项）：`deliverables/startup-matrix.csv`。
- **未改任何校验语义** ⇒ 满足任务书 §6「不移除全局校验」。

### D09.04 工作流开关对照 — DONE（只对照，不拆分采购配置）
- **范围收口**：总控 §1「V2 只保留工作流开关对照」+「移除 V4/V6/V11/V12/V13/V36」
  ⇒ 本包**不实现**「拆分采购配置」，只做开关启停的**既有行为对照**。
- **实测对照**（`ENABLE_WORKFLOW` 关 / 开，各自独立进程）：
  - 关：API 路由 **471** 条，无 `/api/v1/workflow*`、无 `/api/v1/procurement/rfqs*`；
  - 开：API 路由 **494** 条，**新增 23 条**，全部落在
    `/api/v1/workflow*`（14 条）与 `/api/v1/procurement/rfqs*`（9 条）之下；
  - **通用入口（其余 471 条）逐条一致，零增零删**。
  - 证据：`deliverables/workflow-flag-diff.csv` + `route-inventory-workflow-OFF/ON.csv`。
- **「拆分采购配置」的历史残留 → 只登记不改**：`procurement_rfqs`（询价单）当前与
  工作流审批面**共用** `ENABLE_WORKFLOW` 开关。本次**不拆**；该现状已被
  `test_v14_d09_startup_validation.py::test_采购配置仍与工作流同开关_仅登记不改`
  钉成断言 ⇒ 后续任何拆分都必须是**显式且有记录**的改动，而不是无声漂移。
- **无其他功能变更**：工作流开关只影响路由注册；审批状态机、命令端口、
  补偿逻辑等**一行未动**（本包 diff 不含 `app/services/workflow*`、
  `app/api/v1/workflow*`、`app/api/v1/procurement_rfqs*`）。

## 边界遵守

- **独占 `backend/app/main.py` 的启动校验与路由注册部分**；本包 diff 未触及其余区域。
- **未扩散到 C03 领域**（研究任务租约/实例恢复）：`main.py` 里的「启动回收孤儿研究任务」
  段（lifespan 内）**一行未动**；C03 可在其交付后自行修改同一文件。
- **未触碰** D07 的差异台账、D10 的守卫清单。
- 样本只读；未部署生产；未外发业务内容；未代签验收；**未 push、未开 PR**。

## 未执行 / 待外部验证

| 项 | 状态 | 原因 | 复跑命令 |
|---|---|---|---|
| 生产环境真实启动（`docker compose up` 冒烟） | **未执行** | 禁止部署生产；且需生产凭据 | 部署负责人按 `Harness/rules/部署与访问规范.md` 执行 |
| 生产 `.env` 是否导出 `APP_ENV` 到进程环境 | **外部待验** | 需生产环境变量注入方式 | 生产容器内 `python -c "import os;print(os.getenv('APP_ENV'))"` |
| 全量 unit 套件 | **未执行** | 仓库已知 IO 挂起（全量 unit 不可作门禁） | 见 CI unit 分片 |
| 全量 integration 套件 | **未执行** | 同上；且分片轮转耗时超本包窗口 | 见 CI integration 分片 |
| 迁移号 | 无新增 | 本包不含数据模型变更；alembic head 保持 0218 | — |
