# Q4-B04 · verification（联合候选锁定与三轮 CI）

日期：2026-12-31 ｜ 分支 `feat/q4-b04-candidate-lock` ｜ 基点/候选 `e3255fdb880e106651b32f470e050e16d93bdef5`
环境：worktree `.worktrees/q4-b04`；共享只读库 5433 `qa_metadata`（只 SELECT）；隔离库 5434 `qa_metadata_test_q4b04`；
共享栈容器（8000/5173/5433/7687/19530 等）。
证据：本文件 + `K清单.md` + `artifacts/`。

> 纪律：未改产品代码、未改 CI/基线文件、未写 5433、未推 main、未构建镜像、未代签。

## 1　命令与退出码总览

| # | 命令（节选） | 期望 | 实际 / 退出码 |
|---|---|---|---|
| 1 | `git status --short`；`git rev-parse HEAD origin/main`；`git log -1 --format='%H %ci'` | 干净；三者同为 e3255fdb | 干净；一致；`2026-12-31 20:15:50 +0800`（exit 0） |
| 2 | `gh pr list --state open --json number` | 无在途 PR | `[]`（exit 0） |
| 3 | `gh api repos/sunql/QA/commits/main --jq .sha` | = e3255fdb | 一致（exit 0） |
| 4 | `shasum -a 256 backend/uv.lock frontend/package-lock.json` | 取指纹 | `800dac33…` / `3b46d309…`（exit 0） |
| 5 | `docker ps --format ...`；`docker image inspect qa-system-backend:latest qa-system-frontend:latest` | 记录运行镜像 | 后端 `9e55e022a071` (09:05) / 前端 `da2a4f9626e0` (12-30 14:09)（exit 0） |
| 6 | 5433/5434 `SELECT version_num FROM alembic_version` | 0235 | 均 `0235`（exit 0） |
| 7 | 5433 菜单/数据/模型/角色 `SELECT`（见 `K清单.md` §5–§7） | 记录快照 | 见 §4（exit 0） |
| 8 | `nohup bash scripts/three_round_regression.sh 52962902434 /tmp/b04-three-rounds &` | 3 轮 attempt 记录 | **完成**：attempt 1/2/3 均 recorded（`artifacts/three-round-driver.log`） |
| 9 | 本地复算 integration 分片（`find … -print0 \| sort -z`，下标 mod 4） | 与 CI 日志一致 | 0/1/2/3 = **144/144/144/143**，与 CI 日志「Shard 0: 144 test files」一致（exit 0） |
| 10 | `gh run view {52972768272,52991627298,53001280641} --log` 取门禁退出码 | exit 码 + core 0 | 轮 1 `tool_exit_code=5`；轮 2/3 `tool_exit_code=3`（STALE_RUN）；三轮 `core_check_exit_code=0`（exit 0） |
| 11 | `git diff --name-only 79c0e598..e3255fdb -- backend/alembic .github scripts docker` | 空 | 空（exit 0） |
| 12 | 10 个 G1 测试文件存在性检查 | 全部存在 | 10/10 OK（exit 0） |

## 2　三轮完整 CI（同一 run `52962902434`、同一 SHA `e3255fdb` 的三次 attempt）

### 2.1 三轮总表（**待轮 2/3 回填后为最终版**）

| 轮 | attempt | run id | headSha | 状态 | CI 结论（9 job） | 失败用例数 | 失败用例（pytest） | 分片结果 | 取消/异 SHA | 计入 |
|---|---:|---|---|---|---|---:|---|---|---|---|
| 1 | 1 | 52962902434 | `e3255fdb…` | completed | **success（9/9）** | **0** | — | 0:144 / 1:144 / 2:144 / 3:143 文件；各 job success | 否 / 否 | ✅ |
| 2 | 2 | 52962902434 | `e3255fdb…` | completed | **failure（8/9）** | **1** | `test_v15_int02_draft.py::test_关联区间重叠被拒绝`（ERROR at setup：TRUNCATE lock timeout） | 8 job success；integration shard 2 failure（1597 passed/22 skipped/1 error） | 否 / 否 | ✅（计入，含 1 失败） |
| 3 | 3 | 52962902434 | `e3255fdb…` | completed | **success（9/9）** | **0** | — | 9 job success；integration shard 0 于 16:39Z 完成 | 否 / 否 | ✅ |

> ⚠️ **「三次完整 CI」与「门禁」分列**：上表只统计 CI 的 9 个 job（Frontend typecheck + unit×4 + integration×4）。
> `merge-gate / failure-set-diff` 单列于 §2.4，其 `failure` **不**计入 pytest 失败集合。

### 2.2 轮 1（attempt 1）逐 job 结果（完整体 `artifacts/attempt1_jobs.json`）

| job | 结论 | 开始 (UTC) | 结束 (UTC) | 用时 |
|---|---|---|---|---:|
| Frontend / typecheck + coverage | success | 12:16:18 | 12:33:54 | 17.6m |
| Backend / unit shard 0 | success | 12:16:01 | 12:42:33 | 26.5m |
| Backend / unit shard 1 | success | 12:16:01 | 12:39:34 | 23.6m |
| Backend / unit shard 2 | success | 12:16:00 | 12:42:50 | 26.8m |
| Backend / unit shard 3 | success | 12:16:01 | 12:45:25 | 29.4m |
| Backend / integration shard 0 | success | 12:16:01 | 13:15:25 | 59.4m |
| Backend / integration shard 1 | success | 12:16:16 | 12:54:15 | 38.0m |
| Backend / integration shard 2 | success | 12:16:01 | 13:25:41 | 69.7m |
| Backend / integration shard 3 | success | 12:16:01 | 13:07:57 | 51.9m |
| merge-gate / failure-set-diff | failure（**门禁，单列**） | 13:26:42 | 13:26:42 | — |

- run 元数据：`artifacts/attempt1_meta.json`（`run_attempt=1, conclusion=success, head_sha=e3255fdb…`）
- 失败用例：`artifacts/attempt1_fails.txt` **0 条**（`gh run view --log-failed` 无 `FAILED ` 行）
- integration shard 0 尾巴：`1371 passed, 9 skipped, 43 warnings in 3370.29s (0:56:10)`

### 2.3 失败归因 / 取消与异 SHA 检查

| 轮 | 取消？ | headSha 一致？ | 失败归因 |
|---|---|---|---|
| 1 | 否（`conclusion=success`） | 是（`e3255fdb…`） | 无失败 |
| 2 | 否（completed；conclusion=failure） | 是（`e3255fdb…`） | 1 条：`test_v15_int02_draft.py::test_关联区间重叠被拒绝` setup TRUNCATE lock timeout（环境/夹具，非代码回归，见 §2.7） |
| 3 | 否（`conclusion=success`） | 是（`e3255fdb…`） | 无失败 |

> 规则：任一轮若 `cancelled` / 超时被取消 / headSha ≠ `e3255fdb` ⇒ 该轮**不计**，须补跑至有效轮数 = 3。
> 候选期间未推 main（避免 cancel-in-progress 清掉正在跑的 attempt）。

### 2.4 独立门禁（**单列**）：exit 5（NEEDS_REVIEW）+ 六项人工确认材料

- 门禁 run：**`52972768272`**（workflow `merge-gate`，event=workflow_run，head=e3255fdb）；job `failure-set-diff`；
  check-run **`164012987953`**（`merge-gate / failure-set-diff`，conclusion=failure）。
- 日志退出码（`artifacts/gate-run-52972768272-exit.txt`）：
  `judged_kind=main push`、`tool_exit_code=5`、`core_check_exit_code=0`、
  `gate_title=退出码 5（净丢失失败用例非空）⇒ 须人工确认不是把失败藏起来了`。
- 闸门报告原文（`artifacts/gate-check-164012987953.json`）：

```
结论：不可合并（NEEDS_REVIEW）
基线 run 52953640421（head c014d8bb…）：失败 2 条
PR    run 52962902434（head e3255fdb…）：失败 0 条
净新增 0 条 / 净丢失 2 条
原因：净丢失失败用例 2 条 ⇒ 须人工确认不是「把失败藏起来了」
⚠️ 净丢失失败用例：
  app/tests/integration/test_ontology_api.py::testSyncMissingEmbeddings
  app/tests/integration/test_ontology_api.py::testSyncMissingEmbeddingsWithClassAndPropertySameId
核心测试集合检查（run 52962902434）：核心 job 全 success；核心集成套件：声明 51 个文件；结果：OK
```

**人工确认材料（回应 exit 5；最终裁决属主控/D09，本包不代签）**：

| 质疑 | 证据 | 结论 |
|---|---|---|
| 基线那条红是真的吗？ | 基线 run `52953640421`（head `c014d8bb`）integration shard 0 job `163949244486`：`FAILED app/tests/integration/test_ontology_api.py::testSyncMissingEmbeddings - MilvusException: … database not found[database=qa_ci]`；同名第二用例同样红；`2 failed, 1369 passed, 9 skipped` | 红是真的 |
| 修复后同一用例通过了吗？ | run `52962902434` attempt 1 shard 0 `1371 passed, 9 skipped`；全轮 0 FAILED | 绿是真的 |
| 用例被删/藏了吗？ | `git show e3255fdb --stat`：**仅** `test_ontology_api.py +19 行`（新增 module 级 `ensureMilvusTestDatabase` autouse 夹具）；两测试函数仍在（`:1524` `testSyncMissingEmbeddings`、`:1604` `testSyncMissingEmbeddingsWithClassAndPropertySameId`） | 未删未藏 |
| 用例总数/跳过数变了吗？ | 基线 shard 0：2 failed + 1369 passed + 9 skipped = **1380**；修复后：1371 passed + 9 skipped = **1380**；skipped 恒 **9** | 无新增 skip、无减用例 |
| 分片归属变了吗？ | 本地按 CI 口径复算 `find app/tests/integration -name 'test_*.py' \| sort` 后下标 mod 4：`test_ontology_api.py` idx **320** ⇒ **shard 0**；四片文件数 144/144/144/143 与 CI 日志 `Shard 0: 144 test files` 一致 | 分片归属一致 |
| 采集面 / 核心集合被缩了吗？ | `.github/ci-core-test-set.json` 与 `.github/workflows/` 在 `c014d8bb..e3255fdb` 零改动；闸门报告「核心集成套件 51 文件 结果：OK」 | 未缩 |

⇒ exit 5 的「净丢失 2 条」= 分片漂移假红被 `e3255fdb` 的夹具修好（此前 shard 3 通过，A03 新增文件使下标漂到 shard 0 ⇒ 撞 `qa_ci` 惰性建库）。
**不是藏失败**；**放行裁决不代签**。

### 2.5 分片复算（本地，与 CI 对照）

| 分片 | 本地复算文件数 | CI 日志 `Shard N: X test files`（shard 0 已核） |
|---|---:|---|
| 0 | 144 | 144（一致） |
| 1 | 144 | 未逐字核对（CI 日志可查；本地复算=144） |
| 2 | 144 | 同上 |
| 3 | 143 | 未逐字核对（CI 日志可查；本地复算=143） |

> `test_ontology_api.py` 在 shard 0（idx 320）；A03 新增 `test_l4_failure_path_metering.py` 使原 idx 319 → 320（原 shard 3 → shard 0）。

### 2.6 本地复测（轮 1 补充证据，非替代 CI）

```bash
cd <worktree>/backend && set -a && . ./.env && set +a && \
  TEST_DATABASE_URL="$DATABASE_URL" TEST_NEO4J_URI="bolt://localhost:7688" \
  MILVUS_TEST_DB_NAME="qa_q4b04" \
  .venv/bin/python -m pytest app/tests/integration/test_ontology_api.py \
  -k "testSyncMissingEmbeddings" -q -p no:randomly
```

结果：**2 passed, 54 deselected, 1 warning in 8.96s**（exit 0，隔离库 `qa_metadata_test_q4b04@5434`）。
⇒ 夹具在本地隔离库同样成立（`ensureMilvusTestDatabase` 自建 `qa_q4b04` Milvus 库）；未写共享库。

### 2.7 轮 2（attempt 2）失败归因

| 项 | 内容 |
|---|---|
| run / attempt / headSha | `52962902434` / attempt 2 / `e3255fdb…`（同 SHA、未取消 ⇒ **计入**） |
| 结论 | CI **failure**（9 个 job 中 8 success、1 failure）；`artifacts/attempt2*.json` |
| 失败 job | **Backend / integration shard 2**（job `164042838179`，14:29:04Z→15:34:27Z） |
| 失败用例 | `app/tests/integration/test_v15_int02_draft.py::test_关联区间重叠被拒绝` |
| 失败形态 | **ERROR at setup**（非断言失败）：conftest 的 `TRUNCATE TABLE public.* ... RESTART IDENTITY CASCADE` 被 `asyncpg.exceptions.LockNotAvailableError: canceling statement due to lock timeout` 中断（`TRUNCATE` 等锁超时） |
| 分片汇总 | `1597 passed, 22 skipped, 4 warnings, 1 error in 3708.17s (1:01:48)` |
| 服务端日志 | 同一 shard 容器 PG 日志：`15:24:02.755 UTC [4866] ERROR: canceling statement due to lock timeout` + 同一 `TRUNCATE ...`；同期多次 `skipping analyze ... lock not available` |
| 归因 | **环境/夹具锁超时**（整套测试每例 TRUNCATE 全表 + 长事务持锁 ⇒ 偶发等锁超时；B02 缺口 #21 已登记同库并发/锁干扰同族）。**非产品代码回归**：`test_v15_int02_draft.py` 不在 `e3255fdb` 改动集（该提交仅 +19 行 `test_ontology_api.py` 夹具）；同一分片在轮 1 为 success |
| 处理 | 如实计入轮 2（失败 1 条）；**不**伪造重跑或把失败改写成通过；待轮 3 对照（若轮 3 同片通过 ⇒ 进一步支持偶发环境归因）；最终判定交主控/D09 |

**轮 2 的门禁（单列）**：attempt 2 完成后触发的门禁 run **`52991627298`** → `tool_exit_code=3`、
`core_check_exit_code=0`、`gate_title=退出码 3（运行错误 / PR run 已过期 / 基线不可信）⇒ 须重跑或换基线后再对差`；
该门禁 check 的 head_sha = `650bd484`（= 运行时 main tip，**已 ≠ run head**）。
⇒ 这是门禁工具侧「运行错误/基线不可信」的退出码，**不是**三次 CI 结论；本包不据此改写 CI 失败集合。

### 2.8 运行中 main 前进（2026-12-31 23:12–23:17 +0800）

- main tip 由 `e3255fdb` 前进到 `650bd484`（经 `199bae59`）：两提交均为 **docs-only**（2 个 `Harness/changes/2026-12-31-q4-authz-decisions/` 文件）+ `[skip ci]`，
  **未触发新 CI run、未取消 attempt 2/3**（run `52962902434` 的 headSha 仍为 `e3255fdb`）。
- `git diff --name-only e3255fdb..origin/main` ⇒ 仅上述 2 个 docs 文件；**代码/迁移/CI 逐字未变**。
- 5433 数据在 15:17Z 被写入（D-01/D-02/D-14）⇒ `K清单.md` §13 已重取快照（roles 7 / users 23 / grants 60）。
- 处置：本包不改 K 候选代码 SHA（三轮 run head = `e3255fdb`）；是否重锁/重跑交主控与发布负责人裁定（见 `K清单.md` §13）。

### 2.9 三轮结论（同一 run `52962902434` 三次 attempt；headSha 恒 `e3255fdb`）

| 轮 | attempt | 末态 | CI 9 job | 失败用例 | 是否计入 | 门禁（单列） |
|---|---:|---|---|---:|---|---|
| 1 | 1 | completed | 9/9 success | 0 | ✅ | run `52972768272` → exit 5（净丢失 2；§2.4） |
| 2 | 2 | completed | 8/9（shard 2 failure） | 1（setup lock timeout） | ✅ | run `52991627298` → exit 3（STALE_RUN） |
| 3 | 3 | completed | 9/9 success | 0 | ✅ | run `53001280641` → exit 3（STALE_RUN） |

- **三轮均同 SHA（`e3255fdb`）、均 completed、均未取消** ⇒ 三轮全部有效计入，无需补跑凑数。
- **CI 结论**：2 轮 success（轮 1/3）+ 1 轮 failure（轮 2，1 条 setup 环境锁超时，非产品代码回归，见 §2.7）；
  三次 CI 的失败用例集合 = 轮 1 ∅、轮 2 `{test_v15_int02_draft.py::test_关联区间重叠被拒绝}`、轮 3 ∅。
- **独立门禁（单列，不与 CI 失败集合混算）**：
  - 轮 1 门禁（`52972768272`，main 前进前）：**exit 5**（NEEDS_REVIEW，净丢失 2 条）——人工确认材料见 §2.4。
  - 轮 2/3 门禁（`52991627298` / `53001280641`）：**exit 3（STALE_RUN：run head `e3255fdb` ≠ 分支当前 head `650bd484`）**。
    根因：main 在轮 2 运行中被 docs-only push 前进到 `650bd484`（+`[skip ci]`）；`backend/app/utils/ci_head.py:52` 的
    `resolveHeadFreshness` 以「run 的 head == 分支当前 head」判新鲜度 ⇒ 判为过期并拦下（exit 3）。
    这是**门禁工具的设计行为**，不是 CI 失败；`core_check_exit_code=0` 三轮均为 0。
  - ⇒ 三道门禁**均未签发「可合并」**：轮 1 待人工确认（exit 5），轮 2/3 因 main 前进而过期（exit 3）。
    **最终放行裁决属主控/D09，本包不代签。**

## 3　G1 原 11 项检查（引用 + 分工，不重跑、不代签）

### 3.1 11 原编号四态（沿用 V1.5.2 INT-07 `G1.md`，`31f910ee`）

| 编号 | 场景 | 技术结果 | 四态 | 未决/阻塞 |
|---|---|---|---|---|
| J01 | 同名异 owner 资产键隔离 | PASS | 通过 | — |
| J02 | 部分撤权四入口一致 | PASS | 通过 | — |
| J03 | 范围收窄（单步+多步） | PASS | 通过 | — |
| **J04** | 制度文档失权 | PASS（两条路径分别验证） | **待验** | J04 策略裁决未完成（业务+安全） |
| J05 | 导出生成与交付之间撤权 | PASS | 通过 | — |
| J06 | 公共示例读写+复制回滚+并发 | PASS | 通过 | — |
| **J07** | 无主/混合/管理员/治理 | PARTIAL | **待验** | 「经授权治理人员」角色不存在 |
| **J08** | 旧消息缺依赖/恢复授权/存量无依赖 | PARTIAL | **待验** | 存量无依赖历史口径未决 |
| X01 | 复制登记故障注入与并发 | PASS | 通过 | — |
| X02 | 构建 PDF 后撤权再交付 | PASS | 通过 | — |
| X03 | 副本生成后再撤权（三面） | PASS | 通过 | — |

计数：**通过 8 / 阻断 0 / 待验 3（J04/J07/J08）/ 经批准不适用 0**（四态分列，不合并）。
来源：`Harness/changes/2026-12-27-v152-int-07/G1.md` §1。本包**不重跑**（非 11 项主责；旧证据 + 候选树文件仍在见 §3.2）。

### 3.2 候选树 `e3255fdb` 测试文件存在性核对（10/10）

`test_p0_09_t01_asset_key_gate.py` · `test_p0_09_t02_visible_history.py` · `test_p0_09_v13_d07_scope.py` ·
`test_p0_09_v13_d07_doc.py` · `test_p0_09_batch1_recheck.py` · `test_p0_09_t03_public_example.py` ·
`test_p0_07_v13_d05.py` · `test_v14_d06_history_ownership.py` · `test_p103_dependency_contract.py` ·
`test_session_guard_api.py` —— 全部存在（exit 0）。

### 3.3 分工交对应责任包（避免等后置验收才锁 K）

| 项 | 交谁 | 交什么 |
|---|---|---|
| **J04** | **D01**（授权/签认） + **D08**（汇总） | J04 策略裁决（整条隔离 vs 保留授权事实+重算），裁决人=采购业务负责人+安全/权限负责人 |
| **J07** | **D01**（B03-ROLE） + **D07**（J07/J08 安全验收） | 治理角色码缺失；角色落库后补角色矩阵用例 |
| **J08** | **D07** + **D01** | 存量无依赖历史口径（消息侧 / Agent 运行侧）待裁决后再跑 |
| **恢复** | **B07**（+**B08** 预检） | 恢复对账/窗口/快照/回滚；恢复窗口授权=发布负责人+运维 |
| **权限** | **B03**（授权矩阵/策略） + **B06**（三库权限零泄漏） + **D06**（三端撤权/回退） | 越权零泄漏、撤权、权限边界 |
| **性能** | **B07**（正式）+ **B08**（资源预检） | 12 组实测与 p95 口径 |
| 11 项整体复核 | **D08** | G1 最终复核与联合验收 |

## 4　K 可复现性与签发核对

- **可复现性**：`K清单.md` §11 的命令逐条可跑（见 §1 命令表退出码均为 0）；所有取值来自
  真实 git / docker inspect / SQL（5433 只读）。
- **签发判定**：**K 未签发** —— 缺 **G-K1**（e3255fdb 对应冻结候选镜像 + digest）与
  **G-K2**（依赖锁指纹与冻结镜像的绑定）；责任方 = **发布负责人**。
  共享栈镜像对照证据：后端 `9e55e022a071` 建于 12-31 09:05（树 ≈ `d9d1ffcd`）、
  前端 `da2a4f9626e0` 建于 12-30 14:09 ⇒ 均**早于**候选改动（A01 `7d521874` 18:03、W1 `430080a7` 18:38、
  C03 `6c2c2dd0` 19:00、`e3255fdb` 20:15）。
- **技术 vs 授权分列**：授权类缺口（模型未获准、角色身份、三库 0/3、性能资源/恢复窗口、名册签核等）
  见 `K清单.md` §9，不参与技术签发判定，但**阻断下游正式实测/业务签认**。
- **不代签**：本包未在 K 上签署「已锁定/可开跑」。

## 5　变更影响（交 D08）

| 维度 | 值 | 证据 |
|---|---|---|
| 候选相对 `79c0e598`（#403）总变更 | 454 文件（+140,011 / -409） | `git diff --stat 79c0e598..e3255fdb` |
| 非文档/证据文件 | **25**（后端 9 + 前端 16） | `git diff --name-only … \| grep -vE '^(Harness|docs)/'` |
| 后端生产代码改动 | **1 处**：`app/services/agent_runtime_service.py`（A03 失败轮 Token 计量补记） | A03 summary §3；`git diff` |
| 后端脚本 | 5 个 `backend/scripts/eval/fusion/*`（A01 量纲/计分） | 同上 |
| 后端测试 | `test_ontology_api.py`（+19 夹具）、`test_l4_failure_path_metering.py`（新）、`test_q4_a01_unit_convention.py`（新） | `git show e3255fdb --stat` |
| 前端 | 16 文件：C02（表单/工作台/共享样式/批次机制）、C03（应用目录/首页/帮助/批次 v33） | `git diff --name-only d9d1ffcd..e3255fdb -- frontend/` |
| 迁移 | **零改动**（仍 0235） | `git diff --name-only 79c0e598..e3255fdb -- backend/alembic` 空 |
| CI/门禁/脚本/docker | **零改动** | `git diff --name-only … -- .github scripts docker` 空 |
| 文档/证据 | 389 `Harness/changes` + 40 `docs/nav` 文件 | 同上统计 |
| **对下游** | B06：模型未获准、三库 0/3、名册未签；B07：资源/恢复窗口缺；D05：身份/模型/规则未批；D08：K 未签发 + 业务签认汇总；D09：菜单存量口径 51/20/14 + DEF-Q4D02-01 | `K清单.md` §9 |
| 重锁条件 | 任何晚于 `e3255fdb` 的新提交 / UI 全站迁移（U1–U4）纳入候选 ⇒ **K 重锁并重跑同 SHA 三轮** | 任务书 §5；00 总控 |

## 6　按 05「每包提交记录」

| 任务/条款 | 实际 SHA 与镜像 | 角色/数据/规则版本 | 命令、输入及预期 | 实际与退出码 | 证据链接 | 结论、责任人及复验条件 |
|---|---|---|---|---|---|---|
| §2.1 K 清单 | `e3255fdb`；共享栈镜像 `9e55e022a071`/`da2a4f9626e0`（**旧，非候选**） | 5433 存量（alembic 0235）；admin 视角只读 | §1 #1–#7 | 见 `K清单.md` 全表 | `K清单.md` | **K 未签发**（G-K1/G-K2，发布负责人）；补齐 G-K1/G-K2 后复验 |
| §2.2 同 SHA 三轮 CI | run `52962902434` attempt 1/2/3（head `e3255fdb…`） | CI 环境 | `scripts/three_round_regression.sh` | 轮 1 success 9/9（失败 0）；轮 2 failure 8/9（失败 1，setup lock timeout）；轮 3 success 9/9（失败 0） | §2.1、§2.9、`artifacts/` | **三轮齐**（同 SHA、未取消、均计入）；轮 2 失败归因已记；判定与放行不代签 |
| §2.2 门禁（单列） | 轮 1 run `52972768272` exit 5；轮 2 run `52991627298` exit 3；轮 3 run `53001280641` exit 3 | 同 SHA（run head） | `gh run view --log` | core_check 均 0；exit 3 = STALE_RUN（main 前进到 650bd484） | §2.4/§2.9、`artifacts/gate-*` | 单列；人工裁决（主控/D09） |
| §2.2 独立门禁 | 门禁 run `52972768272` / check `164012987953` | 同 SHA | `gh run view 52972768272 --log` | **exit 5**；core_check_exit_code=0 | §2.4、`artifacts/gate-*` | **单列**；人工裁决（主控/D09），本包不代签 |
| §2.3 G1 原 11 项 | 引用 `31f910ee` G1.md；候选树文件 10/10 在 | — | §3.1–§3.3 | 文件检查 exit 0 | §3、`G1.md` | 8 通过 / 3 待验（J04/J07/J08）；已分工 D01/D07/B07/B03/B06/D06/D08 |
| §3.1 K 可复现性 | `e3255fdb` | 见上 | §1 #1–#12 | 全部 exit 0 | `K清单.md` §11 | 可复现；缺技术必需项不得签发（G-K1/G-K2） |
| §3.2 分列与不计 | — | — | §2.1 / §2.4 | CI 与门禁分列；轮 1 未取消/同 SHA | §2 | PASS（轮 2/3 待补） |
| §4 变更影响交 D08 | `e3255fdb` vs `79c0e598` | — | `git diff` | §5 | §5 | 已出 |
| 回退 | 无产品改动 | — | `git revert` / 删目录 | — | `rollback.md` | 仅文档，可回退 |

## 7　缺口 / 待验

| # | 内容 | 责任 | 状态 |
|---|---|---|---|
| 1 | **K 未签发**：缺冻结候选镜像+digest（G-K1）与依赖锁绑定（G-K2） | 发布负责人 | 待验 |
| 2 | 模型 4 active 未获准登记（无字段/无表；`MiniMax-M3` 不在受控白名单） | 环境方 + A 线 | 待验 |
| 3 | 五类业务签核角色无平台身份（roles 仅 admin/user；l3_acl=0；business_rule_set=0） | 平台管理员/安全负责人 + 业务负责人 | 待验 |
| 4 | 三库已获准 0/3 | DBA + 发布负责人 | 待验 |
| 5 | 四组性能资源/恢复窗口/冻结镜像指纹缺失 | 环境方 + 发布负责人/运维 | 待验 |
| 6 | 500 题 0/500（缺 200）、300 题 unknown、40 题 0/40 | 五类签核角色 + A04/A5 | 待验 |
| 7 | CI 基线 `baseline.csv` 陈旧 ⇒ 第十八次重算待做 | 基线包（批次末） | 待验 |
| 8 | `verify_nav_baseline.py` exit 1（DEF-Q4D02-01） | Q4-D10 / NAV-01 | 待验 |
| 9 | 5433 的 10 对象 `publishStatus` 全「未知」（B03-6） | 数据治理 | 待验 |
| 10 | 编排链路零处受控数据模型授权闸门（A03 高危） | A 线 + 安全负责人 | 待验 |
| 11 | 缺口 #20（C01 契约复核）/ #21（同库并发需隔离库）/ #23（exit 5 放行） | C01/C02 · 每进程独占库 · 主控/D09 | 待验 |
| 12 | 三轮 CI 已完成记录：轮 1 success / 轮 2 failure（1 条 setup 锁超时） / 轮 3 success；门禁轮 1 exit 5、轮 2/3 exit 3（STALE_RUN） | 主控/D09 裁决 | ✅ 记录完成；**不代签** |
| 13 | main 在轮 2 运行中前进到 `650bd484`（docs-only，`[skip ci]`）⇒ K 的 main SHA 字段与三轮 run head 不同字形；是否重锁 K / 重跑三轮 | 主控 + 发布负责人 | 待裁 |

## 8　脱敏声明

本文件及 `artifacts/` 不含口令/密钥；容器 env 与 DB 连接串已过滤密钥（仅留开关与非敏感值）。
5433 全程只读 SELECT；无写入共享库或生产。
