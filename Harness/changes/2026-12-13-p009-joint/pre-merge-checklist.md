# PR #190 合并前检查清单

日期：2026-12-14 · 分支 `feat/p009-b3-t03` → `main` · HEAD `bc4b1780`

## 0. 一句话

代码与测试已就绪（CI 9/9 绿、闸门净新增 0）；**唯一未决项是「改了 CI 判据面 ⇒ 退出码 6」的人工仲裁**，
以及合并后 main 上 T07 的同版三轮。

## 1. PR 事实

| 项 | 值 |
|---|---|
| PR | [#190](https://github.com/sunql/QA/pull/190)（**draft** ⇒ 合并前需 `gh pr ready 190`） |
| 规模 | 15 commits / 63 files / **+7018 −665** |
| 与 main 的关系 | **未落后**（`git log feat/p009-b3-t03..main` 为空） |
| 可合并性 | `mergeable=MERGEABLE`，`mergeStateStatus=BLOCKED`（必需 check `merge-gate / failure-set-diff` 失败） |
| 分支保护 | required = `merge-gate / failure-set-diff`；**`enforce_admins=false`** ⇒ bypass 账号可显式越权合并（`Harness/rules/测试规范.md:317-318` 记载的唯一显式越权口） |
| 闸门结论 | `CI_SURFACE_CHANGED`（退出码 6）· **净新增 0 / 净丢失 0** |
| 最新 CI | run `49208438333` = **9/9 success**（61 分钟） |

## 2. 仲裁对象：CI 相关面改动（工具实测 10 个）

由 `app/utils/ci_surface.detectCiSurfaceChanges` 对 `main..HEAD` 实测得出，与闸门报告一致。

| # | 文件 | 改了什么 | 判据是否被削弱 |
|---|---|---|---|
| 1 | `.github/ci-core-test-set.json` | 核心集 34 → **41**（+6 个 P0 套件 + 公共副本用例）；`enforcedBy` 描述改正（净新增**仍然**是判据） | ❌ 未削弱（**扩大**核心集 + 修正错误描述） |
| 2 | `.github/ci-known-flaky-tests.json` | 6 → **0**（那 6 条是 B1 修好的 SECRET_KEY 环境红） | ❌ 未削弱（清空豁免 ⇒ 更严） |
| 3 | `.github/workflows/ci.yml` | integration 分片上限 90 → **120** 分钟 | ⚠️ 上限放宽，但配套加了**每用例 600 s 硬超时**（见 4）⇒ 挂死不再吃满 job |
| 4 | `backend/app/tests/conftest.py` | `SECRET_KEY` 由 `setdefault` 改**无条件覆盖** + 导入后清 `getSettings` 缓存 / Fernet 单例 | ❌ 未削弱（测试环境不再依赖外部密钥） |
| 5 | `backend/app/utils/ci_surface.py` | 核心集合定义文件加入「CI 相关面」 | ❌ 未削弱（**扩大**仲裁面） |
| 6 | `backend/app/tests/unit/test_ci_surface.py` | 对应新增守卫用例 | ❌ 未削弱 |
| 7 | `backend/app/tests/unit/test_ci_integration_step.py` | 守卫：上限 90 → 120 | ❌ 未削弱（与 3 同步） |
| 8 | `backend/pyproject.toml` | 新增每用例超时（600 s / signal） | ⚠️ 新增**保护**（挂死 ⇒ 该用例失败而非整片作废） |
| 9 | `backend/uv.lock` | 同上（依赖锁定） | ❌ 未削弱 |
| 10 | `backend/alembic/versions/0208_session_ownership_fork_source.py` | 迁移文件被工具计入 CI 面（迁移目录整体在面内） | ❌ 未削弱 |

**仲裁要点**：10 项里 8 项是**扩大判据/修环境**，2 项（CI 上限、每用例超时）是**给挂死兜底**，
没有一项削弱「净新增失败 ⇒ 不可合并」这条主线。

## 3. 合并方式（由你执行）

```bash
gh pr ready 190                        # draft → ready
# 确认判据面清单无误后，用 bypass/admin 账号显式合并：
gh pr merge 190 --squash --admin        # 或 --merge
```
依据：`Harness/rules/测试规范.md:317-318` —— 「改 CI 相关面的 PR（退出码 6）与净丢失待人工确认
（退出码 5）一律 failure；**人工仲裁确认后由 bypass 账号显式合并** —— 这是唯一的显式越权口，用一次留痕一次。」

## 4. 合并后 main 的预期（含一个"预期红"）

| 步骤 | 预期 | 说明 |
|---|---|---|
| main push → CI run **第 1 轮** | 9/9 green | 同一 SHA |
| 该 run 的 merge-gate | **退出码 5（净丢失 6 条）** | ⚠️ **预期红**：白名单清零后，基线那 6 条 SECRET_KEY 环境红从「豁免」变成「真失败 ⇒ 净丢失」—— 这正是 B1 修好的证据，不是回归 |
| `gh run rerun <run-id>`（不带参数 = 重跑全部 job） | 第 2 轮 | **同一 SHA**，runner 全新 |
| 再 `gh run rerun <run-id>` | 第 3 轮 | 同上 |
| 三轮后的闸门 | 退出码 0（0 vs 0） | 净新增 0 / 净丢失 0 |

> `gh run rerun` 无 `--all` 参数：**不带任何 flag 即重跑整个 run**。

## 5. T07 交付物（跑完三轮后归档到本目录）

| 文件 | 内容 |
|---|---|
| `runs.csv` | 每轮：run_id / SHA / 各分片状态 / 收集数 / 失败数 / 跳过原因 / 豁免 / 闸门裁决 |
| `joint.csv` | J01–J08 逐条：场景 / 对应测试节点 / 断言 / 结果 |
| `G1-checklist.md` | G1 放行逐项核对 |
| `migration-rehearsal.md` | 0205→0208 连续迁移演练（空库 + 脱敏旧库副本） |
| 生产准备清单 | 存量身份核对、资产映射差异、灰度、多副本监听 |

## 6. J 场景覆盖现状（合并前不需要，但 G1 需要知道）

| 场景 | 覆盖 | 证据 |
|---|---|---|
| J01 同名异 owner | ✅ | `test_p0_09_t01_asset_key_gate.py`（13 条） |
| J02 部分撤权四入口一致 | ✅ | `test_p0_09_t02_visible_history.py`（10 条） |
| **J03 行列收窄后的旧结果** | ❌ **阻塞** | 需执行期策略指纹 ⇒ P1-03 依赖字段（B6）。任务书明确「缺真实指纹时**不放行** J03」⇒ 按阻塞登记，不假装通过 |
| J04 文档撤权 | ✅ | `test_p0_08_c05.py` + 引用可见性 |
| J05 导出与交付之间撤权 | ✅ | `test_p0_02_acceptance.py::test_c04_*` / 导出 403 |
| J06 公共示例读写删 | ✅ | `test_p0_09_t03_public_example.py`（19 条） |
| J07 无主/混合归属/管理员 | ✅ | 同上 + 审计用例 |
| J08 缺依赖隔离 + 恢复后重判 | ✅ | `test_p0_08_c05.py`（重新授权后可见） |

## 7. 合并前请确认的三件事（生产影响）

1. **行为收紧的存量影响**（不是缺陷，但会让某些历史数据「不再可见」）：
   - 停用/归档（`status != ACTIVE`）的文档**不再能被检索到**（T06）；
   - 关闭 AI 上下文（`ai_context_enabled=false`）的文档同上；
   - 只授权了 `PURCHASE.X` 的用户，**不再看到** `FINANCE.X` 的历史结果（T01/T02）；
   ⇒ 建议发版前在生产库跑一次只读核查：非 ACTIVE 的 catalog 数、有同名跨 owner 表的 document 数。
2. **迁移顺序**：0208 必须先于代码生效（backend 启动时 `alembic upgrade head` 天然满足）。
3. **T07 三轮在 main 上计**：PR 上的轮次不计（任务书要求「同一最终 SHA」）。

## 8. 我建议的执行顺序

```bash
# 1) 核对本清单第 2 节（判据面 10 项）—— 你已确认
gh pr ready 190
gh pr merge 190 --squash --admin

# 2) main 上跑三轮（同一 SHA）
gh run list --branch main --limit 1            # 取 main push 的 run_id
gh run rerun <run_id>                          # 第 2 轮
gh run rerun <run_id>                          # 第 3 轮
# 3) 归档 runs.csv / joint.csv / G1-checklist.md / migration-rehearsal.md
```
