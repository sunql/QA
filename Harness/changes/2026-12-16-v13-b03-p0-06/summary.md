# B03 · P0-06 发布基线与真实恢复 —— summary.md（V1.3）

包号 **B03** ｜ 线 **B（Excel 与索引发布）** ｜ 主题 **P0-06**
分支 `feat/v13-b03-p0-06`（基点 `origin/main` = `993e7718`）
代码提交：`fd6a8858`（B03.01/B03.02）· `0a313431`（B03.03）· 归档提交（本目录）
归档：`Harness/changes/2026-12-16-v13-b03-p0-06/`

## 1. 结论先行

| 项 | 结论 |
|---|---|
| **B03.01** CI 与测试节点比对 / #221 守望脚本 | ✅ **完成**（含**发现并修复**守望脚本「一次调用凑不出三轮」的缺陷） |
| **B03.02** Milvus 限流定位复用 / 超时止于单用例 / `testSyncMissingEmbeddings` 拆分 | ✅ **完成**（**发现并修复**一处断言缺陷 + **补齐**一处从未被断言过的行为证据） |
| **B03.03** 隔离备份恢复 + 六面对账 | ✅ **完成**（57/57 PASS + 四条负例全部检出） |
| **B03.04** 同 SHA 三轮 | ⏸ **待跑**（等 D04/D06/A03 全部合入后的**冻结候选 SHA**）⇒ 命令与判定口径已写好（`verification.md` §5.1） |
| **B03.05** 独立检查与裁决 | ⏸ **待跑**（同前提）⇒ 命令与判定口径已写好（`verification.md` §5.2） |
| **能否交接** | ✅ **可以交接**（本包 3/5 项完成且证据齐全；B03.04/05 的命令、口径、脚本已就绪，只差最终 SHA） |
| **能否验收** | ⚠️ **B03.01/02/03 可验收**；**整包不可验收** —— V13-01（三轮）**未执行**，不得以本轮结论替代 |
| **是否可启用** | ⛔ **不可启用**（B03 不涉及生产放行；且 V13-01 未取证 ⇒ 不得据此切流量。生产数字未核查 ⇒ 记 **unknown**，不写 0） |

## 2. 复用了什么

| 复用对象 | 位置 | 用法 |
|---|---|---|
| 核心集合定义与检查器 | `.github/ci-core-test-set.json`（51 套）+ `.github/scripts/check_core_test_set.py` | 未改动；对真实 run `49828383342` 实跑，退出码 0 |
| CI 闸门单测（取消 / 缺标记 / 收集 0 ⇒ UNUSABLE） | `backend/app/tests/unit/test_ci_failure_set.py` 等 3 文件 | 未改动；本轮复跑 122 passed |
| Milvus 限流定位 | `Harness/changes/2026-11-17-fix-milvus-flush-quota/`（根因四层 + 生产止血 runbook） | 直接引用；本机实测 `qa-milvus` 的 `user.yaml` ⇒ `flushRate.collection.max: 5` |
| CI 行为级配额验证 | `.github/workflows/ci.yml:334-378`「Verify Milvus flush quota」 | 未改动；确认存在于当前 HEAD |
| pytest-timeout 配置 | `backend/pyproject.toml`（`timeout=600` / `timeout_method=signal`） | 未改动；本包把它从「注释」升级为「可执行断言」 |
| 备份恢复对账脚本 | `scripts/verify_backup_restore.sh`（main 已含） | **扩展**（四项新判据 + CSV + 负例注入口） |
| 旧基线 | `Harness/changes/2026-12-14-p0-06-batch1/baseline.csv` | 作为**口径参照**（注意取自 `898105f4`，与 #602 的 head 不同线 ⇒ 两口径分列） |
| 同 SHA 三轮方法 | `Harness/changes/2026-12-16-p101-three-round-regression/` | **仅方法参考**；其 run/裁决**未**当作本轮结果 |
| 本体对账服务实现 | `backend/app/services/ontology_service.py:2067-2300` | 作为断言口径的**权威依据**（`missingCount`/`failedCount` 只算类；`syncedCount` 三类之和；锁内重判用 `(type, ontology_id)`） |

## 3. 改了什么（文件 + 行）

| 文件 | 改动 |
|---|---|
| `scripts/three_round_regression.sh` | L13 新增 `ROUNDS`（默认 3）；L53-71 `record()` 改为**按 attempt 命名**（`attempt{N}.json` / `_jobs.json` / `_fails.txt`）+ 保留 `round{N}.*` 兼容名；L78-88 循环由 `for round in 2 3` 改为 `for ((round=1; round<=ROUNDS; round++))`（**一次调用产出三轮**） |
| `scripts/verify_backup_restore.sh` | 新增 `sanitizeCsvValue` / `record`（L61-73，CSV 落盘）；表清单扩到 42 张（补 `session_ownership` 系列 / `evidence` / `knowledge_claim` / `claim_evidence` / `wiki_page` / `document_block` 等）；校验和由 6 张扩到 **12 张**；新增 **发布指针逐行**（L174-196）、**会话归属逐行**（L197-216）、**证据链逐行**（L217-236）、**向量可检索性**（L237-320）（从**恢复库**读指针 → 真实读路径 `searchDocumentChunks` 检索）；新增 `SKIP_RESTORE=1` 负例注入口（L75） |
| `backend/app/tests/integration/test_ontology_api.py` | `testSyncMissingEmbeddings`：建类后**排空后台向量同步**再 `clear()`；断言改用 **(type, ontology_id)** 复合键；`syncedCount` 按类型拆分断言；新增 `testSyncMissingEmbeddingsWithClassAndPropertySameId`：显式造「属性 id == 类 id」场景，断言 `("property", idA)` 被补写、`("class", idA)` **不**被重写 |
| `backend/app/tests/unit/test_pytest_timeout_behaviour.py`（新增） | 静态守卫（必须 `signal` + `timeout=600`）+ **子进程 pytest** 行为守卫（挂死用例判失败 / 后续用例继续执行） |
| `backend/app/tests/unit/test_three_round_regression_script.py`（新增） | 假 `gh` + 空 `sleep` 驱动守望脚本：空状态重试 / attempt 真的涨了才算触发 / 一次调用凑齐三轮 |
| `Harness/changes/2026-12-16-v13-b03-p0-06/tools/*`（新增） | `gen_baseline.py`（基线生成）、`seed_restore_fixture.py`（夹具播种，自带隔离 fail-fast）、`restore_negative_controls.sh`（四条负例注入） |

**零改动**：`.github/**`（门禁）、`backend/app/**`（生产代码与模型）、`backend/alembic/**`（迁移）。

## 4. 实测（命令 / 退出码 / 结果）

见 `runs.csv`（24 行，21 行实测 + 3 行 PENDING）。摘要：

| 项 | 退出码 | 结果 |
|---|---:|---|
| 核心集合实收节点 | 0 | 586 nodes / 51 套件 / 0 缺失 |
| 真实 CI run 核心检查（`49828383342`） | **0** | **OK**（9 作业全 success） |
| 独立门禁 `merge-gate` | — | **failure**（作业 `153614372484`）：净新增 0 / **净丢失 1** ⇒ 须人工确认；**未代签** |
| 超时行为守卫（新） | 0 | 3 passed（挂死用例红 + 后续用例绿） |
| 守望脚本守卫（新） | 0 | 4 passed |
| RED：守望脚本原版 | **1** | 2 failed（凑不出三轮） |
| RED：`testSyncMissingEmbeddings` 原版 | **1** | `assert 7 == 6` |
| RED：同号场景用裸 id 断言 | **1** | `assert 6 not in {1..7}` |
| `test_ontology_api.py` 全量 | 0 | 56 passed |
| CI 闸门相关单测 | 0 | 122 passed / 19 skipped（bash≥4.4 行为部分） |
| **本包汇总回归** | 0 | **159 passed** |
| 备份恢复对账 | **0** | **57/57 PASS** |
| 负例 NC-1..NC-4 | 各 **1** | 四条**全部检出**（对账不是恒绿） |
| `alembic check` | **255** | 12 项**既有**漂移 ⇒ **只记录不修** |
| 代码回退演练 | 0 | `git revert --no-commit` 干净应用（5 文件 / 754 行）⇒ 已撤销 |

## 5. 备份恢复对账结果（B03.03）

| 核对面 | 期望 | 源库 | 恢复库 | 结论 |
|---|---|---|---|---|
| **迁移头** | 一致 | `0216` | `0216` | ✅ |
| **关键表计数** | 逐表一致 | 40 张表 | 40 张表 | ✅（另 2 张本库不存在 ⇒ 标「表不存在，跳过」） |
| **会话归属** | 逐行一致 | `b03-restore-session-0001 / qa_b03_restore_owner / claim / f / 1` | 同左 | ✅ |
| **证据** | 逐行一致 | `claim ↔ evidence（support, document, B03-DOC-001）`（id 随播种顺序变化） | 同左 | ✅ |
| **索引指针** | 逐行一致 | `B03-DOC-001 / run N / VERIFIED / written 2`（run id 随播种顺序变化，源/恢复两侧必须相等） | 同左 | ✅ |
| **向量可检索性** | 发布文档可检索 | （Milvus 共享库，不在 pg_dump 内） | `writtenCount=2 / retrieved=2 / ok=true` | ✅ |

**负例（证明对账不是恒绿）**：NC-1 归属篡改 / NC-2 证据删除 / NC-3 发布指针清空 / NC-4 向量删除 ⇒ **四条全部判红**（退出码 1）。

## 6. CI 节点比对结论（B03.01）

- **作业层**：期望 9 == 实际 9；作业名 / 依赖 / 超时（20 / 90×4 / 120×4）与 2026-12-14 基线**逐项一致** ⇒ **无增删改**。
- **节点层**：当前 HEAD = **631 unit**（142/168/158/163）+ **469 integration**（118/117/117/117）+ **51 核心套件**（0 缺失）+ **586 核心节点**。
- **增删与重命名**：相对 2026-12-14 基线 CSV ⇒ **+10 核心套件 / +104 核心节点 / +27 unit 文件 / 0 删除 / 0 重命名**；相对 #602 的 head `d4dfb459`（git 口径）⇒ **unit +31 / integration +22 / 0 删除 / 0 重命名**（其中 +2 unit 属本包）。
- **门禁变更**：**本包零改动** ⇒ 无「需独立提审」事项。
- **守望脚本**：✅ 空状态重试（已正确）；⚠️ **一次调用只触发一次复跑 ⇒ 凑不出三轮** ⇒ **已修** + 加守卫。

## 7. 剩余阻塞

| # | 阻塞 | 影响 | 解除条件 | 复跑命令 |
|---|---|---|---|---|
| 1 | **B03.04 三轮未跑** | V13-01 未取证 ⇒ 整包不可验收、不可启用 | D04/D06/A03 全部合入 → 冻结候选 SHA | `bash scripts/three_round_regression.sh <RUN_ID> <OUT_DIR>`（**一次调用产出三轮**） |
| 2 | **B03.05 独立裁决未跑** | 同上 | 同上 + 三轮跑完且 SHA 未变 | `python3 .github/scripts/check_core_test_set.py --repo sunql/QA --run <RUN_ID>`；`gh api repos/sunql/QA/check-runs/<GATE_JOB_ID>` |
| 3 | Milvus **完整**备份→恢复未跑 | 向量侧只验了「指针仍指向活向量」 | 需要完整向量恢复窗口 | `scripts/backup_milvus.sh`（**未完成项已登记** `runs.csv` R-24） |
| 4 | `alembic check` 既有漂移 12 项 | 迁移与 ORM 不一致（**既有**，非本包） | 独立批次；**禁止**在本包顺手改历史迁移 | `cd backend && .venv/bin/python -m alembic check` |
| 5 | merge-gate **净丢失 1 条**未裁决 | 该 run 的门禁结论仍红 | 人工确认不是「把失败藏起来了」（基线 run `49807469221` 的 Frontend job 有 1 条失败） | 见 `evidence/merge-gate-checkrun-153614372484.json` |
| 6 | 生产侧数字 | **unknown** | 生产盘点 / 凭据 / 灰度核查（不在本包范围） | — |

## 8. 交接说明（给 D07 / 负责人）

- 本包**未开 PR、未 push**（按派单要求由负责人统一推）。
- 交接文件：`runs.csv`（24 行台账）、`gate-diff.md`（CI 节点比对）、`restore-check.csv`（57 项对账明细）。
- **B03.04/05 复跑命令与判定口径**已在 `verification.md` §5；**守望脚本已修好**，可直接用。
- **旧版三轮记录（`f46761a1` / run `49750991830`）只能作基线参照**，不得并入新候选（X02）。
- 生产相关数字本包**未核查** ⇒ 记 **unknown**，不写 0。
