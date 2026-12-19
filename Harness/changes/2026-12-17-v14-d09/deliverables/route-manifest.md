# D09 · 路由清单与启动校验结论（交付 D07 / C03）

> 任务书 §6：**交付物 route-diff.csv、startup-matrix.csv → D07/C03。**
> 本文件是这两份 CSV 的**说明与索引**；机器可读数据在同目录 CSV。

## 1. 给 D07 的路由清单

### 1.1 结论（一句话）

**修前**路由表有 **476** 条 API 路由，其中 **5 组** (方法, 路径) 重复注册 ——
全部是 `/api/v1/auth/*`；被遮蔽的那一份**不带 `rateLimitDep`**。
**修后** **471** 条、**0** 组重复；**除这 5 条外，其余 471 条逐条未变**；
OpenAPI path 数 **353 前后一致**，重复 operation id warning **5 → 0**。

### 1.2 交付文件

| 文件 | 内容 | 行数 |
|---|---|---|
| `route-diff.csv` | **修前 vs 修后**的路由表差异（改动面） | 5 行差异 + 表头 |
| `startup-matrix.csv` | **启动校验覆盖矩阵**（硬闸 / 软闸 / 只登记不改） | 18 行 + 表头 |
| `route-inventory-BEFORE-fix.csv` | 修前全量路由清单 | 476 |
| `route-inventory-AFTER-fix.csv` | 修后全量路由清单 | 471 |
| `route-inventory-workflow-OFF.csv` | `ENABLE_WORKFLOW` 关闭时的全量清单 | 471 |
| `route-inventory-workflow-ON.csv` | `ENABLE_WORKFLOW` 打开时的全量清单 | 494 |
| `workflow-flag-diff.csv` | 工作流开关启停差异 | 23 行差异 + 表头 |
| `*.csv.meta.json` | 各清单的**来源指纹** sidecar（main.py sha256 + git sha/dirty + fastapi 版本 + 开关实际取值） | 每份 1 个 |

### 1.3 路由清单 CSV 字段语义

| 列 | 含义 | 备注 |
|---|---|---|
| `order` | 路由在**注册顺序**中的序号 | Starlette 按注册顺序匹配 ⇒ 序号决定命中哪一条 |
| `method` | HTTP 方法 | 同一路径的不同方法各占一行 |
| `path` | **规范路径**（含 `{}` 占位） | 已展开 include 层的 prefix 叠加 |
| `name` | 端点名 | FastAPI operation name |
| `endpoint` | `模块:函数` | 用于按符号定位 |
| `dependency_names` | **生效**依赖名（`|` 分隔，含嵌套） | 生效依赖树（含 `include_router(dependencies=...)` 声明的） |
| `tags` | OpenAPI tag | |
| `duplicate_count` | 该 (method, path) 在路由表里出现的总次数 | **>1 即重复注册** |
| `duplicate_index` | 本行是该组的第几次出现 | 第 1 次 = 被匹配到的那条 |
| `source_fingerprint` | 来源指纹 `main.py:<sha256 前 12 位>` | 绑定**实际被枚举的那份 main.py 内容**（不是 git SHA —— 清单可能由临时检出的旧 main.py 产出，那时 git SHA 会撒谎） |

> 每份清单另附 **`<清单名>.csv.meta.json`** sidecar，含：`main_py_sha256`、
> `main_py_relpath`（**相对** backend 根，如 `app/main.py` —— **不写绝对路径**，
> 避免把开发者用户名与本地目录结构带进版本库）、`git_sha` + **`git_dirty`**、
> `fastapi_version`、`app_version`、`python_version`，以及 `ENABLE_WORKFLOW` /
> `ENABLE_SEMANTIC_RELEASE` / `ENABLE_KNOWLEDGE_FACADE` / `ENABLE_AGENT_ORCHESTRATION` /
> `APP_ENV` 的**实际取值** ⇒ 清单流到下游后仍能自证「哪份 checkout、哪份 main.py、
> 什么开关状态下产出」。
> 差异 CSV 额外带 `baseline_fingerprint` / `current_fingerprint` 两列。
>
> ⚠️ 指纹绑定的是**实际被 import 的** `app.main.__file__`（不是脚本自身目录下的
> `main.py`）⇒ `PYTHONPATH` 指向另一份 checkout 时，指纹仍指向**真正被枚举**的那份
> （否则指纹会撒谎，正是本工具要解决的问题）。

> ⚠️ `dependency_names` 取的是**生效**依赖树（`RouteContext.dependant`）。
> FastAPI ≥ 0.141 把 `include_router(dependencies=...)` 的声明放进
> `include_context.dependencies`，**不并入**原始 `route.dependant` ⇒
> 若读原始 route，`rateLimitDep` / `mustChangePasswordGuard` 会**全部判成不存在**（假绿）。

### 1.3.1 本包各份清单的指纹

| 清单 | 指纹 | 说明 |
|---|---|---|
| `route-inventory-BEFORE-fix.csv` | `main.py:89d18b223233` | 基线 `55a8f2db` 的 `main.py`（**临时检出**后生成 ⇒ 该份 meta 的 `git_dirty=true`） |
| `route-inventory-AFTER-fix.csv` | `main.py:0afe1df9e01a` | 修复后（含注释修订）的 `main.py` |
| `route-inventory-workflow-OFF/ON.csv` | `main.py:0afe1df9e01a` | 同上，仅 `ENABLE_WORKFLOW` 不同（见各自 meta 的 `env`） |

### 1.4 复跑命令（独立进程，缓存隔离）

```bash
cd <worktree>/backend

# 全量清单
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory \
  --out /tmp/route.csv --check-duplicates
# 退出码：0（无重复）/ 1（有重复）/ 2（环境错误）

# 与基线对比 → 差异 CSV
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory \
  --out /tmp/route-after.csv --baseline /tmp/route-before.csv \
  --diff-out /tmp/route-diff.csv

# 工作流开关对照（两次独立进程）
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory --out /tmp/wf-off.csv
APP_ENV=development ENABLE_WORKFLOW=1 ./.venv/bin/python -m scripts.route_inventory \
  --out /tmp/wf-on.csv --baseline /tmp/wf-off.csv --diff-out /tmp/wf-diff.csv
```

工具：`backend/scripts/route_inventory.py`（**只读**：只构建 app 并枚举路由，
不写库、不连业务库、不发任何外部请求）。

## 2. 给 D07 的启动校验结论

### 2.1 一句话

启动期有 **4 类硬闸（启动拒绝）** 与 **7 类软闸（模块告警，不阻塞）**；
本包**未改动任何校验语义**，只把覆盖面矩阵化并可执行化。

### 2.2 硬闸（进程起不来）

`validateProduction()` —— **仅** `APP_ENV=production` 生效：

1. `AUTH_MODE` 必须为 `real`（漏设即默认 `stub` ⇒ 最常见的不合规形态）
2. `AUTH_STUB_ENABLED` 必须为 `false`（策略闸，刻意比暴露面严）
3. `JWT_SECRET` 必须非空且非默认值（`dev-secret-change-me` / `change-me-in-production`）
4. `FERNET_KEY` 必须已设

任一不合规 ⇒ `raise ProductionConfigError` ⇒ **进程起不来**。

另有（既有、非本包引入）：元数据库连接预检失败 ⇒ `RuntimeError`；
Schema drift 阻断类 ⇒ `RuntimeError`（`SKIP_SCHEMA_CHECK=1` 可跳过）。

### 2.3 软闸（只告警，不阻塞）

`productionAuthMisconfiguration` + 5 条按开关生效的治理/工作流面自检
（语义发布 / 语义注册表 NL2SQL / 语义注册表 RAG / 知识 Facade / 工作流审批面）
⇒ 只 `logger.error`。原因：本地开发与测试套件依赖 stub 鉴权，阻塞会造成不可用。

另有 `jwtSecretInsecurityReason`（warning）、语义注册表 RAG 就绪探针（error）、
孤儿研究任务回收失败（exception）—— 均为**既有**、本次未改动。

### 2.4 给 D07 的两个待确认点

| # | 事项 | 归属 |
|---|---|---|
| 1 | 生产环境 `APP_ENV` 是**由环境变量注入**（在 `os.environ` 里）还是仅写在 `.env` 文件里？后者会让硬闸看到 `development` ⇒ **不拒绝启动**（`validateProduction` 读 `os.getenv`，而应用其余部分读会合并 `.env` 的 `Settings`）。生产部署按环境变量注入则不受影响。 | D07 生产条件核对 |
| 2 | 生产 `.env` 是否已导出 `APP_ENV` / `AUTH_MODE` / `AUTH_STUB_ENABLED` / `JWT_SECRET` / `FERNET_KEY` 五项？ | D07 生产条件核对 |

明细见 `startup-matrix.csv`（含每项的证据出处）。

## 3. 给 C03 的交接说明

C03（研究任务租约与实例恢复）**之后**才可修改同一启动文件。本包在
`backend/app/main.py` 的占用范围：

- **占用**：`include_router` 装配段（认证路由唯一注册处）与 lifespan 的
  **启动校验段**（`validateProduction()` + 6 条软闸告警）；
- **未占用**：lifespan 里的「启动回收孤儿研究任务」段
  （`main.py` 的 `_bootstrapChatConcurrencyConfig` 之后、schema drift 之后那一段）
  —— C03 可自行修改，本包**一行未动**；
- 本包在 `main.py` 的 diff 只有 **17 增 7 删**，全在上述占用段内 ⇒ C03 合并时
  冲突面仅限 `include_router` 装配段。

## 4. 已知边界

- 路由清单工具**只枚举路由表**，不校验端点内部行为；
- 重复注册检测覆盖的是**同一个 app 实例的路由表** ⇒ 若某 router 在
  `include_router` 之后又用 `app.add_api_route` 追加，工具同样能发现（计数 >1）；
- 本包**未**修改任何路由的**语义**（前缀 / 依赖 / 鉴权强度）⇒ 下游拿到的
  路由清单与生产一致。
