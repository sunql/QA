# D07 · V1.4 —— 验证（实测命令 / 退出码 / 实际与预期 / 跳过原因）

QA-System　｜　Harness V1.4　｜　P0-09　｜　分支 `feat/v14-d07`　｜　基线 `9b375b1f`

> **本包零生产代码改动**：全部结论来自**复跑**（既有节点）+ **新增测试**（1 个文件）。
> 证据含：样本指纹 / 角色 / 环境别名 / 命令 / 退出码 / 实际与预期 / 跳过原因 / 下游接收人。
> **禁存明文凭据、个人信息、未脱敏业务正文** —— 本文件不含任何口令、密钥或业务正文。

## 0. 环境（别名与隔离）

| 项 | 值 |
|---|---|
| 测试库 | **`qa_metadata_test_v14d07`** @ `localhost:5434`（守卫 R4：端口 5434） |
| DSN | `postgresql+asyncpg://qa_user:<口令>@localhost:5434/qa_metadata_test_v14d07`（**口令不入档**，从主检出 `backend/.env` 抄） |
| 迁移 | `alembic upgrade head` ⇒ **head = 0218**（exit 0） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688` |
| Milvus | `MILVUS_TEST_DB_NAME=qa_v14d07`（**未** drop `default` 库集合；flush 配额 0.1 qps） |
| 守卫 R3 | 测试代码**不读** `settings.databaseUrl` ⇒ 走 `resolveTestDatabaseUrl()`（`app/tests/_pg_support.py:75`） |
| pytest 互斥 | `python3 /tmp/qa_pytest_lock.py <venv>/bin/python -m pytest ...`（同机另有会话在跑 pytest ⇒ **全程串行**） |
| 角色 | `普通用户`（asset 模式角色授权，**非 admin** ⇒ 逐条求值器生效）；`管理员` 仅用于 J07 管理面 |
| 环境别名 | `v14-d07`（本包工作区）；上游包别名见各归档 |

**样本指纹（SHA-256）**

| 文件 | SHA-256 |
|---|---|
| `backend/app/tests/integration/test_v14_d07_layers.py`（**本包新增**）| `426bedb0c976207fe3cf1c3dae2caec0333b840790eef63fedae2b8ba05a7412` |
| `backend/app/tests/integration/p009_d07_support.py`（V1.3 夹具，本包复用）| `a94c6e491649d4a7a2e1ba69f9d39731f428971b991e763faae494e23d472747` |
| `backend/app/tests/integration/test_p0_09_v13_d07_scope.py` | `d925cb432a4cc3c0ab64e5f99922f4c93f19b903c91d875b8a702f7d2a59a769` |
| `backend/app/tests/integration/test_p0_09_v13_d07_doc.py` | `c4ae47cf65f0a3f35d2a17d4ea316e9c7be85aa35c260d9e339fd71fcbee59cd` |

## 1. D07.01 —— PR #238 状态（原始 PR SHA 与最终合并 SHA 都写）

```bash
gh pr view 238 --repo sunql/QA --json state,headRefOid,mergeCommit,title
```

**实测输出（exit 0）**：

```json
{"headRefOid":"e5303f7c900ea0fd739b65cd769b04ca4cc4054d",
 "mergeCommit":{"oid":"3b39650d3ef399da846551248efcea18e7f7241e"},
 "state":"MERGED",
 "title":"test(p0-09): D07 · V1.3 跨线联合验收 G1（J01–J08 绑定 + 三组接缝取证 + D07.04 三轮收尾）"}
```

| 项 | 值 |
|---|---|
| **PR 状态** | **MERGED** |
| **原始 PR SHA（分支 HEAD）** | **`e5303f7c900ea0fd739b65cd769b04ca4cc4054d`** |
| **最终合并 SHA** | **`3b39650d3ef399da846551248efcea18e7f7241e`** |
| 合并类型 | **squash merge**（`git log --format='%H parents=%P' -1 3b39650d` ⇒ 单一父 `29e189eb`）|
| 分支提交链 | `dc6d6176`（首提交）→ `d71fea97`（归档）→ `e5303f7c`（分支 HEAD）|
| 内容等价 | `git diff --stat e5303f7c 3b39650d` ⇒ **空**（squash 后内容一致）|
| 对照基准 | `29e189eb`（PR #238 的对照基准）|
| 是否已在主干 | `git merge-base --is-ancestor 3b39650d HEAD` ⇒ **YES** |

⇒ **动作**：**沿用** `Harness/changes/2026-12-16-v13-d07-p0-09/`（八件套 + `J01-J08.csv`）；
**未另起 J01–J08 同名用例**；本包只做**增量**（本批 13 个包带来的新证据 + 拒绝层归属分离）。

## 2. D07.02 —— 复跑（按受改动影响的场景）

### 2.1 起始套件（任务书 §5）

```bash
cd backend
source /tmp/d07_env.sh   # TEST_DATABASE_URL / DATABASE_URL / TEST_NEO4J_URI / MILVUS_TEST_DB_NAME
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/integration/test_p0_09_t01_asset_key_gate.py \
  app/tests/integration/test_p0_09_t02_visible_history.py \
  app/tests/integration/test_p0_09_t03_public_example.py \
  app/tests/integration/test_p103_dependency_contract.py \
  app/tests/integration/test_p0_09_batch1_recheck.py \
  app/tests/integration/test_p0_09_v13_d07_doc.py \
  app/tests/integration/test_p0_09_v13_d07_scope.py
```

| 项 | 值 |
|---|---|
| **实际** | `64 passed in 115.27s (0:01:55)` |
| **退出码** | **0** |
| **预期** | 全绿（8 套件 / 64 用例）|
| **覆盖** | J01/J02/J03/J03b/J04/J04b/J05/J06/J07/J08 + X01/X02/X02b/X03 的**既有节点** |

**逐套件用例数**：`test_p0_09_t01_asset_key_gate` 13 ｜ `test_p0_09_t02_visible_history` 10 ｜
`test_p0_09_t03_public_example` 19 ｜ `test_p103_dependency_contract` 10 ｜
`test_p0_09_batch1_recheck` 5 ｜ `test_p0_09_v13_d07_doc` 3 ｜ `test_p0_09_v13_d07_scope` 4（合计 64）。

### 2.2 受影响场景的平台类复跑（按本批 13 包改动面选取）

改动面清单与选取依据见 `design.md` §4。

**批次 A（规则误降级 / 工具停用 / 对象维护）**

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d02_maintenance_scope.py \
  app/tests/integration/test_v14_d08_tool_disable_matrix.py \
  app/tests/integration/test_v14_b04_feature_rule_cache.py \
  app/tests/unit/test_v14_b04_registry_invalidation.py
```
⇒ **实际**：`37 passed in 62.37s (0:01:02)`　**退出码 0**

**批次 B（启动校验去重 / 角色快照 / 四模式运行器）**

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_d09_route_dedup.py \
  app/tests/unit/test_v14_d09_startup_validation.py \
  app/tests/integration/test_v14_d01_role_snapshot.py \
  app/tests/integration/test_v14_a05_runner.py
```
⇒ **实际**：`49 passed in 27.65s`　**退出码 0**

**批次 C（联合面 / 文档生命周期）**

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d01_joint_surfaces.py \
  app/tests/integration/test_v14_c02_review_paths_audit.py \
  app/tests/integration/test_v14_c02_wiki_import_lifecycle.py
```
⇒ **实际**：`15 passed, 29 warnings in 18.57s`　**退出码 0**
（29 条 warning 为 Milvus `PyMilvusDeprecationWarning`，**非失败**）

### 2.2-D 批次 D —— C03 活跃任务回收（**执行期间 C03 合并 ⇒ 首次复跑**）

⚠️ **时序说明**：本包开工时 `gh pr view 253` ⇒ **OPEN**（`mergedAt=null`）⇒ 依任务书
「先按『待合』登记」。**执行期间 C03 已合并**（merge `e7e1eeb0`）⇒ 依任务书
「若你开工时已合入 main 则一并纳入」**并入**本包复跑范围。

```bash
git merge origin/main --no-edit          # ⇒ 合入 e7e1eeb0（C03）+ 12077da8（二次基线重算）
cd backend && uv sync --frozen --extra dev
source /tmp/d07_env.sh
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/research/test_v14_c03_research_task_lease.py \
  app/tests/unit/test_v14_c03_lease_contract.py
```

| 项 | 值 |
|---|---|
| **实际** | `27 passed in 21.91s`（integration 判据 11 + unit 契约 15）|
| **退出码** | **0** |
| **预期** | 租约 300s / 续租 100s / 回收 60s / 失主三条判据缺一不可 / 失主写 `rowcount=0` / 跨执行号收口 —— 全部实测成立 |
| **合并后回归复验** | `test_v14_d07_layers` + V1.3 两条接缝文件 + `test_p0_09_t03_public_example` ⇒ **29 passed**，exit 0 |
| **结论** | ✅ **PASS** ⇒ 活跃任务回收**纳入 G1 代码栏**；其多副本 SSE 阻塞仍归 **P1-06** |

### 2.3 ⭐ 拒绝层归属（**本包新增的鉴别性取证**）

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/integration/test_v14_d07_layers.py
```

| 用例 | 实际 | 退出码 | 预期 |
|---|---|---|---|
| `test_x03_full_revoke_blocks_at_session_level` | PASSED | 0 | 403 + 错误体（无 `messages`）+ `details.code=TABLE_ACCESS_DENIED` |
| `test_x03_narrow_revoke_isolates_at_per_item_fingerprint` | PASSED | 0 | 200 + 中性占位 + `policyStatus=narrowed` |
| `test_x02b_exclusion_is_per_message_asset_level` | PASSED | 0 | 200 + 失权回答与 SQL 不进上下文 + `policy_fingerprint` 为 NULL |

⇒ **实际**：`3 passed in 7.10s`　**退出码 0**

**逐条的「实际 vs 预期」**

| 用例 | 预期 | 实际 | 判定 |
|---|---|---|---|
| `..._full_revoke_blocks_at_session_level` | 全量撤权 ⇒ **403**；响应体**无** `messages`；`details.code == "TABLE_ACCESS_DENIED"`；旧聚合值一字不现 | 全部命中 | ✅ PASS |
| `..._narrow_revoke_isolates_at_per_item_fingerprint` | 列级收窄 ⇒ **200**（会话级放行）；旧聚合值不现；中性占位在；被隔离消息的 SQL 已清空；`policyStatus` 含 `narrowed` | 全部命中 | ✅ PASS |
| `..._x02b_exclusion_is_per_message_asset_level` | 续问 **200**（会话级放行）；仍有权回答**在**上下文；失权回答正文与 SQL **不在**；仍有权回答的 SQL **在**（证明否定断言有判别力）；副本里失权回答 `policy_fingerprint IS NULL` | 全部命中 | ✅ PASS |

### 2.4 变异验证（防假绿 —— **1:1 判别**）

每条变异只改坏**一处**生产判定，随后**必须**出现「恰好 1 红 2 绿」，且红的那条与变异点一一对应。

**M1 —— 改坏会话级闸门**

```bash
# app/api/v1/session.py：删掉 getSessionMessages 里的 revalidateSessionReadAccess 调用
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d07_layers.py
```

| 项 | 值 |
|---|---|
| **实际** | `1 failed, 2 passed in 7.57s` |
| **退出码** | **1** |
| **红的** | `test_x03_full_revoke_blocks_at_session_level`（**会话级**用例）|
| **绿的** | 另两条（逐条指纹 / 逐条资产级）|
| **结论** | 会话级闸门对该用例**承重** ⇒ 用例非假绿；且**不**证明另两层 |

**M2 —— 改坏逐条指纹比对**

```bash
# app/services/history_visibility.py：_evaluateVisible 的 policy_fingerprint 比对分支置 False
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d07_layers.py
```

| 项 | 值 |
|---|---|
| **实际** | `1 failed, 2 passed in 8.70s` |
| **退出码** | **1** |
| **红的** | `test_x03_narrow_revoke_isolates_at_per_item_fingerprint`（**逐条指纹**用例）|
| **绿的** | 另两条（会话级 / 逐条资产级）|
| **结论** | **逐条指纹比对是独立的一条防线**，且与 M1 的会话级用例**互不串扰** ⇒ 两条防线确实独立 |

**M3 —— 改坏续问面逐条过滤**

```bash
# app/services/chat_context.py：_loadRecentRounds 的逐条可见性过滤置 False
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d07_layers.py
```

| 项 | 值 |
|---|---|
| **实际** | `1 failed, 2 passed in 7.77s` |
| **退出码** | **1** |
| **红的** | `test_x02b_exclusion_is_per_message_asset_level`（**逐条资产级**用例）|
| **绿的** | 另两条 |
| **结论** | 续问面逐条过滤对该用例**承重** |

**恢复验证（变异全部还原）**

```bash
git diff --stat   # ⇒ 空（生产代码零改动）
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v14_d07_layers.py
```
⇒ **实际**：`3 passed in 9.36s`　**退出码 0**；`git diff --stat` **为空**
⇒ 变异文件已全部还原（`/tmp/session.py.bak`、`/tmp/hv.py.bak`、`/tmp/cc.py.bak`）。

### 2.5 ⭐ 关键发现：X03 的 403 **不覆盖**逐条指纹

这是本包最重要的结论，**V1.3 归档未写明**：

`backend/app/api/v1/session.py` 的 `getSessionMessages` 里：

```
await assertSessionOwnership(session, sessionId, _user)
await revalidateSessionReadAccess(session, sessionId=sessionId, userId=_user.dbUserId)   # ← 403 在此抛出
svc = SessionHistoryService()
response = await svc.loadFullMessages(...)        # ← 正文在此加载（**未到达**）
return await isolateUnverifiableHistory(...)      # ← 逐条指纹比对在此执行（**未到达**）
```

⇒ **403 一旦抛出，逐条指纹比对（`history_visibility._evaluateVisible` 的
`policy_fingerprint` 与当前指纹比对）根本没被执行**。
⇒ **把 X03 的 PASS 记成「逐条指纹防线已验」= 假绿**。
⇒ 本包用 M1/M2 两组变异的**1:1 判别**把三层拆开（见 §2.4）。

### 2.6 跳过原因（本轮未跑 / 未重跑的项，**如实登记**）

| 项 | 跳过原因 | 复跑条件 | 责任人 |
|---|---|---|---|
| `test_p0_07_v13_d05.py`（D05 legacy 屏障口径）| **不受本批改动影响**（D05 路径未被 13 包触及）⇒ 沿用 V1.3 证据，不重跑 | 若 D05 路径再变动则重跑 | D07 |
| `test_p103_t02_legacy_baseline.py` | 同上（未被本批改动触及）| 同上 | D07 |
| `test_v14_b05_three_rounds.py` | B05 归因**已完成且结论已定**（偏离源 = 环境，不切分片算法）⇒ 重跑不产生新信息；且本轮无 CI run 权限 | B03 冻结候选后随三轮一起跑 | B05 / B03 |
| `test_v14_a01_role_boundary.py` / `test_v14_a01_entry_consumption.py` | A01 自有验证已在其归档完成（6 层边界结论 + 缺口登记）；本轮新增文件已随其合并进 CI 基线 | 若 A01 路径再变动则重跑 | A01 |
| `test_v14_b01_real_semantic.py` / `test_v14_b01_publish_recovery.py` | 需 **oMLX 本地模型服务**（`http://127.0.0.1:8888/v1`）⇒ 本轮无该模型环境 | 起 oMLX 后按 B01 归档命令复跑 | B01 |
| `test_v14_a04_recompute.py` | A04 的**业务批准 = 0** ⇒ 正式集为空集 ⇒ 无可跑对象（不是环境问题，是**前置缺失**）| 业务签核后重跑 | 业务负责人 + A04 |
| `test_v14_c02_artifact_reconciliation.py` | 该文件属 C02 的 Milvus 侧对账域，C02 自有验证已覆盖（225 passed exit 0）且其改动面（`wiki_import_service.py`）由本包批次 C 复跑覆盖 | C02 路径再变动时重跑 | C02 |
| ~~C03 全部判据用例~~ | ⭐ **已闭合**：C03 PR #253 在本包执行期间**合并**（merge `e7e1eeb0`）⇒ 本包 merge main 后**已复跑**（见 §2.2 批次 D） | — | — |
| **全量 unit 套件** | **仓库已知 IO 挂起**（全量 unit 套件不作门禁，见 `Harness/rules/测试规范.md`）⇒ 用定向套件 | 批次门禁统一裁决 | 批次门禁 |

## 3. D07.03 —— J04 口径核（J04 混合依赖）· 决策状态

### 3.1 技术结果（本包自有节点）

```bash
python3 /tmp/qa_pytest_lock.py $(pwd)/.venv/bin/python -m pytest -vv -p no:randomly \
  app/tests/integration/test_p0_09_v13_d07_doc.py
```
（已含在 §2.1 的 64 passed 内；退出码 0）

| 项 | 值 |
|---|---|
| **技术结果** | **PASS（红线已守）** —— 会话面与 PDF 面均不出现失权文档的条款原文 |
| **实际口径** | **整条隔离**（`_evaluateVisible` 把「引用不可核」与「SQL 不可核」放在同一条消息上整体判定 ⇒ 数字一并隐藏）—— **比 J04 字面更严** |
| **直接下载面** | HTTP **403**，响应体不含 `%PDF`（原件字节不外泄）|
| **决策状态** | ⚠️ **未决**（详见 §3.3）|

### 3.2 ⭐ 向 A05 核 J04 的结果：**A05 未提供 J04 技术样本**

| 核查点 | 实际 | 依据 |
|---|---|---|
| A05 归档是否含 `J04` 字样 | **0 命中**（全归档 grep）| `Harness/changes/2026-12-17-v14-a05-g2/` |
| A05 技术样本集内容 | **7 条定义 `PROC-SMOKE-D1..D7`，全是采购 SQL**（`SELECT … FROM v14a05_proc.proc_order_line WHERE org_code …`）⇒ **零 citations / 零 document_id / 零失权文档** | `a05-g2/artifacts/smoke-check-definitions.json:1-186` |
| A05 是否执行撤权场景 | **未执行** ——「A05-C03 撤权 / 日期冲突 \| **未执行** \| 依赖 C01 原文真值与文档撤权链路」| `a05-g2/tasks.md:26`；`a05-g2/failures-retries.md:21` |
| A05/G2 是否签了 J04 口径 | **未签** —— G2 三项判定（技术执行 / 正式评分 / 业务批准）中 J04 缺席；正式评分 **BLOCKED**（业务批准 = 0），业务批准**未获得（不代签）** | `a05-g2/g2-report.md:11-13` |
| 最接近的 A05 样本 | **D5「A 组织不可见」= 组织谓词下的数据面隔离**（`matched_rows=0`）⇒ **不是**文档失权形态 | `a05-g2/artifacts/smoke-check-definitions.json:100-105`；`a05-g2/g2-report.md:23-24` |

⇒ **任务书「J04 使用 A05 技术样本」这一依赖在 V1.4 实际未兑现** ⇒
**J04 的口径裁决只能由签署人做**，且**批准前不放宽**（放宽会扩大正文读取）。

### 3.3 J07 / J08 —— 向 D06 收裁决（**D06 明示不签**）

| 项 | 实际 | 依据 |
|---|---|---|
| J07 治理角色 | **仓库中不存在该角色**（T05 未批准 ⇒ 不新增角色/分支；治理读当前 = admin + 审计）| `Harness/changes/2026-12-16-v13-d06-p0-08/role-matrix.csv:40` |
| D06 对 J07 的交办 | 「需 D07 裁决：…**J07 的『经授权治理人员』角色（T05）**…」 | `v13-d06-p0-08/summary.md:174` |
| J08 缺依赖口径 | D06 明示「后半**未决 ⇒ 本轮不签该项验收**」| `v13-d06-p0-08/verification.md:154` |
| J08 交办 | 同上 §4 | `v13-d06-p0-08/summary.md:174` |
| 现实现口径 | `policy_status=unknown`（不可证），可见性**沿用资产级** | `v13-d06-p0-08/audit-proof.md:69` |

⇒ **技术结果与决策状态分列**：

| 项 | 技术结果 | 决策状态 | 责任方 |
|---|---|---|---|
| J07 | 无主 / 混合 / 管理员部分 **PASS**（本轮复跑 exit 0）| ⚠️ **未决**（治理角色不存在；D06 不签）| 签署人 / 仓库负责人 |
| J08 | unknown 标记 + 恢复后按最新策略重判 **PASS**（本轮复跑 exit 0）| ⚠️ **未决**（口径 A/B 未选；D06 不签）| 签署人 / G1 |

## 4. D07.04 —— 四类平台回归（独立记录）

完整表见 `platform-extra.csv`（23 行）。要点：

| 类别 | 本轮技术结果 | 决策 / 阻塞 | 责任方 |
|---|---|---|---|
| **规则误降级**（B04）| **PASS** —— 按目标 ID 精确失效（删无关组规则后甲组仍命中 HIGH）；三态 `levelSource` 可区分（`registry_not_ready` / `unknown` / `no_match`，**不自动 LOW**）；跨副本 pg_notify 收敛（双进程实测）| ⚠️ V17「删除被引用特征」**业务待决**；⚠️ **残留面**（`feature_rule_evaluator.py` / `supplier_360_service.py` 同样消费 `getEnabledRules` ⇒ 降级时同样把空命中当正常）**登记不改** | 业务签核 + D07 汇总 |
| **规则误降级**（D04）| **PASS 8/10**（V1.3 归档）| ⚠️ X02 硬配额 / X05 重建证据 **外部待验**；**生产灰度下真实 provider 调用计数未取** | A02/D05、B01、发布负责人 |
| **工具停用**（D08）| **PASS 三层**（直接路径 / 缓存命中 / 跨进程：**全部 409 + 计数增量 0**）；目录 `runnable=False` | ⚠️ **真实多副本部署验证 BLOCKED-下游**（本批不部署）| D08 |
| **对象维护**（D02）| **PASS**（新建闸门 / 改删闸门 / 前端同一授权结果；拒绝文案不带对象元数据；拒绝 ⇒ 事务无变化）| ⚠️ **域内 / 跨域维护者身份不存在**；D02.04 真浏览器验证 **BLOCKED** | 业务侧 + 外部环境 |
| **活跃任务回收**（C03）| ✅ **PASS —— 本包首次复跑其判据用例**：integration 11 + unit 15 = **27 passed**，exit 0（见 §2.2 批次 D）；C03 已合入 main（merge `e7e1eeb0`）⇒ **纳入代码栏** | ⚠️ 多副本 SSE 总线未解决（**P1-06**）⇒ 多副本部署本身**不可启用**；时钟偏差须 < 租约/3（默认 100s）| P1-06 + 发布负责人 |

### 4.1 生产四项状态（**只查批准证据，不自行轮换凭据**）

| # | 条件 | 状态 | 隔离副本实测值 | 责任人 | 补证方式 |
|---|---|---|---|---|---|
| 1 | 启用调度身份 pending 数 | **UNKNOWN** | `active pending=2`（null_identity 1 + invalid_user 1）⇒ `releaseGate=BLOCK`（**隔离副本数 ≠ 生产数**）| 运维（只读）+ 仓库负责人（裁决）| `python -m scripts.p0_01_schedule_identity_audit audit --output evidence/prod-schedule-audit.json`（生产只读连接 + 维护窗口）|
| 2 | 资产映射歧义清单 | **UNKNOWN** | `ambiguity total=2`（multi_match 1 + zero_match 1）| 运维（只读 dry-run）+ 业务责任人（认领）| `python -m scripts.p0_01_asset_key_backfill dry-run --output evidence/prod-asset-dry-run.json` |
| 3 | 凭据轮换（provider 侧旧 key 吊销）| **待用户吊销** | **SECRET_KEY 绝不轮换**（Fernet 主密钥 ⇒ 存量密文永久不可解）；PG/Neo4j/MinIO 不轮换；旧 6 把 LLM key + 1 把 embedding key 待吊销 | 用户（provider 后台）+ 发布负责人 | 无本地只读命令；由用户在 provider 后台核销销回执 |
| 4 | 灰度与多副本失效传播观测 | **UNKNOWN** | 本机单实例单 PG ≤5s（同进程内传播）；**多副本/多容器未测** | 发布负责人（发版窗口）+ 运维 | 按 D05 `cache-recovery.md` §4 口径在生产预发采集 |

⇒ **本包未连生产、未取生产数字、未轮换任何密钥、未部署生产。**
另 V1.4 新增两项同样 **UNKNOWN**（登录端点限流退化 / 文档删除授权面缺口）⇒ 共 **6 项**阻断放行，
见 `prod-pending.csv`。

## 5. D07.05 —— 三栏判定

| 维度 | 判定 | 依据（引用，不重跑）|
|---|---|---|
| **代码** | **PASS** | ① 同候选三轮（候选 `29e189eb` / run `50034312600`）：三轮全 success、失败 **0/0/0**、headSha 逐字节一致、attempt 1<2<3 ⇒ `Harness/changes/2026-12-17-v13-three-round-g1/summary.md:3-5`；② 核心检查独立核对 `check_core_test_set.py --run 50034312600` ⇒ **OK**（51 核心集成套件 0 缺失、9 作业全 success，exit 0）⇒ `v13-d07-p0-09/verification.md:239-240`；③ 恢复对账 `restore-check.csv` **57/57 PASS** + 负例 NC-1..NC-4 **四条全部检出**（退出码 1）⇒ `v13-b03-p0-06/summary.md:14,65-66,81,97-101` |
| **场景** | **PASS（含 3 项口径待决）** | J01–J08 + X01–X03 全部绑定可重放节点（`J01-J08.csv` / `X01-X03.csv`）；本轮 **64 + 37 + 49 + 15 + 3 = 168 条**实测全绿；**拒绝层归属 1:1 变异验证**（§2.4）|
| **生产** | **UNKNOWN（不放行）** | 生产六项全部 UNKNOWN（`prod-pending.csv`），**计数未知不写 0** |

### 5.1 ⚠️ 独立门禁：**状态原样保留**

| 项 | 值 | 依据 |
|---|---|---|
| **#749** | **九项常规作业成功** | `v13-three-round-g1/artifacts/round{1,2,3}_jobs.json`（9 job 全 `conclusion=success`）|
| **独立 failure-set-diff** | **失败** —— 轮 2 `merge-gate / failure-set-diff = failure` | `v13-three-round-g1/summary.md:7`；`v13-d07-p0-09/verification.md:244-247` |
| 口径 | main push run **没有 PR 语境** ⇒ 闸门按自身口径判「不可比/不可合并」属**预期行为**；**不计入 pytest 失败集合**（三轮 fails 全 0）| 同上 |
| **本包处置** | **原样保留**（不因上下文原因改状态）；**单列披露**，与「9 作业全绿」并存、互不代签 | 任务书 §3「即使属于上下文原因也要保留原状态」|
| 自指防护 | 闸门自身跑红 ⇒ `job:merge-gate / failure-set-diff` 被记成**净新增失败** ⇒ 闸门自己拦 | `backend/app/utils/ci_judge.py:55-65` |

### 5.2 ⚠️ 「PR 证据只适用于其对应版本」

同候选三轮与恢复对账**冻结在 `29e189eb`**；本批 13 个合并 SHA 均晚于它
⇒ **代码栏 CI 三轮证据不覆盖当前主干 `9b375b1f`**。
本包**未 push、未开 PR、未触发远程 CI**（纪律）⇒ 最终 SHA 变化后**须按新候选重新取证**。
**责任人：发布负责人 / B03。**

### 5.3 CI 基线

| 项 | 值 |
|---|---|
| 基线现状 | `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv` **1318 行数据 + 1 行表头**（**两次重算**：main `e6aec41b` 首次 1277 → 1317，**197 个核心节点换片** + 40 纯新增；main `e7e1eeb0` 二次 1317 → 1318，**650 个核心节点换片** —— C03 新文件按字母序靠前 ⇒ 其后 integration 节点整体 +1 轮转）|
| 本包影响 | **新增 1 个 integration 文件** ⇒ `integration/` 分片按「排序后下标 mod 4」**轮转一位** ⇒ **需重算 CI 基线** |
| 纪律 | **禁止分批重算**（须在当批全部新增文件合并后做一次）| 
| 责任方 | 合并负责人（与 B01 +3、C02 +3 同一人）|
| 已登记 | `prod-pending.csv` 第 7 行 + `g1-checklist.md` §8 |

### 5.4 未知项的处置（**禁止代签**）

| 未知项 | 责任人 | 补证方式 |
|---|---|---|
| 生产调度身份数 | 运维（只读）+ 仓库负责人 | `scripts.p0_01_schedule_identity_audit audit`（只读）|
| 生产资产歧义清单 | 运维 + 业务责任人 | `scripts.p0_01_asset_key_backfill dry-run`（只读）|
| provider 旧 key 吊销回执 | 用户（provider 后台）+ 发布负责人 | provider 后台操作 + 回执 |
| 多副本失效传播 | 发布负责人 + 运维 | 生产预发按 D05 §4 口径采集 |
| 登录限流退化实况 | 运维 + 发布负责人 | 生产/预发发一次登录请求观察 client host（只读，不改配置）|
| 文档删除授权面 | 业务责任人（V37 签署）+ 发布负责人 | 生产/预发用非 admin 对**低密级测试文档**发 DELETE 观察是否被拒（不删生产文档）|
| C03 多副本 SSE | P1-06 | C03 归档 §6 |
| 工具停用真实多副本 | D08 | D08 归档 §5（需部署环境）|
| D02 真浏览器验证 | 外部环境 | 起真栈 |

## 6. 下游接收人

| 交付物 | 接收人 |
|---|---|
| `J01-J08.csv` | 发布负责人 / A05 |
| `X01-X03.csv` | 发布负责人 / A05 |
| `platform-extra.csv` | 发布负责人 |
| `prod-pending.csv` | 发布负责人 / 运维 |
| `g1-checklist.md` | 发布负责人 / A05 |
| 本归档 | 仓库负责人（签署人）；D07 台账（`2026-12-17-v14-d07-ledger/README.md` 续写）|

## 7. 脱敏声明

本文件**不含**：数据库口令、SECRET_KEY、任何 provider key、任何个人信息、任何未脱敏业务正文。
测试样本全部为**自撰占位**（如 `SECRET-旧聚合值 8888`、`ZJTH.PRECEIPT`）。
角色一律记为「普通用户 / 管理员」等**档位**，不记具体账号名。
