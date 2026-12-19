# D09 · 设计评审（启动校验与路由去重）

> 架构治理：`Harness/agents/owner.md`、`Harness/rules/开发流程规范.md`（10 阶段工作流 · 阶段 3/4/5）
> 约束：不可变数据、显式错误处理、小文件（200–400 行）、函数 < 50 行、测试覆盖率 ≥ 80%。

## 0. 问题定位

`backend/app/main.py` 对**同一个 router 对象**做了两次 `include_router`：

```python
# 位置 ①（保留）
app.include_router(auth.router, prefix="/api/v1/auth", tags=["auth"],
                   dependencies=[Depends(rateLimitDep)])

# 位置 ②（移除）—— 同一个对象，来自第二次 import
from app.api.v1 import auth as authRouter
app.include_router(authRouter.router, prefix="/api/v1/auth", tags=["auth"])
```

两处指向 `backend/app/api/v1/auth.py` 的同一个 `router = APIRouter(tags=["auth"])`。

**关键事实**（决定了修法）：FastAPI 的 `include_router` 会**复制**路由到 app 上，
因此路由表里出现 5 组重复条目；而 Starlette 按**注册顺序**匹配 ⇒ 实际命中 ①。
② 不是「无害的冗余」，而是**一份缺了限流依赖的影子路由**：只要 ① 被挪位或删除，
② 立刻接管，限流静默消失。

## 1. 修复方案候选对比（≥2）

| 方案 | 做法 | 优点 | 缺点 | 判定 |
|---|---|---|---|---|
| **A. 删 ②，留 ①** | 移除不带依赖的第二次注册 | 改动最小（单文件、−6 行）；**逐字**落实任务书「保留携带所需限流的唯一注册」；前后行为**逐字节**一致（限流、白名单、强制改密均不变） | 不从根上防「再有人 include 一次」 | **采纳** + 配 AST 守卫堵住复发 |
| B. 留 ②，把 `rateLimitDep` 搬到 ② | 改依赖位置 | 等价效果 | 要改两处代码；反而把「限流」挂到离限流语义更远的那一份上；对外行为零改善 | 驳回 |
| C. 把 `rateLimitDep` 写进 `auth.py` 的 `APIRouter(...)` | 依赖下沉到 router 构造 | 从根上杜绝「忘了挂限流」——所有消费者自动带上 | **破坏仓库约定**：全仓（含 `evaluation_report_share_resolve.py`、`knowledge_facade.py` 的文件头注释）明确写着「路由级 `mustChangePasswordGuard` + `rateLimitDep` 由 `main.py` / `_testapp.py` 在 `include_router` 时统一挂上」。混用两套约定会**新增一条漂移轴**；且 `_testapp.py` 是手工平行维护的第二套 wiring，下沉后两套 wiring 的「同构」前提就断了 | 驳回 |
| D. 通用去重：include 时跳过已注册过的 router | 写一个通用 helper | 一劳永逸 | **危险**：合法场景（同 router 不同 prefix/依赖）会被静默合并/丢弃 —— 而「被遮蔽的那份丢了限流」恰恰是我们要暴露的失败模式。通用去重会把它**藏起来**。违反 YAGNI | 驳回 |

**决定：A + 源码级防回退守卫。**

## 2. 守卫设计

### 2.1 为什么用 AST 而不是正则/字符串

仓库既有教训（前端侧同类：`qa-system-source-guard-ast-not-regex`）：
正则扫字面量会把**注释里引用的示例**一起命中（改完代码守卫仍红 ⇒ 误判修法）；
只锚函数名又太松（字面量根本不出现时**空集假绿**）。
Python 侧已有先例 `app/tests/unit/test_production_auth_guard.py` 用 `tokenize` 剥掉
STRING/COMMENT 取「代码骨架」——但骨架**无法**判定「恰好一次」与「那一次带了
限流依赖」这两件事。

⇒ 本包用 **`ast` 模块**：只看真实语法节点，注释免疫；且能同时断言
「次数 == 1」「该次的 `dependencies` 里含 `Depends(rateLimitDep)`」
「该次的 `dependencies` 里不含 `Depends(mustChangePasswordGuard)`」。

### 2.2 守卫落点：unit + integration 双落点

| 落点 | 断言 | 失败模式覆盖 |
|---|---|---|
| `app/tests/unit/test_v14_d09_route_dedup.py` | AST：main.py / _testapp.py 里认证 router 恰好 include 一次 + 依赖正确 | **源码形状**漂移（有人又 include 了一次） |
| 同上 | 真实 app 路由表枚举：无重复 (method, path)；认证路由唯一且生效依赖含 `rateLimitDep` | **运行时装配**漂移（FastAPI 0.141 `_IncludedRouter` 包装层行为变化） |
| `app/tests/integration/test_app_wiring.py` | 真实 app 路由表枚举（同上，集成层再钉一次） | 与既有「真实 app 装配守卫」同处，便于 D07/C03 一起看 |

两个落点**不是冗余**：unit 侧靠 AST（源码形状）+ 运行时枚举（装配结果）；
integration 侧只靠运行时枚举但跑在**真实 PG / 真实 app** 链路上。
任一侧单独失效，另一侧仍能拦住。

### 2.3 非空集保护（防「守卫自己失效」）

| 守卫 | 下限/锚点 | 展开失效时的行为 |
|---|---|---|
| 路由表枚举（unit） | ≥ 300 条 API 路由 | 变红（不是「枚举不到 ⇒ 通过」） |
| 路由表枚举（integration） | ≥ 300 条 API 路由 | 变红 |
| AST 别名集合 | `from app.api.v1 import auth` 别名集合**非空** | 变红（导入形状变了 ⇒ 显式报错，不是静默放行） |
| `scripts/route_inventory.py` | ≥ 200 条 API 路由 | 抛错退出码 2 |
| 工具的重复检查 | `--check-duplicates` | 有重复 ⇒ 退出码 **1** |

### 2.4 FastAPI 0.141 的坑（必须写进守卫，否则守卫自己假绿）

`include_router(dependencies=[...])` 声明的依赖，在 0.141 里放进
`_IncludedRouter.include_context.dependencies`，**不并入**原始 `route.dependant`：

- 读 `ctx.route.dependant` ⇒ `rateLimitDep` / `mustChangePasswordGuard`
  **全部判成不存在**（假绿）；
- 必须读 **`ctx.dependant`**（`RouteContext.__getattr__` → 生效依赖树）。

同理，仓库既有 `app/tests/_route_auth_support.py` 的 `iterRoutesWithDeps`
是**下钻**式枚举（自己拼 prefix + inherited 依赖），与 `iter_route_contexts`
的「生效上下文」是两套机制 —— 本包的守卫用后者（公开 API，跨版本更稳），
并用 `iterRoutesWithDeps` 的思路交叉验证过一次（两者一致）。

## 3. 启动校验：只做矩阵化，不改语义

任务书 D09.03 的动词是「**按现有全局规则**覆盖生产配置的纯配置校验与测试配置启动」
⇒ 语义**保持不变**，本包只做：

1. 把「哪些必须校验」写成**可执行**的矩阵（参数化用例逐项证明）；
2. 把「**启动拒绝**（`ProductionConfigError`）」与「**模块告警**（`logger.error`）」
   **分开记账** —— 这是任务书「模块告警与启动拒绝分别记录」的直接落点；
3. 断言 `main.py` **同时**接线了硬闸与全部 6 条软闸（防「守卫在 config.py 里休眠」）。

**明确不改**（避免越界到别的包）：
- 不动 `validateProduction()` 的判据；
- 不动 6 条 `*AuthMisconfiguration` 的判据；
- 不动本体发现域（LOW-1 已删除的冗余自检）；
- 不动 C03 领域（研究任务租约/实例恢复）的 lifespan 段。

## 4. 工作流开关对照：只对照，不拆分

总控 §1「V2 只保留工作流开关对照」+「移除 V4/V6/V11/V12/V13/V36」⇒
「拆分采购配置」**不在本批范围**。

对照口径（可复跑）：

- 独立进程、`ENABLE_WORKFLOW` 关 / 开各跑一次 `scripts/route_inventory.py`；
- **通用入口** = 非 `/api/v1/workflow*` 且非 `/api/v1/procurement/rfqs*` 的路由；
- 判定：通用入口**逐条一致**（零增零删），差异只落在工作流自有路径上。

「拆分采购配置」的历史残留（`procurement_rfqs` 与工作流同开关）→ **只登记不改**：
把**现状**钉成断言，让后续任何拆分都必须是一次显式、有记录的改动。

## 5. 交付形态（给 D07 / C03）

| 文件 | 内容 | 消费方 |
|---|---|---|
| `deliverables/route-diff.csv` | 修改前后路由表差异（本次只有 5 行） | D07 差异台账 |
| `deliverables/startup-matrix.csv` | 启动校验覆盖矩阵（18 行：硬闸 / 软闸 / 只登记不改） | D07 启动行为核对 |
| `deliverables/route-inventory-BEFORE-fix.csv` / `-AFTER-fix.csv` | 全量路由清单（方法/路径/依赖名/重复计数） | D07 / C03 路由基线 |
| `deliverables/route-inventory-workflow-OFF/ON.csv` + `workflow-flag-diff.csv` | 工作流开关启停对照 | D07 |
| `deliverables/route-manifest.md` | 人读的路由清单说明（字段语义 + 复跑命令） | D07 / C03 |
| `backend/scripts/route_inventory.py` | 生成上述 CSV 的可复跑工具 | D07 / C03 |
