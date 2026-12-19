# D09 · 回退方案与回退验证（启动校验与路由去重）

> 任务书 §6：**回退验证 = 仅回退路由变更并复核既有限流约束，不移除全局校验。**

## 1. 改动面（回退粒度）

本包只有**一处**行为性改动：

| 文件 | 改动 | 性质 |
|---|---|---|
| `backend/app/main.py` | 删除**不带依赖**的第二次 `include_router(authRouter.router, ...)`（原第 979–984 行），保留带 `rateLimitDep` 的那一次（原第 968–969 行） | **唯一的行为性改动** |
| `backend/app/main.py` | 两处注释（说明唯一注册 + 勿再 include） | 纯注释 |
| `backend/app/tests/integration/test_app_wiring.py` | 新增 2 个守卫用例 | **纯新增测试**（不改生产行为） |
| `backend/app/tests/unit/test_v14_d09_route_dedup.py` | 新增文件 | 纯新增测试 |
| `backend/app/tests/unit/test_v14_d09_startup_validation.py` | 新增文件 | 纯新增测试 |
| `backend/scripts/route_inventory.py` | 新增文件 | 纯新增工具 |

**不含**：数据模型 / 迁移 / 配置键 / 鉴权语义 / 限流阈值 / 工作流开关语义 /
采购配置。⇒ 回退面极小。

## 2. 回退步骤

### 2.1 方案 A（推荐）：回退路由变更，保留守卫与工具

```bash
cd <worktree>
git revert --no-commit 7a1dd691          # 或：git checkout 55a8f2db -- backend/app/main.py
# ⚠️ 若用 revert，需同时移除 main.py 里的两处新注释（否则注释与代码不一致）
cd backend
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory --check-duplicates
# 预期：退出码 1，报「重复注册组=5」（⇒ 确认已回到修前状态）
```

**回退后必须复核的两项**：

1. **既有限流约束仍然成立**（回退只是恢复冗余注册，① 仍在最前 ⇒ 限流不受影响）；
2. **全局校验未被移除**（本包从未改动 `validateProduction()`，
   `git diff` 中不出现 `app/config.py` ⇒ 结构上不可能被移除）。

### 2.2 方案 B：整包回退（不建议）

```bash
git revert 7a1dd691
```

会一并移除守卫与工具 ⇒ 重复注册**失去防回退保护**。仅在必须整体撤销时使用，
且应在同一提交内补回守卫。

### 2.3 **不可**回退的项（红线）

- **不得移除全局校验**（`validateProduction()` / 6 条 `*AuthMisconfiguration`）：
  本包**从未改动**它们 ⇒ 无需回退，也不允许借回退之名削弱。
- **不得移除 `rateLimitDep`**：认证路由的唯一注册**必须**携带它。
- **不得删掉守卫**而只回退修复（那等于把缺陷放回去且不再报警）。

## 3. 回退验证（**已实测**）

执行动作：`git checkout HEAD~1 -- backend/app/main.py`（仅回退路由变更），
随后在同一进程内复跑限流探针并核对全局校验接线。

### 3.1 实测输出

```
--- reverted route change (main.py back to pre-fix) ---
82                                        # include_router 调用数（回到修前）
178:    from app.config import validateProduction
180:    validateProduction()                # ← 全局校验仍在接线，未被移除
224:    # ⚠️ 这里**不再**加域级自检（安全审查 LOW-1）：`validateProduction()` 已在
1 401
2 401
3 401
4 429                                    # ← 既有限流约束仍然成立
5 429
```

### 3.2 判定

| 核对项 | 期望 | 实测 | 判定 |
|---|---|---|---|
| 既有限流约束 | 回退后仍生效 | 第 4 次起 429 | **PASS** |
| 全局校验 | **不被移除** | `validateProduction()` 仍在 `main.py:178/180` 被调用 | **PASS** |
| 回退是否可逆 | 是 | `git checkout HEAD -- backend/app/main.py` 后路由表回到 **471 条 / 0 组重复**，工具退出码 **0** | **PASS** |

### 3.3 回退后的状态说明

回退到修前状态 ⇒ 重复注册重新出现（5 组）⇒ 但**限流仍然生效**（因为带限流的
那一次仍在最前）⇒ 回退**不引入新的安全降级**，只是把「影子路由」这个待引爆的
地雷放回去。这正是「回退安全」的判据：**回退不得比修复前更差**。

## 4. 一键复核脚本

```bash
cd <worktree>/backend
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@localhost:5434/qa_metadata_test_v14d09'
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI='bolt://localhost:7688'
export NEO4J_URI='bolt://localhost:7688'
export MILVUS_TEST_DB_NAME='qa_v14d09'

# ① 路由表去重守卫
python3 /tmp/qa_pytest_lock.py ./.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_d09_route_dedup.py app/tests/integration/test_app_wiring.py

# ② 限流约束（登录端点）
APP_ENV=development AUTH_MODE=stub RATE_LIMIT_ENABLED=true RATE_LIMIT_REQUESTS=3 \
  ./.venv/bin/python -c '<见 verification.md §1.2 的探针>'

# ③ 路由清单工具
APP_ENV=development ./.venv/bin/python -m scripts.route_inventory --check-duplicates
```
