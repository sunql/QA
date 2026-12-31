# Q4-A03 · rollback · 回退办法

日期：2026-12-31 ｜ 分支：`feat/q4-a03-model-gateway-metering` ｜ 基点：`7d521874`

> 本包**未做任何生产侧变更**（未发版、未迁移、未改配置、未改授权数据、未合并、未推 main），
> 因此**生产回退 = 不回退**。以下只覆盖「本分支的代码与产物」两层。

---

## 1　本包实际产生的东西（回退面）

| 层 | 内容 | 是否触达生产 |
|---|---|---|
| 代码 | `backend/app/services/agent_runtime_service.py`（+68/-2）：新增 `_addFailedRoundUsage` + `run_agent_loop` 的 except 分支调用 | **否**（只在本地分支，未合并、未发版） |
| 测试 | `backend/app/tests/integration/test_l4_failure_path_metering.py`（新增，2 用例） | 否 |
| 产物 | `Harness/changes/2026-12-31-q4-a03-model-gateway-metering/**`（六件套 + `tools/` 2 探针 + `evidence/` 4 日志） | 否 |
| 数据库 | **无任何写入**。专用测试库 `qa_metadata_test_q4a03` 只被测试夹具 TRUNCATE/造数；共享库 `5433/qa_metadata` **只做 SELECT** | 否 |
| 配置 / 授权数据 | **零改动**（`llm_config` / `agent_access_policy` / `data_permission_grant` / `system_config` / `agent_tool_config` 一行未动） | 否 |

---

## 2　回退步骤（按需选一级）

### L1 · 只回退代码改动（推荐，最小面）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-a03

# 只还原生产代码，保留归档与测试（用于「保留证据、撤回修复」）
git checkout 7d521874 -- backend/app/services/agent_runtime_service.py

# 验证：修复前的缺陷会重新出现（测试用例 1 变红、用例 2 仍绿）
cd backend && TEST_NEO4J_URI=bolt://localhost:7688 \
  .venv/bin/python -m pytest app/tests/integration/test_l4_failure_path_metering.py -p no:randomly -q
# 预期：1 failed（"实际 0 行"）, 1 passed  ← 即回到修复前语义
```

回退代价：该失败路径的 Token 漏记**恢复**（L4 失败轮不再落台账）。

### L2 · 回退整个分支（丢弃代码 + 归档）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-a03
git reset --hard 7d521874          # 或 git checkout main && git branch -D feat/q4-a03-model-gateway-metering
rm -rf Harness/changes/2026-12-31-q4-a03-model-gateway-metering
```

⚠️ 本包**未 push、未开 PR、未合并**，所以远端无任何需要回退的东西；
若已 push，则远端回退 = `git push --force-with-lease` 到同一 SHA —— **本包未执行，不建议由本包代做**。

### L3 · 回退专用测试库（本包唯一写过的地方）

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/q4-a03/backend
.venv/bin/python -m alembic -x db=qa_metadata_test_q4a03 downgrade base   # 或直接 DROP DATABASE
```

⚠️ 该库是**本包专用**（`backend/.env` 的 `DATABASE_URL` / `TEST_DATABASE_URL` 指向它），
删除不影响 5433 的 `qa_metadata`，也不影响其它包的专用库。

---

## 3　回退后的复核清单

| # | 复核项 | 期望 |
|---|---|---|
| 1 | `git status --short` | 只剩本次回退刻意留下的差异（或全干净） |
| 2 | `git diff --check` | 无输出 |
| 3 | `pytest app/tests/integration/test_l4_agent_loop_metering.py`（若代码已回退） | 既有 4 个用例**仍全绿**（本包改动不影响它们；回退后它们本来就绿） |
| 4 | `pytest app/tests/integration/test_l4_failure_path_metering.py`（若代码已回退） | 1 failed / 1 passed —— **这是「回到修复前」的判据**，不是新的回归 |
| 5 | 5433 库 | 无任何写入痕迹（本包全程只读） |

---

## 4　任务书 §5「回退」条款的对应（本包为「准备与核对」包）

任务书 §5 要求「恢复隔离注册与模型版本，停用临时测试工具，清理授权缓存并复核」。

| 条款 | 本包对应动作 | 状态 |
|---|---|---|
| 恢复隔离注册与模型版本 | **不适用**——本包**未注册**任何隔离测试工具、**未改**任何模型版本（`llm_config` 一行未动） | 无需回退 |
| 停用临时测试工具 | **不适用**——本包**未新增**任何 `agent_tool_config` 行；探针只读 | 无需回退 |
| 清理授权缓存并复核 | **不适用**——本包**未改**任何授权数据；`agent_tool_config_registry` 缓存是进程内、随进程重启即失效 | 无需回退 |
| 本包自产的隔离物 | ① `qa_metadata_test_q4a03`（专用库）② 两个只读探针脚本 ③ 归档目录 | 见 §2 的 L1/L2/L3 |

---

## 5　风险提示（回退时必须知道）

1. **回退代码 = 恢复漏记**。L4 失败轮的 Token 会重新消失。若已在生产观测到该形态的支出，
   回退前请先与 D08 确认「成本缺口是否可接受」。
2. **不要用回退本包来「修」授权缺失**。6 条编排绑定 403、3 个业务库工具 403、
   3/4 active 模型零单价、模型端点无获准登记——这些**都不是代码缺陷**，
   改代码解决不了，只能由授权方补数据（见 `baseline.md` §5 的 U-1 ~ U-12）。
3. **探针脚本是只读的**，可随时重跑复核；它们连的是 5433 共享库，
   若将来共享库结构变化（如 `agent_tool_config.data_layers` 改存数组列），
   探针的 `_layersOf` 需同步调整——**不要**因为探针失配就改生产代码。
4. **本包未触碰 `docker/.env`**（工作区里只有 `docker/.env.example`）⇒ 生产开关状态未变。
