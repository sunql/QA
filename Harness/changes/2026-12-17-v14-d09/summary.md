# 变更：v14-d09（D09 · 启动校验与路由去重 · FIX-01）

- **日期**：2026-12-17（归档目录）/ 2026-12-19（执行与实测）
- **作者**：Claude / D09 线
- **Phase**：Harness V1.4 W1 · FIX-01（V1、V2、V25）
- **状态**：done（本地分支 `feat/v14-d09`；**未 push、未开 PR、未部署生产**）
- **关联变更**：任务书 `docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D09_启动校验与路由去重_Harness_V1.4.md`；总控 `docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`（§3 FIX-01）；同批 [2026-12-17-v14-b04](../2026-12-17-v14-b04/summary.md)、[2026-12-17-v14-d07-ledger](../2026-12-17-v14-d07-ledger/README.md)
- **迁移版本**：无（alembic head 保持 **0218**；本包无数据模型变更）
- **MEMORY**：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-d09-route-dedup.md`
- **代码 commit**：`7a1dd691`（基线 `55a8f2db`，分支 `feat/v14-d09`）

## 1. 需求

FIX-01（V1 / V2 / V25）：`backend/app/main.py` 对**同一个 router 对象**
（`app.api.v1.auth.router`）做了**两次** `include_router` ——
一次带 `rateLimitDep`，一次**不带任何依赖**。验收标准（任务书 §4）：

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D09-C01 | 认证路由方法与路径组合 | 每种注册唯一且依赖不丢 |
| D09-C02 | 已允许的公开路径 | 正常，受限操作仍受原约束 |
| D09-C03 | 错误生产配置 | 全局校验拒绝，合规模拟配置通过纯校验 |
| D09-C04 | 开关启停 | 工作流入口与现有约定一致 |

另需交付 **route-diff.csv + startup-matrix.csv → D07/C03**（D07 会引用本包的
路由与启动结果；C03 在 D09 交付后才可改同一启动文件）。

## 2. 设计评审

四个候选（详见 [design.md](./design.md) §1）：

- **(A) 删不带依赖的那次注册，留带限流的那次** —— 改动最小、行为逐字节不变、
  逐字落实任务书「保留携带所需限流的唯一注册」；
- (B) 留另一份、把 `rateLimitDep` 搬过去 —— 等价效果但要改两处；
- (C) 把限流下沉进 `auth.py` 的 `APIRouter(...)` —— 能从根上杜绝「忘了挂限流」，
  但**破坏仓库约定**（全仓明确写着限流/改密守卫由 `main.py` 与 `_testapp.py`
  在 `include_router` 时统一挂上；下沉会让两套手工平行 wiring 的同构前提断掉）；
- (D) 通用「已注册则跳过」去重 —— 会把「被遮蔽的那份丢了限流」这个**要暴露的
  失败模式静默藏起来**，违反 YAGNI 且危险。

**决定：A + 源码级防回退守卫。**
守卫用 **Python `ast`**（不是正则/字符串：注释免疫，且能同时断言「恰好一次」
与「那一次带了限流依赖」），落 **unit + integration 双点**，并带**非空集保护**
（枚举下限 300 条 / 别名集合非空锚点）。

## 3. 数据模型变更

**无**。无表 / 列 / 索引 / CheckConstraint 变更；**无迁移**（alembic head 0218）。
本包不触碰业务数据、不跑 seed、不连 Milvus 业务集合。

## 4. 接口契约变更

**无对外契约变更**（对外 API 的路径、方法、请求/响应形状、鉴权强度、限流阈值
全部不变）。变化只在**内部装配**：

| 项 | 修前 | 修后 |
|---|---|---|
| `/api/v1/auth/*` 路由表条目数 | 每条 **2** 条（重复） | 每条 **1** 条 |
| 命中的那条 | 带 `rateLimitDep` | 带 `rateLimitDep`（**不变**） |
| 被遮蔽的那条 | 存在、**无 `rateLimitDep`** | **已移除** |
| OpenAPI path 数 | 353 | 353（**不变**） |
| OpenAPI 重复 operation id warning | **5 条** | **0 条** |

## 5. 实现要点

- `backend/app/main.py`：删除第二次注册（原 979–984 行），保留带
  `dependencies=[Depends(rateLimitDep)]` 的那次（原 968–969 行）+ 两处注释
  （说明唯一注册、提醒勿再 include）。**diff 仅 17 增 7 删**，全在装配段内。
- `backend/app/tests/unit/test_v14_d09_route_dedup.py`（新增，6 用例）：
  AST 源码级守卫（`main.py` + `_testapp.py` 各恰好一次 / 带限流 / 不挂改密守卫）
  + 真实 app 路由表守卫（无重复 / 认证路由唯一且带限流）。
- `backend/app/tests/unit/test_v14_d09_startup_validation.py`（新增，22 用例）：
  启动校验覆盖矩阵（4 项硬闸逐项参数化 + 合规通过 + 非生产不校验）、
  硬闸/软闸分账（6 条软闸只返回原因不抛异常 + `main.py` 全部接线）、
  工作流开关对照（通用入口启停前后逐条一致 + 只新增工作流自有路径 +
  采购配置同开关的**只登记不改**）。
- `backend/app/tests/integration/test_app_wiring.py`（修改，+2 用例）：
  在既有「真实 app 装配守卫」文件里补路由去重守卫（集成层再钉一次）。
- `backend/scripts/route_inventory.py`（新增）：**独立进程**枚举路由表，
  按 (方法, 规范路径, 依赖名) 统计，输出 CSV / 与基线对比 / 重复检查
  （退出码 0/1/2）。**只读**：不写库、不连业务库、不发外部请求。
  附**来源指纹**：`source_fingerprint` 列 + `<清单名>.csv.meta.json` sidecar
  （`main_py_sha256` / `git_sha` + `git_dirty` / 版本 / 开关实际取值）
  ⇒ 清单流到下游仍能自证来源。
- `Harness/changes/2026-12-17-v14-d09/deliverables/`：route-diff.csv、
  startup-matrix.csv、4 份全量路由清单、workflow-flag-diff.csv、route-manifest.md。

**FastAPI 0.141 的坑（守卫必须写对，否则自己假绿）**：`include_router(dependencies=...)`
的声明放进 `_IncludedRouter.include_context.dependencies`，**不并入**原始
`route.dependant` ⇒ 读原始 route 会把 `rateLimitDep` / `mustChangePasswordGuard`
全判成不存在。必须读**生效**的 `RouteContext.dependant`。

## 6. 测试

- 新增 `unit/test_v14_d09_route_dedup.py`（6）、`unit/test_v14_d09_startup_validation.py`（22）
- 修改既有 `integration/test_app_wiring.py`（+2；**已按任务书 §5 加入套件数组**）
- 定向回归组 A **83 passed**（退出码 0）/ 组 B **111 passed**（0）/ 组 C **112 passed**（0）
- **两轮评审收敛后合并复跑 19 个套件：193 passed，退出码 0**
- **变异反证 6 项全部转红**：① 塞回第二份注册 ② 给 auth router 挂改密守卫
  ③ 删掉 `validateProduction()` 调用 ④ 换认证 router 的导入写法 ⑤ 用聚合 router
  **替换**逐条挂载 ⑥ 改动 `main.py` ⇒ 指纹随实际被枚举的那份变化
- 变异反证：把第二份注册塞回 `main.py` ⇒ **5 failed / 1 passed，退出码 1**；
  还原后 6/6 绿 ⇒ 守卫**非空集**已证
- 回退演练：仅回退路由变更 ⇒ 限流仍生效（第 4 次起 429）+ `validateProduction()`
  仍在 `main.py:178/180` 接线（**全局校验未被移除**）
- 静态：`ruff` 对 `main.py` 的 8 项告警与 HEAD **完全相同**（零新增）；
  3 个新文件零告警；`git diff --check` 退出码 0
- 全量 unit / integration 套件**未跑**（仓库已知全量 unit IO 挂起、不可作门禁）

## 7. 安全审查

- 已触发 **code-reviewer**（结论 **APPROVE**，CRITICAL **0** / HIGH **0** / MEDIUM 4 / LOW 5，
  全部 MEDIUM/LOW **已处理并复跑**，含 **3 项变异反证**）与 **security-reviewer**
  （MEDIUM **4** / LOW **3**，全部 MEDIUM 已改并复跑；LOW-1 已改、LOW-2 已登记、
  LOW-3 **只登记不改 → 交 D07**）。两轮逐条处理见
  [verification.md](./verification.md) §9（代码评审）与 §10（安全评审）。
- **security-reviewer 明确未发现**：新的鉴权绕过 / 限流绕过 / 公开面扩大
  （匿名可达集合逐条一致、OpenAPI schema 逐字节 diff = 0 行）；工具不写库不连生产库。
- 结论要点：**重复注册当前不是活跃的限流绕过**（实测 HTTP 仍 429，命中的是带限流的
  那一次）；但被遮蔽的那份**缺 `rateLimitDep`**，一旦先注册的那次被挪位/删除就会
  **静默接管** ⇒ 限流凭空消失。故本次修复的实质是**关掉一个待引爆的静默降级**，
  而非修复一个正在被利用的漏洞。
- 认证路由**不得**挂 `mustChangePasswordGuard`（否则待改密用户无法登出/改密）⇒
  已由 AST 守卫钉住。
- 本包**未**新增任何公开面、**未**放宽任何鉴权、**未**改动限流阈值、
  **未**引入新配置键、**未**触碰 SQL Guard / 密钥 / 加密。
- 完整审查记录见 [verification.md](./verification.md) §7。

## 8. 部署验证

- **未部署生产**（任务书明确「不得替业务签核、部署或扩大生产流量」）。
- 本地实测（专用库 `qa_metadata_test_v14d09` / 5434，真实 PG + 真实 app）：
  路由表 476 → **471**（0 组重复）；OpenAPI 重复 operation id 5 → **0**；
  path 数 353 不变；限流探针 429 正常；定向套件 306 全绿。
- **交给 D07 的三个生产待确认点**（见 [deliverables/route-manifest.md](./deliverables/route-manifest.md) §2.4
  与 [verification.md](./verification.md) §10.3）：
  ① 生产 `APP_ENV` 是由**环境变量注入**还是仅写在 `.env`（后者会让硬闸看到
  `development` ⇒ 不拒绝启动）；② 生产 `.env` 是否已导出 5 项硬闸配置；
  ③ **★限流桶粒度**（security-review LOW-3）：uvicorn 只信任 `127.0.0.1`
  （全仓无 `FORWARDED_ALLOW_IPS`），而 nginx 在**独立容器** ⇒ `request.client.host`
  恒为 nginx 容器 IP ⇒ **登录端点的「每 IP 限流」实际是全局限流**
  （匿名请求在 `user_id` 策略下也落到单一 `anonymous` 桶）。
  该缺陷**修前即存在**且位于 `app/infrastructure/rate_limit.py` 与部署环境变量
  ⇒ **本包只登记不改**；但 D09 让 `rateLimitDep` 成为认证路由的**唯一**限流防线，
  把这条既有粒度缺陷放大为登录爆破面的实际弱点 ⇒ **建议列为 G1 的生产条件项**。
- 真实数据验证脚本：**本包无数据模型变更** ⇒ 按 `变更记录强制规范.md` 第 5 条，
  不适用（无真实 SQL/DB 改动）。

## 9. 关联

- 任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D09_启动校验与路由去重_Harness_V1.4.md`
- 总控：`docs/1211/1214/QA_Harness_V1.4_W1-W4/00_总控与派单顺序.md`
- 本包档案：[task.md](./task.md) · [design.md](./design.md) · [verification.md](./verification.md) ·
  [rollback.md](./rollback.md) · [deliverables/](./deliverables/) · [reproduction/](./reproduction/)
- 规则：`Harness/rules/变更记录强制规范.md` · `Harness/rules/开发流程规范.md` ·
  `Harness/rules/测试规范.md` · `Harness/rules/权限与安全规范.md`
- Wiki：`Harness/wiki/operations-runbook.md`（SSOT 端口契约 —— 本包用 **5434**）
- MEMORY：`~/.claude/projects/-Users-sunql-Prejectcode-th-MyWiki-wiki-aicode-qa-system/memory/qa-system-v14-d09-route-dedup.md`
- 交接对象：**D07**（跨线增量联合验收与 G1）、**C03**（研究任务租约与实例恢复，
  交付后才可改同一启动文件）、**D10**（守卫测试对齐）
