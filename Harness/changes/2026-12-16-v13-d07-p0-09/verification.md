# D07 · P0-09 跨线联合验收 G1（V1.3）—— 验证记录

环境别名：PG `localhost:5433/qa_metadata_test_v13d07`（alembic head `0218`）
＋ Neo4j `bolt://localhost:7688` ＋ Milvus `qa_v13d07`（本包**未写向量**）；
pytest **全程串行**（`python3 /tmp/qa_pytest_lock.py`）。

环境变量（`/tmp/qa_d07_env.sh`）：

```bash
export TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d07"
export DATABASE_URL="$TEST_DATABASE_URL"
export TEST_NEO4J_URI="bolt://localhost:7688" NEO4J_USER=neo4j NEO4J_PASSWORD=***
export MILVUS_DB_NAME=qa_v13d07 MILVUS_TEST_DB_NAME=qa_v13d07
export SECRET_KEY="p009-d07-test-secret-key-not-for-production" APP_ENV=test RATE_LIMIT_ENABLED=false
```

## 1. 基线（改动前）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_batch1_recheck.py
→ 57 passed in 66.97s     # exit 0
```

本包**零生产代码改动** ⇒ 该基线在包末仍须全绿（见 §5 回归）。

## 2. 本包新增取证（7 条用例）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -p no:randomly -v \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_v13_d07_doc.py
```

| 用例 | 结果 |
|---|---|
| `test_p0_09_v13_d07_scope.py::test_j03_real_narrowing_changes_fingerprint_and_isolates_old_aggregate` | PASSED |
| `test_p0_09_v13_d07_scope.py::test_j03_multi_step_real_narrowing_isolates_whole_answer` | PASSED |
| `test_p0_09_v13_d07_scope.py::test_x01_fork_registration_failure_leaves_no_orphan_after_separate_commit` | PASSED |
| `test_p0_09_v13_d07_scope.py::test_x03_copy_then_revoke_then_read_copy_reevaluates_dependencies` | PASSED |
| `test_p0_09_v13_d07_doc.py::test_j04_mixed_sql_and_revoked_citation_hides_clause_keeps_numbers` | PASSED |
| `test_p0_09_v13_d07_doc.py::test_j04_revoked_citation_direct_download_is_blocked` | PASSED |
| `test_p0_09_v13_d07_doc.py::test_x02_copy_then_continue_question_uses_copy_visible_set` | PASSED |

→ **7 passed in 10.97s**，exit 0。

### 2.1 逐条实测结论

| 用例 | 输入（角色 / 前状态） | 期望 | 实测 |
|---|---|---|---|
| J03 单步 | 普通用户；asset 模式，允许列 `ID`+`AMOUNT`；消息行记录**真实计算**的执行时指纹 | 真实收窄（仅允许 `ID`）⇒ 当前指纹变化 ⇒ 旧聚合「合计 5000 万」隔离 | 收窄前可见（对照）→ 收窄后指纹 `c601c9b28c3bcc36` ≠ 记录指纹 → 旧值不在响应体，`ISOLATED_HISTORY_CONTENT` 出现 |
| J03 多步 | 普通用户；两步各依赖 `ZJTH.PRECEIPT`（列 ID+AMOUNT）与 `ZJTH.PSUPPLIER`（列 ID） | 只收窄第一步的资产 ⇒ 整条汇总隔离 | 两步指纹不等（前置）→ 收窄后「第一步旧聚合值 999」不在响应体 → 整条占位 |
| X01 | 普通用户；**先 flush 消息行进库**（同一事务未 commit）再让归属登记失败 | 零孤立副本（消息行 + 归属行都无残留）；源会话零改动 | `flushed` 前置标记命中 → `fork-*` 消息行 0 条 + `SOURCE_FORK` 归属行 0 条 → 源会话仍 2 行 |
| X03 | 普通用户；复制时**尚有权** → 副本经续问获得归因 → 之后撤权 | 副本按原依赖**重新判定**，不泄旧值 | 归因前置命中 → 撤权前旧值可见（对照）→ 撤权后读副本 403 且不含旧值 |
| J04 混合 | 普通用户；一条回答同时带 SQL 与指向 L3 文档的引用 | 失权条款原文不得出现在任何出口 | 会话面与 PDF 面均不含「机密条款原文：逾期按 3% 计罚」 |
| J04 直接下载 | 普通用户（密级不足）访问 L3 文档原件 | 403 且不含字节 | HTTP 403，响应体不含 `%PDF` |
| X02 副本续问 | 普通用户；副本含 PURCHASE 可见回答 + FINANCE 同名表失权回答 | 上下文只含副本自己当前可见的回答与 SQL | 第一问建立归因 → 第二问：PURCHASE 回答**确实进上下文**（对照）→ FINANCE 正文与其 SQL 均不进 |

## 3. 变异测试（防假绿 —— 逐条实测）

**规则**：改坏对应生产判定 ⇒ 对应用例**必须红**。全部变异均在**独立连接**上做完
后**立即还原**（`git diff --stat` 复核生产文件零改动）。

| 编号 | 变异（改坏什么） | 期望红的用例 | 实测 |
|---|---|---|---|
| M1 | `history_visibility._evaluateVisible`：把「当前指纹 vs 记录指纹」比对短路为 `current = None`（模拟收窄检测失效） | J03 单步 | ✅ **红**（`AssertionError: 收窄后旧聚合值不得继续展示`） |
| M2 | `history_visibility._stepsSnapshotNoLongerAllowed`：同样短路指纹比对（多步路径） | J03 多步 | ✅ **红**（`AssertionError: 收窄后多步旧聚合不得展示`） |
| M3 | `session_fork_service.forkSessionCopy`：把「归属登记」挪到「消息 commit」**之后**（模拟旧实现的分离事务 ⇒ 产生孤立副本） | X01 | ✅ **红**（`AssertionError: 登记失败后不得残留已 flush 的消息行（须同事务回滚）`）。**对照组**：既有 `test_p0_09_batch1_recheck.py::test_x01_fork_registration_failure_leaves_no_orphan` 在同一变异下**也红**（`assert 3 == 0`）⇒ 本包用例并非唯一防线，但**覆盖了既有用例未触及的「已 flush」形态** |
| M4 | `chat_context._loadRecentRounds`：去掉「按可见性过滤 assistant 行」 | X02 副本续问 | ✅ **红**（`AssertionError: 失权回答的 SQL 也不得进入上下文`，响应体含 `[SQL: SELECT ID FROM FINANCE.ORDER_DETAIL]`） |
| M5 | `sensitive_access_gate._assertAssetModeStillAllowed`：让资产级复核直接 `return`（模拟「授权已撤但仍放行」） | X03 | ✅ **红**（用例失败）。⚠️ 实测澄清：X03 的 403 来自**会话级资产复核**（`revalidateSessionReadAccess` → `_assertAssetModeStillAllowed`），**不是**来自逐条指纹比对 ⇒ 指纹短路（M1）**不会**让 X03 变红（实测确认）。两条防线各自独立，本包不混淆 |

**已知的「假绿陷阱」（本包在设计阶段实测到并规避，记录在案）**：

| 陷阱 | 现象 | 本包的规避 |
|---|---|---|
| **副本无归因 ⇒ 恒隔离** | 刚复制的副本没有 `session_query_state` ⇒ 读时一律按「无法归因 ⇒ 隔离」⇒ **无论撤没撤权，旧值都不出现** ⇒ 「副本里没有旧值」是**恒真断言** | X03/X02 先让副本**经续问获得归因**，并断言「撤权前旧值可见」作前置对照 ⇒ 断言才有判别力 |
| **手种过期指纹** | 既有 J03 用例手种 `"0000000000000000"` ⇒ 只验「指纹不等 ⇒ 隔离」，**不验**「收窄 ⇒ 指纹变化」 | 本包用**真实授权变更**（`allowedColumns` 变少）⇒ 两半都验 |
| **注入点在 flush 前** | 既有 X01 注入点在消息行 flush **之前** ⇒ 回滚天然干净 ⇒ 证明不到「同事务」 | 本包注入点后移到 **flush 之后** |
| **上下文为空 ⇒ 否定断言恒真** | 若副本续问的上下文本就是空的，「失权内容不进上下文」恒真 | 本包先断言**仍有权的回答确实进上下文**（上下文非空）⇒ 否定断言才有意义 |
| **防线张冠李戴** | 误以为 X03 的 403 由逐条指纹比对把关（实测：来自会话级资产复核；指纹短路不影响 X03） | 变异表逐条标注**实际把关的代码路径**（M5 = 资产级复核）⇒ 不把一条防线的绿当作另一条防线的绿 |

## 4. 代码质量

| 检查 | 命令 | 结果 |
|---|---|---|
| lint | `.venv/bin/python -m ruff check app/tests/integration/test_p0_09_v13_d07_scope.py app/tests/integration/test_p0_09_v13_d07_doc.py app/tests/integration/p009_d07_support.py` | **All checks passed!** |
| 文件规模 | `wc -l` | scope 447 / doc 239 / support 235 ⇒ **均 < 800**（仓库上限） |
| 生产代码改动 | `git diff --stat` | **零**（仅新增测试与档案） |
| 迁移 | — | **未新增**（0219+ 编号未占用） |
| `git diff --check` | — | exit 0 |

## 5. 回归（本包新增 + P0-09/P0-07/P0-08/P1-03 相关套件）

```bash
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p0_09_v13_d07_scope.py \
  app/tests/integration/test_p0_09_v13_d07_doc.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_08_c05.py \
  app/tests/integration/test_p0_08_acceptance.py \
  app/tests/integration/test_p0_07_v13_d05.py \
  app/tests/integration/test_p0_07_v13_d05_timeline.py \
  app/tests/integration/test_p0_07_acceptance.py \
  app/tests/integration/test_p103_t02_legacy_baseline.py \
  app/tests/integration/test_p103_t04_execution_link.py \
  app/tests/integration/test_session_guard_api.py
→ 170 passed in 294.72s    # exit 0
```

| 套件 | 覆盖的验收项 |
|---|---|
| `test_p0_09_t01_asset_key_gate.py` | J01 / J03（同名异 owner、多步快照） |
| `test_p0_09_t02_visible_history.py` | J02 / J04（四入口一致） |
| `test_p0_09_t03_public_example.py` | J06 / J07 |
| `test_p103_dependency_contract.py` | J03 / J08（指纹与逐步依赖） |
| `test_p0_09_batch1_recheck.py` | X01 / X02（复制可见性与原子性） |
| `test_p0_08_c05.py` | J04 / J08（二次授权、恢复授权） |
| `test_p0_07_v13_d05.py` + `_timeline.py` | J05 / X02（撤权窗口与传播时延） |
| `test_p103_t02_legacy_baseline.py` | J08 / X03（副本继承执行时快照） |
| `test_session_guard_api.py` | J07（归属守卫矩阵） |

## 6. 未执行 / 待验

| 项 | 原因 | 复跑条件 / 命令 |
|---|---|---|
| **D07.04 同版三轮** | 三轮正在 GitHub CI 上跑（候选 SHA `29e189eb`，push run `50034312600`，产物目录 `/tmp/three_rounds_g1`）。**三轮期间 main 冻结** ⇒ 本包不 push / 不开 PR / 不合并，且**不自行触发远程复跑**（无远程触发权，且会干扰正在跑的三轮） | 见 §D07.04 |
| 生产调度身份 / 资产歧义核对 | 纪律禁止在生产执行写操作；只读核对需运维在生产执行 | `prod-pending.csv` 行 1–2 的只读命令 |
| 生产凭据吊销 | 动作在 provider 后台（外部系统），本包无远程操作权限 | `prod-pending.csv` 行 3 |
| 生产灰度 / 多副本观测 | 未部署生产 | `prod-pending.csv` 行 4 |
| J07 治理角色落地 | T05 已决策，实施不在本包范围 | `g1-checklist.md` §待决 1 |
| J08「缺依赖一律隔离」口径 | D06 明示不签，交 G1/签署人裁决 | `g1-checklist.md` §待决 2 |
| J04 混合依赖部分展示 | 需扩响应契约（扩大正文读取），不在验收包范围 | `g1-checklist.md` §待决 3 |
| 覆盖率 | 本包为**验收包**（零生产代码改动），不新增生产分支 ⇒ 覆盖率不变；门禁由 CI 分片给出（`Harness/rules/测试规范.md`「执行体不自己跑全量覆盖率」） | CI |

## D07.04 —— 同版三轮（**待跑**，本轮不执行）

### 7.1 冻结候选与运行标识

| 项 | 值 |
|---|---|
| 冻结候选 SHA | `29e189eb`（`feat(p0-06): B03 · V1.3 CI 性能专项`） |
| push run | `50034312600` |
| 三轮产物目录 | `/tmp/three_rounds_g1` |
| 三轮 = 同一 run 的三次 attempt | `scripts/three_round_regression.sh` 的 `ROUNDS=3` 循环（attempt 1 = 原始 push，2/3 = `gh run rerun`） |
| 本包提交 | `dc6d6176`（**未 push** ⇒ 不在候选 SHA 内 ⇒ 本包用例尚未进过 CI 三轮） |

### 7.2 本轮**为什么不做**

1. 三轮**正在跑**（产物目录 `/tmp/three_rounds_g1`）⇒ 重复触发会干扰正在跑的 run。
2. **无远程触发权**（且纪律明确「不要自己触发 CI 复跑」）。
3. 三轮期间 **main 冻结** ⇒ 本包若合并会改变候选 SHA ⇒ **使三轮证据作废**。
4. 任务书 §6：「**未执行不生成冒充实测的空报表**」⇒ 本节只写「待跑 + 复跑命令 + 缺口登记」。

### 7.3 产物到手后的执行步骤（5 步）

```bash
# ── 步骤 1：确认产物完整（三轮 = attempt 1/2/3）───────────────────────────
ls -la /tmp/three_rounds_g1
#   期望：attempt1.json / attempt2.json / attempt3.json
#        attempt{1,2,3}_jobs.json / attempt{1,2,3}_fails.txt
#        （三_round_regression.sh 同时写 round{1,2,3}.* 兼容副本）

# ── 步骤 2：三轮门禁裁决（B03 的口径：候选 SHA 一致 + attempt 递增 +
#            9 作业 9/9 success + 核心失败数 0 + 静默丢失 0）──────────────
python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run 50034312600 \
  | tee /tmp/three_rounds_g1/core_check.txt
echo "exit=$?"        # 0 = 核心集合齐全；1 = 有失败；2 = 取不到证据（fail-closed）

# ── 步骤 3：三轮独立核对（失败集合对差，逐轮）────────────────────────────
for N in 1 2 3; do
  python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run 50034312600 \
    > /tmp/three_rounds_g1/round${N}_core_check.txt
  echo "round${N} exit=$?"
done
#   判据（B03 verification.md §「判定口径表」）：
#     · 三轮 headSha 与 29e189eb **逐字节一致**
#     · attempt 严格递增 1 < 2 < 3
#     · 9 个作业每轮 9/9 success
#     · 核心失败数 0；静默丢失 0
#     · 完成标记 *_SHARD_DONE shard=N status ∈ {0,1}
#       （status ∉ {0,1} ⇒ 该轮没跑完 ⇒ 失败集合不可信 ⇒ 不可参与对差）

# ── 步骤 4：耗时汇总（CI 性能专项的产物）────────────────────────────────
python3 scripts/ci/summarize_integration.py --out /tmp/three_rounds_g1/perf-report \
  /tmp/three_rounds_g1
#   产出：file-times.csv / slow-tests.csv / shards.csv / findings.md（脚本恒 exit 0）

# ── 步骤 5：把结果写回本包 verification.md 与 J01-J08.csv 的 V13-02 行 ──
#   · 三轮结论 + 门禁裁决 + 恢复数据
#   · 与 D07.01–D07.03 的代码/场景结论合并 ⇒ 给出「代码 / 场景 / 生产」三项结论
```

### 7.4 缺口登记（D07.04 当前**不可**给的结论）

| 缺口 | 现状 | 谁来补 |
|---|---|---|
| 同版三轮是否 9/9 全绿 | **未知**（未执行） | B03（产物到手后按 §7.3 步骤 2–3 出证） |
| 独立门禁裁决结论（`merge-gate / failure-set-diff`） | **未知** | B03 |
| 迁移恢复数据（`restore-check.csv` 57 项 + 4 条负例） | V1.3 包内已验（`Harness/changes/2026-12-16-v13-b03-p0-06/restore-check.csv`，57 项全 PASS；4 条负例 NC-1..NC-4 均判红）；**同版候选**下的复跑待 B03 | B03 |
| 本包 7 条新用例在 CI 三轮中的表现 | **未知**（本包提交 `dc6d6176` **未 push** ⇒ 不在候选 SHA 内） | 负责人决定是否把本包合入下一轮候选并重跑 |
| 生产四项 | **全部 unknown**（`prod-pending.csv`） | 运维 / 用户 / 发布负责人 |

### 7.5 若本包提交要进下一轮候选

1. 负责人评审并合入 `dc6d6176`（含 2 个新 `test_*.py`）。
2. ⚠️ **新增 `test_*.py` 会使 `integration/` 的「下标 mod 4」分片轮转一位**
   ⇒ 必须复核同分片邻居的顺序依赖（Milvus `qa_ci` 惰性创建 / Neo4j teardown-only
   清图，见 `Harness/rules/测试规范.md`「目录分片稳定性」）。
3. 冻结**新**候选 SHA ⇒ **重跑三轮**（旧的三轮证据不适用于新 SHA）。
4. 建议把 `test_p0_09_v13_d07_scope.py` / `test_p0_09_v13_d07_doc.py` 纳入
   `.github/ci-core-test-set.json` 的 `coreIntegrationTests`（该文件**仅 P0-06 维护**，
   本包**未修改** ⇒ 交 B03）。


## D07.04 实际结果（2026-12-17 22:21 三轮收官后补录）

### 同版三轮（候选 `29e189eb` / run `50034312600` / 同一 run 的三次 attempt）

| 轮 | attempt | 结论 | 失败用例 | 产物 |
|---|---|---|---:|---|
| 1 | 1 | **success** | **0** | `/tmp/three_rounds_g1/round1.json` / `round1_fails.txt` / `round1_jobs.json` |
| 2 | 2 | **success** | **0** | `round2.*` |
| 3 | 3 | **success** | **0** | `round3.*` |

- 三轮 headSha 均为 `29e189eb`（逐字节一致，符合「同一候选 SHA 连续三轮」）；
- attempt 严格递增 1 < 2 < 3（驱动脚本日志：`[19:56:01] 第 1 轮…0 条` / `[21:08:48] 第 2 轮…0 条` / `[22:21:42] 第 3 轮…0 条`，exit 0）；
- **失败集合三轮完全一致（全空）** ⇒ 「同版三轮、核心失败 0 且无静默丢失」（P0-06.V13-01）达标。

### 核心检查独立核对（D07.04 步骤 3）

`python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run 50034312600`
⇒ **结果：OK**（51 个核心集成套件 0 缺失；9 个作业全部 success，退出码 0）。

### 独立门禁结论（单列披露，不与 9 作业全绿混同）

轮 2 的 job 表含 `merge-gate / failure-set-diff = failure`：main push run **没有 PR 语境**，
闸门按自身口径判「不可比/不可合并」属**预期行为**；它**不计入 pytest 失败集合**
（三轮 fails 全 0）。⇒ 「CI 总结成功不代替独立检查」（P0-06.V13-02 / D07.V13-02）的
两个结论**并存、互不代签**，与 B03.01 的先例一致。

### 三轮耗时与偏斜（T03 归因输入，附给 B03）

| 轮 | integration 均值 | 最慢片 | 偏斜率 |
|---|---:|---|---:|
| 1 | 48.2 分 | shard 0（56 分） | +16.1% |
| 2 | 44.0 分 | **shard 1（70 分）** | **+59.1%** |
| 3 | 47.2 分 | **shard 1（70 分）** | **+48.1%** |

shard 1 连续两轮垫底 70 分（轮 1 仅 44 分）⇒ **结构性偏重 + 随机竞争波动并存**；
T05 历史加权分片按任务书走「先离线模拟 → 独立诊断任务验证 → 单独评审」，**本包不切**。

### G1 最终判定（三项分别下结论）

| 维度 | 判定 | 依据 |
|---|---|---|
| **代码** | **PASS** | 14 个包全部合入候选 `29e189eb`；三轮全绿、失败集合一致；51 核心套件独立核对 OK |
| **场景** | **PASS（含 3 项待决登记）** | J01–J08 + X01–X03 全部绑定自动化节点（本包 7 条新取证 + 上游包交接物）；J07/J08/J04 的口径差异已登记责任与限制，**不阻塞签署讨论** |
| **生产** | **UNKNOWN（不放行）** | 生产四项全部 unknown（`prod-pending.csv`，不写 0）：调度身份、资产歧义、凭据轮换（SECRET_KEY 禁轮换；provider 旧 key 待吊销）、多副本灰度；D05 传播时延仅同机双进程实测 |
