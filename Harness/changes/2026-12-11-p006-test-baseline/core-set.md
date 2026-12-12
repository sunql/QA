# P0-06 T5：核心测试集合与 main 直推门禁

> 裁决（2026-12-11）：核心集合 = backend unit 分片全集 + integration 的 ACL/导出/守卫套件 +
> frontend 全量；main 直推也要过门禁裁决；环境红可白名单，代码缺陷不得白名单。

## 1. 核心集合是什么

机器可读定义：`.github/ci-core-test-set.json`（v1）。

| 范围 | 是否核心 | 说明 |
|---|---|---|
| `Frontend / typecheck + coverage` | 是 | frontend 全量（typecheck + coverage） |
| `Backend / unit shard 0..3` | 是 | unit 全部分片 |
| `Backend / integration shard 0..3` | 否（整 job） | 仅 `coreIntegrationTests` 里列出的 34 个 ACL / 导出 / 守卫套件属核心；分片号只是 CI 的切分方式 |

`coreIntegrationTests` 的选取规则（这是清单，不是通配）：
- **ACL / 数据权限**：`test_data_permission_*`、`*_acl*`、`*_clearance*`、`test_data_access_guard`、
  `test_datasource_visible_roles`、`test_metadata_business_isolation`；
- **导出**：`*_export*`；
- **守卫 / 写门 / 路由鉴权 / 身份**：`test_session_guard_api`、`test_l0_entry_guards`、
  `test_agent_scheduler_identity`、`*_guard`、`*_write_gate`、`*_route_auth`、`test_mcp_auth`。

新增/删除核心套件必须改这份 JSON 并走 CODEOWNER 复核（列表里有 `/.github/ci-core-test-set.json`）。

## 2. 「核心集合零红」的可执行语义

本仓 main 的 CI 基线**本身带既有红**（unit 分片有历史失败），合并判据是
`Harness/rules/测试规范.md` 的「失败集合对差」：**净新增为空才合并**。
⇒ 核心集合的「零红」落地为两条，而不是「绝对零失败」：

1. **净新增失败为 0**（由 `app.utils.ci_failure_set` 的 failure-set-diff 判；
   核心集合是它判据的子集，所以核心集合的净新增失败必然被拦）。
   - 已知环境红从对差里剔除（`.github/ci-known-flaky-tests.json`），
     但白名单**不能**掩盖不可用 job / 覆盖不等价 / CI 相关面改动。
2. **核心集合不得被静默缩小**（由 `.github/scripts/check_core_test_set.py` 判）：
   - 定义里的每一个 job 必须出现在被裁决的 CI run 里；
   - 反过来，CI run 里新出现的 job 必须在定义里分类（否则闸门红，防止新 job 逃出核心集合）；
   - 每个 core job 必须跑完（conclusion ∈ {success, failure}）；
   - `coreIntegrationTests` 里的每个文件必须存在。
   任一不满足 ⇒ 闸门红。

### 2.1 零红模式（`policy.zeroRedMode`）

| 模式 | 行为 | 当前 |
|---|---|---|
| `no-net-new-red-against-baseline` | 核心集合的净新增失败 = 0（由 failure-set-diff 判） + 核心集合不得缺失/不可用 | **默认（已启用）** |
| `absolute` | 核心集合内**任何**失败 ⇒ 红；白名单环境红除外 | **机制已实现，未启用** |

> 为什么默认不用 `absolute`：main 的 core unit 分片原有 17 条既有失败
> （shard0 10 / shard1 6 / shard2 1，2026-12-11 run `48745289314`）。
> **✅ 2026-12-11 已全部修完**（见下方 17 红处置表）；修完后可把
> `.github/ci-core-test-set.json` 的 `policy.zeroRedMode` 改成 `"absolute"` 启用
> （`check_core_test_set.py` 会拉日志、按核心范围挑失败、再用
> `.github/ci-known-flaky-tests.json` 剔除环境红）。

### 2.2 17 红处置表（2026-12-11）

| 组 | 数 | 根因 | 修法 |
|---|---:|---|---|
| `test_rate_limit` | 4 | **潜在生产缺陷**：slowapi 0.1.10 的 `@limiter.limit` wrapper 无条件求值 `request.state.view_rate_limit`，而本仓 `_auto_check=False` 让它从不被设置 ⇒ 未超限请求 KeyError ⇒ **500** | 生产：`rateLimitDep` 兜底设置（生产 75 路由免疫）；测试：改用生产形态（依赖 + enforceRouteLimit） |
| `test_datasource_pool` | 2 | 陈旧期望：只读语句已由 `ALTER SESSION` 改 `SET TRANSACTION READ ONLY`（`ee70bf1d`，受限 instance 抛 ORA-02248） | 更新期望 |
| `test_chat_service` | 5 | 4×`data_summary` 引号被 `wrapUntrusted` 转义（**有意的**注入防御）；1×日志点迁到 `chat_recall` | `html.unescape` 断言；caplog 放宽 |
| `test_chat_service_stream` | 2 | 假 session 缺 `begin_nested`；错误文案统一收敛到 `MSG_LLM_GENERIC`（不泄漏内部细节） | 补 `begin_nested`；断言改用通用文案 + errorType |
| `test_intent_classify_order` | 1 | F5 已把「汇总」等动作词移出短追问词表（**有意**：它们是合法查询开头）⇒ 走长度兜底 CLARIFY | 期望改写并注明 |
| `test_ci_conftest_chain` | 1 | 传递闭包 3 个文件含 import 期钩子（PEP 562 懒加载层/模块级常量）但不在 CI 面 | **精确到文件**加入 `_CI_SURFACE_PATTERNS` |

**净收益**：1 个真生产缺陷（限流 500）+ 16 处「代码已演进、测试未跟上」的覆盖修复。

### 2.3 切 `absolute` 的前置流程（2026-12-11 用户批准）

**现在不切**，按以下顺序：

1. **push 本次改动 → CI 跑一轮 main push run**
   - 17 红是否在 CI 转绿（本地绿 ≠ CI 绿：rate_limit 的验证依赖
     `RATE_LIMIT_ENABLED=false`，而生产默认 true；CI 有 MinIO/SECRET_KEY 环境差异）
2. **确认 exit 6 的仲裁方式**：本次改了 `.github/**` ⇒ 下次 PR/直推会报
   「CI surface changed」要求人工仲裁（**设计行为**）。必须先仲裁通过一次，
   否则闸门判据本身处在变更中，无法判断 absolute 是否真的工作。
3. **确认 integration 核心 34 套件在 CI 零红**
   - 本次修的是 unit 侧 17 红；integration 侧只修了 B-2/B-3。普查时还看到
     `test_apply_*_join_edges` / `test_chat_agent_run` 等失败——**是否属核心 34
     套件、是否已在 CI 绿，尚未确认**。
4. 全绿后才把 `.github/ci-core-test-set.json` 的 `policy.zeroRedMode` 改为
   `"absolute"`。

> 原则：不在「闸门自身正在变更」的窗口里切判据模式 —— 两种红混在一起无法归因。

### 2.4 前置流程的补充（2026-12-12 实测修正）

**第 1 步的前提被低估了：必须「推一轮、不再推、等它跑完」。**

CI run `48801447974` 的 merge-gate 判 `退出码 2`（`UNUSABLE_JOBS`）。本地复跑
对差工具复现同一结论：

```
结论：不可合并（UNUSABLE_JOBS）
原因：存在不可用 job：unit shard 3（基线）/ unit shard 1、2（PR）—— 均为 cancelled
```

根因是 `ci.yml` 的 job 级 `concurrency.cancel-in-progress: true`：连推多次 ⇒
上一轮 run 的分片被取消 ⇒ 被取消的 job **没有完成标记、失败集合为空**。

⇒ **cancelled 的分片既不能当「无失败」，也不能当「有失败」** —— 它根本不可用：

- 当「无失败」⇒ 掩盖真实红（基线 shard3 被取消 ⇒ 它的 14 条真实红没进对差）；
- 当「有失败」⇒ 制造假「净新增」（PR 侧 shard3 真跑了 ⇒ 与空的基线侧对差 ⇒ 报净新增）。

⇒ 切 `absolute` 的第 1 步具体化为：

1. **一次推完**（不要连推）；
2. **等这一轮所有分片都跑完**（无 cancelled）；
3. 这一轮作为下一次推送的**基线** ⇒ 必须有完成标记 ⇒ 可用于对差。

⇒ **执行纪律**（与 failures.md §10 同源）：一次推完，等它跑完，再推下一次。

## 3. main 直推裁决

`merge-gate.yml` 仍是 `workflow_run` 触发（不能加 `push:` 触发器 —— PR 会用自己分支上的
闸门文件并伪造同名 success check）。job 级条件放行两种被裁决对象：

```
event == 'pull_request' ||
(event == 'push' && head_branch == 'main')
```

基线选择（两侧都用「main 的 push run」，同一完成标记协议）：

| 被裁决对象 | 基线 | 时间窗 |
|---|---|---|
| PR | PR 的 CI 事件派发**之前**最新完成的 main push run | `created_at <= 判据 run 的 created_at` |
| main 直推 | **本次 push run 之前**最近完成的 main push run | `created_at < 判据 run 的 created_at`，且 `id != 判据 run` |

其它条件（jq 侧独立复核，不只靠查询串）：`event == "push"`、`head_branch == "main"`、
`status == "completed"`、`conclusion != "cancelled"`、`head_repository == 本仓库`（大小写不敏感）。

**无基线处理**：
- **首次 main 直推**（历史上确实一次其他 main push run 都没有：README 之外的判定变量
  `TOTAL_MAIN_PUSH_RUNS == 0`，排除本次 run）⇒ **跳过对差**，落一个
  `neutral` check，标题明写「无基线可比 ⇒ 跳过，不是通过」。服务端 `neutral` 不是
  success，不会被误读成通过。
- **拉取失败 / jq 缺失 / created_at 为空** ⇒ `failure`（fail-closed），
  不能把「判不出来」降级成「没有基线」。
- **有历史 run 但一个都不能当基线**（全被 cancel-in-progress 取消 / 缺完成标记 /
  pytest 没跑完）⇒ `failure`（fail-closed，**不是** neutral）。判定用独立计数区分
  「真·首次」与「历史 run 不可用」，否则「过滤后为空」会被误判成首次而放行。
- **有上一次 run 但不可用**（job 被取消 / 缺完成标记 / pytest 没跑完）⇒ 工具退出码 2
  ⇒ `failure`（fail-closed，不是 neutral）。neutral 仅留给「确实没有更早的 run」。

呈现：main 直推没有 PR check 可挂，闸门把同名 check 落到被判 run 的 `head_sha` 上
（`merge-gate / failure-set-diff`），结论红 ⇒ admin 可见；push 本身已经发生，
闸门不阻止 push，只阻止「下一次 PR 合并」并留报告。

⚠️ 工具复用的是同一份 `ci_failure_set`：其中「run 已过期（PR 推了新 commit）」的
措辞是 PR 形状的；对 main 直推，它的含义是**本次 run 之后 main 又推进了** ⇒ 该 run
不再代表 main 当前 head ⇒ 同样 fail-closed（用最新那次 main push 的 run 重新裁决）。
main 直推若改了 CI 相关面（`.github/**`、conftest、分片工具等），工具判退出码 6
（须人工确认）—— 这是既有安全性质，不是回归。

## 4. 已知环境红白名单（`.github/ci-known-flaky-tests.json`）

当前登记 **28 条**（6 条 SECRET_KEY + 22 条 MinIO），全部有确证的环境根因。

### 4.1 SECRET_KEY 无效占位符（6 条）

`app/tests/unit/test_datasource_service_probe.py` 里调用
`DataSourceService.create`（⇒ `encryptApiKey`）的用例：

- `TestCreateFillsProbedVersion::{test_empty_version_filled_by_probe,
  test_user_declared_version_wins, test_probe_failure_does_not_block_create}`
- `TestUpdateRefillsProbedVersion::{test_conn_changed_and_empty_version_refilled,
  test_existing_version_not_overwritten_when_params_unchanged,
  test_explicit_update_version_wins_over_probe}`（`_seed` 调 create）

证据：`backend/app/tests/conftest.py` 用 `os.environ.setdefault("SECRET_KEY", …)`；
CI 预设了无效占位符时 setdefault 不生效 ⇒ `ConfigError: SECRET_KEY 不是合法的 Fernet 密钥`
（memory: `qa-system-ci-invalid-secret-key`，2026-12-08 实测 6 条红）。
修复是 conftest 全局改造（无条件覆盖 + `cache_clear()` + `resetFernet()`），
**不在 P0-06 T5 的代码面**；登记为环境红并 180 天老化复核。

### 4.2 CI 未提供 MinIO（22 条）

`app/tests/integration/test_document_artifact_read_api.py`（15 条）与
`test_document_artifact_lifecycle.py`（7 条）的对象存储套件。

证据：2026-12-11 run `48745289314` 的 integration 日志里同根因出现 **85 次**
`app.infrastructure.object_storage.ObjectStorageError: MINIO_ENDPOINT 未配置`
（ci.yml 的 integration job 只设了 `MINIO_ROOT_USER/PASSWORD`，没有 `MINIO_ENDPOINT`，
也没有可用的 MinIO 端点）⇒ 用例在 CI 上**结构上不可能通过**，不是代码回归；
本地带 MinIO 时通过。修复属 CI 环境配置（补 `MINIO_ENDPOINT` + 服务），不在本批代码面。
登记用途：给 main 直推的新对差机制降噪（否则这 22 条会随分片轮转反复成为「净新增」）。

**明确不登记（代码/夹具缺陷，按规则不得白名单）**：
- `test_multistep_global_filter.py` 的 3 条（曾被 T1 台账标为 B-1）：
  2026-12-11 CI run `48745289314` 的 traceback 显示
  `AttributeError: '_GlobalFilterLlm' object has no attribute 'completeStream'`
  ⇒ 流式改造后测试替身没跟上，属**代码/夹具缺陷**，三次 main run 均稳定复现。
- B-2/B-3 的结构性错配、schema 演进导致的陈旧夹具
  （`test_knowledge_compiler_reconcile.py`、`test_ontology_reconcile_sync.py`、
  `test_chat_l1_routing.py`、`test_evidence_metric_result.py` 等）⇒ 同样不得白名单。

## 5. 改动与验证

改 `.github/**` 会触发 merge-gate 的「CI 相关面」守卫（退出码 6，须人工仲裁）；
本批的 main 直推会因此显示红 —— 这是设计行为，不是回归。

本地验证（不跑 pytest）：
```bash
# YAML 解析 + 复刻 workflow 契约守卫
backend/.venv/bin/python -c "import yaml; yaml.safe_load(open('.github/workflows/merge-gate.yml'))"

# 白名单必须能被工具自己的加载器解析
cd backend && .venv/bin/python -c "from app.utils.ci_flakes import loadFlakeWhitelist, defaultWhitelistPath; print(len(loadFlakeWhitelist(defaultWhitelistPath())))"

# 核心集合检查器（对真实 run 跑；cancelled 的 core job 会让它红 —— 预期）
.venv/bin/python .github/scripts/check_core_test_set.py --repo sunql/QA --run <run-id>

# 对差工具对 main push 两个 run 的可执行性
.venv/bin/python -m app.utils.ci_failure_set --repo sunql/QA --base-run <prev-main-run> --pr-run <this-main-run>
```

## 6. 切 `absolute` 前的判据自检（2026-12-12 补）

`absolute` 模式此前**零覆盖**：

- `check_core_test_set.py` 在 `.github/scripts/` 下 ⇒ 不在 `app/tests/` 里 ⇒
  pytest 根本不收集它；
- `ci_surface._CI_SURFACE_PATTERNS` 只覆盖 `.github/workflows/` ⇒ 改这个脚本
  **不触发**「CI 相关面」仲裁 ⇒ 可以悄悄把判据改软（例如去掉「核心 job 没跑完」
  的检查 ⇒ cancelled 的分片也能判绿）。

⇒ 两处补齐（`ad3c69c0`）：

1. **新增 `backend/app/tests/unit/test_check_core_test_set_absolute.py`**（5 条）：
   - 核心 job（`core: true`）的失败**全部**计入核心；
   - 非核心 integration 分片**只**认 `coreIntegrationTests` 里声明的文件；
   - 白名单环境红被剔除（否则 22 条 MinIO 环境红会让 `absolute` 永久红）；
   - 不可用 job（cancelled）的失败集合不参与；
   - 端到端判红（核心有失败 ⇒ 判红）。
   **变异反证已实测**：把「非核心分片按 `coreIntegrationTests` 过滤」那段删掉
   ⇒ 对应用例转红 ⇒ 断言不是空集恒真。
2. **`.github/scripts/` 整个目录进 CI 相关面** + 反向守卫「该目录下每个脚本
   都必须在 CI 相关面里」⇒ 改闸门脚本必须人工仲裁。

### 6.1 本地实证（对真实 run 跑闸门）

```bash
# 默认模式
backend/.venv/bin/python .github/scripts/check_core_test_set.py \
  --repo sunql/QA --run 48801447974 --core-set .github/ci-core-test-set.json
# ⇒ FAILED：核心 job 没跑完：unit shard 1 / 2（cancelled）

# absolute 模式（同一 run，临时把 zeroRedMode 改成 absolute）
⇒ 同样 FAILED（cancelled 的检查先命中）⇒ absolute 的失败提取路径未被触发
  ⇒ 该路径的覆盖靠 §6 的单测保证（变异反证）
```

⇒ **切 `absolute` 的两个前提已满足**：① 判据本身有覆盖且被变异反证钉住；
② 闸门脚本改动受仲裁保护。剩下的前提是「一轮所有分片都跑完的 CI run」。

## 7. 第一轮「干净的」CI run（2026-12-12）

**推送**：`444034f5..6f27564e`（22 个提交）+ `c47a3946`（补记本文档）。
**CI run**：`48901873838`（`c47a3946`）。

> ⚠️ **本节本身就是一次「连推」的反面教材**：推完 `6f27564e` 之后我又补推了
> 一个纯文档提交 `c47a3946` ⇒ `cancel-in-progress` 取消了 `48901810464`
> ⇒ 那一轮白跑。⇒ **「推一轮」指的是「推完就别再动」——包括别为了补文档再推。**
> 教训落地：文档补记应当**在推之前**写完。

这一轮是切 `absolute` 的**必要前提**（§2.4）：所有分片都跑完（无 cancelled）
⇒ 这一轮本身可作为下一次推送的**基线**（有完成标记 ⇒ 失败集合可信）。

⚠️ **不要在它跑完前再推**：连推 ⇒ `concurrency.cancel-in-progress` 取消上一轮
⇒ 分片变 cancelled ⇒ 既造不出可信基线，又让闸门 fail-closed。

## 8. 切 `absolute` 的可行性核算（2026-12-12）

`absolute` 模式下会判红的**全部**失败面：

| 来源 | 是否计入 | 说明 |
|---|---|---|
| **4 个 unit 分片的全部失败** | ✅ 计入 | `core: true` 的 job ⇒ 该 job 的失败**全部**属核心（不分文件） |
| **34 个 core integration 套件的失败** | ✅ 计入 | 非核心分片里只认这 34 个文件 |
| 其余 integration 文件的失败 | ❌ 不计入 | 分片里非核心文件的失败不算核心失败 |
| **22 条 MinIO 环境红** | ❌ 不计入 | 两个文件（`test_document_artifact_read_api` / `_lifecycle`）**不在**核心 34 里 ⇒ 无论白名单与否都不影响 `absolute` |
| **6 条 SECRET_KEY 环境红** | ⚠️ 计入但被豁免 | 在 `test_datasource_service_probe.py`（unit ⇒ 核心）⇒ **必须靠白名单剔除**（`applyFlakeExemptions` 对称豁免，base 为空只看本次 run） |

⇒ `absolute` 可行的充要条件：
1. **4 个 unit 分片全绿**（除 6 条白名单环境红）；
2. **34 个 core integration 套件零红**。

⇒ 这也是为什么本批把 unit shard3 的 14 条红清完是**必要前置**：unit 分片属核心，
那条分片红 ⇒ `absolute` 必红。

## 9. `absolute` 模式的判据自检（对真实 run 跑，2026-12-12）

把 `zeroRedMode` 临时改成 `absolute`，对**旧 run** `48801447974` 跑一遍
`_absoluteCoreFailures`（拉 CI 日志 → 按核心范围挑失败 → 剔除白名单）：

```
共 19 条核心失败：
  test_mcp_auth.py × 5                      ← 批 2（aaaa9b67）
  test_agent_orchestration_menu_seed.py      ← 批 8（5a44517f）
  test_agent_orchestration_schemas.py        ← 批 8
  test_compose_centos_overlay.py            ← 批 8
  test_dependencies.py                       ← 批 8
  test_home_dashboard_migration.py × 2       ← 批 8
  test_home_dashboard_service.py             ← 批 8
  test_no_sqlite_fallback.py                ← 批 8
  test_orm_check_constraints.py × 2          ← 批 8
  test_report_sections.py × 2                ← 批 8
  test_workflow_models.py × 2                ← 批 8
```

⇒ **19/19 全部是本批已修的**（不是「大概好了」——是逐条对得上的）。
⇒ 只要新 run（`48901873838`）里这 19 条全转绿，**核心失败数 = 0**
⇒ `absolute` 模式的闸门就能通过。

⚠️ 同时验证了两件事：
1. `absolute` 的失败提取路径**真的接上了线**（此前零覆盖、从未被触发过）；
2. 白名单剔除生效（22 条 MinIO 环境红**不在**这 19 条里 —— 它们本来就不在
   核心 34 套件里）。

## 10. 切 `absolute`（2026-12-12 落地）

### 10.1 前置全部满足

| 步 | 证据 |
|---|---|
| ① 判据本身有覆盖（absolute 路径被测） | `ad3c69c0`：5 条单测 + 变异反证（改坏过滤逻辑 ⇒ 转红） |
| ② 闸门脚本改动受仲裁保护 | `ad3c69c0`：`.github/scripts/` 进 CI 相关面 + 反向守卫 |
| ③ 有一轮**所有分片都跑完**的 CI run 作基线 | run `48907934494`（9/9 job completed，**0 个 cancelled**） |
| ④ 核心集合零红 | **absolute 模式对 `48907934494` 实测：核心失败 0 条**（§10.2） |

### 10.2 切换前的最后一次实测

```bash
coreSet = loadCoreSet(.github/ci-core-test-set.json)   # zeroRedMode = absolute
_absoluteCoreFailures(coreSet, "sunql/QA", "48907934494")
→ 核心失败条数: 0
```

⇒ 6 条 SECRET_KEY 环境红**被白名单正确剔除**；29 条 MinIO 环境红**不在核心 34
套件里**（unit 分片属核心、integration 非核心分片只认声明的 34 个文件）⇒ 都不计入。

### 10.3 为什么这一轮能拿到绿

上一轮（`48901873838`）merge-gate 判 `退出码 2`（UNUSABLE_JOBS），**全部来自基线侧**
（`48801447974` 的 unit shard1/2 被 40 分钟上限掐断 ⇒ 失败集合为空）。
本轮的基线 = `48907934494`（完整）⇒ 两侧都可用 ⇒ 对差成立。

⚠️ 且 **`.github/ci-core-test-set.json` 不在 CI 相关面清单里** ⇒ 切 `absolute`
本身**不触发退出码 6**（CI-surface 仲裁）⇒ 这一轮可以直接验证判据，不需要人工放行。

⇒ **后续项**：这份 JSON **就是判据本身**（改它 = 改「可合并」的判据），却没进
CI 相关面 ⇒ 改它不触发仲裁。⚠️ 这与 `.github/ci-known-flaky-tests.json`
（**已在**清单里）待遇不一致。⇒ 下一批补进清单（届时该 push 会判 exit 6，
属设计行为）。

## 11. `absolute` 落地验证（2026-12-12 最终轮）

**CI run `48914631671`（`c350ef7d`）+ merge-gate `48920043893`**：

```
9/9 job 全部 completed，0 个 cancelled        ← 第一次做到
Frontend ✅  unit 0/1/2 ✅                    ← unit 侧第一次全绿
unit 3 ❌ = 6 × SECRET_KEY（白名单）
int 1/2/3 ❌ = 29 × MinIO（环境红，非核心套件）

tool_exit_code=0
core_check_exit_code=0
gate_title=净新增 0 ⇒ 可合并（含 28 条已知抖动豁免）

核心测试集合检查（run 48914631671）
- 判定模式：absolute
  （核心集合内任何失败 ⇒ 红；白名单环境红除外）
- 核心 job：Frontend/unit 0/1/2 = success，unit 3 = failure
- 结果：OK
```

⇒ **`absolute` 模式真绿**（不是「机制已实现」而是「已在真实 run 上判过并通过」）。

### 11.1 这一轮为什么第一次能拿到绿

三个条件同时成立（此前从未同时成立过）：

| 条件 | 之前 | 现在 |
|---|---|---|
| 本轮所有分片跑完 | ✘ unit 0/1 被 40 分钟上限掐断（95%/98%） | ✔ 上限提到 90 分钟 ⇒ 9/9 completed |
| 基线 run 完整 | ✘ `48801447974` 的 unit 1/2 被掐断 ⇒ 闸门恒判 UNUSABLE_JOBS | ✔ `48907934494` 9/9 completed |
| 判据本身 | ✘ 相对基线不新增（基线会漂移 + cancelled 空洞） | ✔ absolute（核心集合零红） |

⇒ **「一次推完 + 给足上限 + 切 absolute」三者缺一不可。**

## 12. 代码评审发现的门牙缺口（2026-12-12，评审后补）

评审（`code-reviewer`，8 个提交）结论：**0 CRITICAL / 1 HIGH / 4 MEDIUM / 2 LOW**。
生产改动本身**判定为正确且安全**（独立核实了 0201 迁移的 `NOT NULL DEFAULT false`、
逐个核对了 5 个 ACL 判定点都直接读 ORM 属性而非走 DTO ⇒ fail-closed 未被削弱）。

但发现了三处「门牙缺口」——本批自己新增的守卫/判据**自己没被保护**：

| 缺口 | 风险 | 修法 |
|---|---|---|
| **HIGH**：`test_check_core_test_set_absolute.py` **既不在 CI 相关面、也不在 CODEOWNERS** | 它是 absolute 模式**唯一**的覆盖证明；软化它的断言 ⇒ absolute 变成没接线的开关，且**没人复核**（CI 相关面不报 exit 6 + CODEOWNERS 无条目） | 重命名为 `test_ci_check_core_test_set_absolute.py`（同时命中 `^backend/app/tests/(?:.*/)?test_ci_.*\.py$` 与 CODEOWNERS 约定）+ 补 CODEOWNERS 条目 |
| **MEDIUM**：AST 版 sqlite 守卫**比它替换掉的 grep 守卫窄** | 漏掉：关键字实参（`create_engine(url=…)`）、DSN 存在变量里（`SQLITE_URL = "sqlite://…"`）、f-string、`sqlalchemy.orm.Session`、`sessionmaker(bind=…)` | 扫 `node.keywords` + 扫「被赋成 sqlite DSN 的变量名」+ f-string 静态片段 + `Session` 进工厂名模式；并把这 6 种形态补进变异反证用例 |
| **MEDIUM**：新的表级守卫会被**其它套件在共享库里建的临时表**误伤 | 本地 unit 与 integration 共用 `qa_metadata_test` ⇒ `bpsupplier` 等表会被当成「迁移建了表却没建 ORM 模型」 | 判据收紧为「**有主键的表**」（本仓约定：迁移建的表都有 `id … PRIMARY KEY`；测试自建的临时表没有）⇒ 仍覆盖真实漂移（变异反证：造一张带 PK 的表 ⇒ 转红），且不再误伤测试临时表 |
| **MEDIUM**（评审补充）：表级豁免名册是「裸集合」 | 来源迁移被删除/改名后豁免**静默存活** ⇒ 那张表从此没人看着 | 每条豁免绑定到来源迁移（`_MIGRATION_LOCAL_TABLE_SOURCES`）+ 断言「来源迁移仍在仓内」（变异反证已实测：指向不存在的迁移 ⇒ 转红） |
| **MEDIUM**（评审补充）：`test_no_sqlite_fallback` / `test_orm_check_constraints` 两个**既有的**承担闸门牙齿的守卫用例**也不在授权面里** | 它们的命名早于「守卫用例一律 `test_ci_` 前缀」的约定 ⇒ 改软它们 = 解除守卫且没人复核 | 用**显式路径**钉进 CI 相关面 + CODEOWNERS（**不改名** —— 大量历史文档引用了这两个文件名，改名会让引用失效） |

⇒ **元教训**：**新增守卫时，守卫自己也要进「CI 相关面」+ CODEOWNERS**
（本批自己就违反了它引用的纪律：`ci_surface.py` 的注释写着「改守卫 = 解除守卫
⇒ 守卫用例本身必须在 CI 相关面里」）。

## 13. 最终裁决与收尾（2026-12-12）

### 13.1 最后一轮完整验证（run 48936241795 + gate 48940640464）

| 项 | 结果 |
|---|---|
| CI | 9/9 job completed、0 cancelled |
| 失败面 | 35 条（基线 37）：净新增 0、**净丢失 2** |
| 净丢失的 2 条 | `test_chat_stream_l1_l4` 的 2 条 —— **正是本批修好的夹具**（本地 7 passed 实证） |
| `core_check_exit_code` | **0**（absolute 模式核心零红） |
| `tool_exit_code` | **5**（净丢失待人工确认 —— 设计行为：失败消失必须人工确认不是「藏」） |
| CI 相关面 | CODEOWNERS / `ci_surface.py` / 新守卫 ⇒ 同样需 owner 复核 |

⇒ **用户已 bypass 确认**（2026-12-12 口头确认「好的」）。

### 13.2 净丢失 = 真修复的判别证据链

闸门要求「失败消失须人工确认不是藏失败」。本批的证据链（供同类场景复用）：

1. **本地定向复跑**：`test_chat_stream_l1_l4.py` 7 passed（真实 PG + Neo4j + Milvus）；
2. **修的是夹具不是断言**：`BusinessObject` 补 `header_class_id`（0133 NOT NULL），
   没有改任何断言 ⇒ 用例的验证强度不变；
3. **修复前后的用例本体逐字相同**（`git diff` 只有夹具段）。

### 13.3 收尾提交

- `0cb60b8f`：夹具契约守卫扩到 helper 文件（`_semantic_rows.makeBusinessObject`
  这类造数 helper 也会直接构造 ORM 对象 ⇒ 只扫 `test_*.py` 会漏掉一整条造数路径）。
  变异反证：临时去掉 helper 里的 `header_class_id` ⇒ 守卫转红并精确报出
  `_semantic_rows.py:243`。

## 14. 遗留项 3 落地：CI 补 MinIO 服务（2026-12-12）

### 14.1 改动

| 文件 | 内容 |
|---|---|
| `.github/workflows/ci.yml` | integration job 增加 **minio service container**（`ghcr.io/sunql/qa-ci-minio:RELEASE.2023-03-20T20-16-18Z`，与「Start isolated Milvus」步骤同款自托管镜像；端口发布宿主 9000；curl 健康检查）+ job env 补 `MINIO_ENDPOINT: 127.0.0.1:9000` |
| `.github/ci-known-flaky-tests.json` | **28 → 6 条**：移除 22 条 MinIO 环境红（环境已修复，豁免依据消失）；保留 6 条 SECRET_KEY |

### 14.2 关键澄清：与 milvus-minio 无关

compose 起的 `milvus-minio` 是 **Milvus 自己的内部存储**（端口不发布到宿主）；
新增的 service container 是**应用的对象存储**（对齐生产 `qa-objects` 的角色）。
两者并存，互不干扰。

### 14.3 验证

- 本地真 MinIO 下 4 个文件 23 用例全绿（artifact_read 15 + artifact_lifecycle 7 + dictionary 2 + sync_index 5 中的前两者）；
- `dictionary` / `sync_index_chain` 已实证只打桩 embedding/Milvus、不依赖真实
  embedding ⇒ MinIO 修复后无次生红；
- 单测 `test_object_storage.test_missing_config_raises` 用 `patch.dict(clear=True)`
  ⇒ 不受 CI 提供 MINIO_ENDPOINT 影响；
- 白名单加载器实测解析 6 条通过。

### 14.4 预期的 CI 行为变化

- 29 个对象存储用例**首次真正执行**（15+7+2+5）；若在 CI 上有平台差异失败，
  将表现为**净新增红**（不再被白名单遮住）⇒ 这是想要的信号；
- 白名单只剩 6 条 SECRET_KEY（unit shard 3）；
- 本次 push 改了 `ci.yml` + 白名单 ⇒ 双双属 CI 相关面 ⇒ 闸门 exit 6
  （需人工仲裁，设计行为）。

## 15. MinIO 落地验证（2026-12-12 最终轮）

### 15.1 两个迭代

| 提交 | 结果 | 教训 |
|---|---|---|
| `05042c6d`（service container） | ❌ 4 个 integration shard 起跑 6 分钟即死：`Service container minio failed` —— **镜像默认 CMD 是 `["minio"]`（无 `server` 子命令 ⇒ 打印帮助文本）**，而 GitHub service container **无法覆盖 CMD** | service container 只能透传 docker run 的 flag，不能改命令 ⇒ 需要 command 覆盖的镜像必须走 `docker run` 步骤 |
| `fcd0b80c`（docker run 步骤） | ✅ **8/9 job success**：全部 4 个 integration shard 绿（含 29 个对象存储用例首次真跑全过）+ 3 个 unit shard 绿 | `docker run` 显式给 `minio server /data`（compose 同款形态）+ 60s curl 健康探活 |

### 15.2 闸门裁决（48969134932）

```
基线 48947797961：失败 35（计入对差 29）
本轮 48964666048：失败  6（计入对差 0）
净新增 0 / 净丢失 29   ← 消失的 29 = MinIO 修复（环境红 → 真跑真过）
core_check_exit_code = 0（absolute 核心零红）
tool_exit_code      = 5（净丢失待人工确认 —— 设计行为）
```

净丢失的 29 条 = `artifact_lifecycle(7) + artifact_read_api(15) + dictionary(2) +
sync_index(5)`，与 MinIO 修复逐条对应；真跑证据 = integration shard 1/2/3 全部
success。**用户确认 bypass。**

### 15.3 CI 覆盖空洞消除

- 对象存储用例从「CI 上从未执行（白名单遮住）」变为「真跑、真过、失败即真实信号」；
- 白名单只剩 6 条 SECRET_KEY（`test_datasource_service_probe`，unit shard 3）；
- 失败面 37 → **6 条**，全部是已登记环境红。
