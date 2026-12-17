# D06 · P0-08 —— 验证记录

2026-12-16 ｜ 包号 **D06 · P0-08** ｜ 基线 SHA `993e7718` ｜ 分支 `feat/v13-d06-p0-08`

## 0. 环境与命令口径

- 全部命令在 `backend/` 下执行，**工作区** `.worktrees/v13-d06`（独立 worktree）。
- 测试库 `qa_metadata_test_v13d06`（PG localhost:5433，可销毁）；Milvus
  `MILVUS_TEST_DB_NAME=qa_v13d06`；Neo4j `TEST_NEO4J_URI=bolt://localhost:7688`；
  Oracle **未连接**。
- pytest 一律经互斥锁：`python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …`
  （⚠️ 期间发现该锁工具因 PEP 446「fd 默认不可继承」而**在 exec 后释放** ⇒ 同机多线
  实际并发；已就地修复为 `os.set_inheritable(lockFd, True)`，本包后续命令均带锁）。

统一前缀（下文省略）：

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v13-d06/backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d06" \
TEST_NEO4J_URI="bolt://localhost:7688" MILVUS_TEST_DB_NAME="qa_v13d06" \
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest …
```

## 1. 基线（缺陷确认前）

| # | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 1.1 | `pytest -q --collect-only test_session_guard_api.py test_p0_08_c05.py test_p0_08_acceptance.py` | **53 collected** | 0 |
| 1.2 | `pytest -vv -p no:randomly`（同上三套件） | **53 passed in 80.87s** | 0 |

基线全绿 ⇒ 本包后续出现的任何红都**不是**既有红。

## 2. 缺陷 D1（RED→GREEN）：管理员写入他人 / 无主会话

### 2.1 实测（修复前，探针脚本，跑完即删）

| 动作（管理员 `X-User-Roles: admin`） | 修复前 | 后果 |
|---|---|---|
| `POST /api/v1/chat` 到 **alice** 的会话 | **200**（写入 2 行，`user_id=root-admin`） | 该会话 `owners={alice, root-admin}` ⇒ **alice 对自己的会话 403**（详情 / 复制 / 续问 / 导出全拒）⇒ 归属者被治理操作锁死 |
| `POST /api/v1/chat` 到 **无主**会话 | **200** | `owners={None, root-admin}` ⇒ 该会话**永久**失去回填 / 认领路径（回填分类恒为 `conflict`） |
| `DELETE /api/v1/sessions/{他人会话}` | **204** | 破坏性写：销毁的正是排障证据本身 |
| 上述三次的审计 | 各 1 条 `SESSION_ACCESS` | 这次**写**在审计里长得像一次**读** |

### 2.2 RED（本包先写失败测试）

命令：`pytest -q -p no:randomly app/tests/integration/test_session_guard_api.py -k D06`

结果：**6 failed, 7 passed, 25 deselected**（退出码 1）

失败用例（全部是新增的「管理员写边界」与「V13-01 零副作用」）：

```
FAILED TestD06AdminWriteBoundary::test_admin_write_into_foreign_session_is_rejected
FAILED TestD06AdminWriteBoundary::test_admin_write_does_not_lock_out_the_real_owner
FAILED TestD06AdminWriteBoundary::test_admin_write_into_ownerless_session_is_rejected
FAILED TestD06AdminWriteBoundary::test_admin_delete_foreign_session_is_rejected
FAILED TestD06AdminWriteBoundary::test_admin_write_is_still_audited
FAILED TestD06V13_01ZeroSideEffect::test_reject_paths_create_no_messages_tasks_or_copies
```

（修复前 `test_admin_write_does_not_lock_out_the_real_owner` 失败信息即
`alice detail after admin write: 403` —— **属主被锁死**的直接证据。）

### 2.3 GREEN（最小修改后）

| # | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 2.3.1 | `pytest -q -p no:randomly app/tests/integration/test_session_guard_api.py` | **38 passed in 47.07s**（25 既有 + 13 新增） | 0 |
| 2.3.2 | `pytest -q -p no:randomly`（`test_session_guard_api.py` + `test_p0_08_acceptance.py` + `test_p0_08_c05.py` + `test_p0_09_t03_public_example.py`） | **85 passed in 100.21s** | 0 |

修改落点：`backend/app/api/v1/session_guard.py`（admin 分支 +22 行含注释）
+ `backend/app/services/messages_zh.py`（+1 常量）。**无迁移、无 DDL、无接口路径变更。**

### 2.4 既有测试的连带调整（1 处，已说明理由）

`test_chat_history_api.py` 的两条删除用例原先**依赖 stub 默认身份（匿名 + admin）**
去删一个**归属为 NULL（历史无主）**的会话。D06 收紧后「管理员删除无主会话」= 403 ⇒
两条用例转红。处置：**不改断言语义**（仍然验证「DELETE 后三表清空」），只把身份
显式化 —— 种子行加 `owner` 参数（默认 NULL = 历史无主），这两条传默认 stub 身份
`anonymous` 作归属者。改动 3 处、+28/-5 行；改后 `test_chat_history_api.py`
**27 passed**，退出码 0。

## 3. 回退演练（`rollback.md` §2）

| 步骤 | 命令 | 期望 | 实测 | 退出码 |
|---|---|---|---|---|
| ① 回退态 | `git stash push -- backend/app/api/v1/session_guard.py` ⇒ `pytest -k D06` | **红**（新用例钉住被回退的行为） | **6 failed, 7 passed** | 1（预期红） |
| ② 恢复态 | `git stash pop` ⇒ `pytest -q`（4 套件） | 绿 | **85 passed in 100.21s** | 0 |

⇒ 演练证明：**新用例真的在钉这个行为**（回退即红），且**恢复成本 = 1 次 stash pop**。
演练全程在隔离库内，**生产未接触**。

## 4. 回归面

| # | 范围 | 结果 | 退出码 |
|---|---|---|---|
| 4.1 | **CI 核心 integration 集合**（`.github/ci-core-test-set.json` 的 51 个套件，含 `test_session_guard_api.py` / `test_p0_08_*` / `test_p0_09_t03` / `test_p0_07_acceptance` / `test_p103_*` / `test_route_auth_guard` 等） | **599 passed in 741.78s (12:21)** | **0** |
| 4.2 | P0-08/P0-09 四套件（最终态） | **85 passed in 100.21s** | 0 |
| 4.3 | `test_chat_history_api.py`（连带调整后） | **27 passed** | 0 |
| 4.4 | 定向 unit（`test_chat_service` / `test_rag_qa_service` / `test_wiki_qa_service` / `test_sanitize_error_message` / `test_workflow_message_contract`，引用 `messages_zh` / `session_guard` 的模块） | **208 passed in 108.34s** | 0 |
| 4.5 | `git diff --check` | 无输出 | 0 |
| 4.6 | `ruff check`（4 个改动文件） | 仅 1 条**既有**告警（`test_chat_history_api.py:15` 未使用的 `import pytest`，**HEAD 即存在**，非本包引入） | — |

> 4.1 期间同机另一条线并发跑 pytest（锁工具缺陷，见 §0）⇒ 该轮**未出现**超时 / 失败
> （pytest-timeout 600s 未触发），结论可信；后续命令均带（修复后的）锁。

## 5. D06.04 隔离副本只读盘点 + 回填 / 回退演练

### 5.1 样本（合成数据，仅本线隔离库）

| 会话（合成） | 种子 | 分类 |
|---|---|---|
| `drill-personal` | 唯一归属 `d06-alice` | personal |
| `drill-personal-edit` | 唯一归属 `d06-alice`（演练期间人工修订） | personal |
| `drill-unknown` | 有消息但 `user_id IS NULL` | unknown |
| `drill-usage-only` | 仅费用台账行、无归属 | unknown |
| `drill-conflict` | `d06-alice` + `d06-bob`（不同组织） | conflict |
| `drill-org` | `d06-alice` + `d06-carol`（同一组织） | organization |
| `drill-public` | 登记表 `is_public=true` | public |

### 5.2 步骤与结果（命令见 `evidence/`，全部退出码 0）

| 步骤 | 命令 | 结果 | 证据 |
|---|---|---|---|
| dry-run #1 | `python -m scripts.session_ownership_backfill dry-run --output …` | counts `personal 2 / organization 1 / public 1 / unknown 2 / conflict 1`，**total 7**（互斥完备）；**不写任何表** | `evidence/dry-run-1.json` |
| dry-run #2 | 同上 | 与 #1 **逐字一致**（`DRYRUN_STABLE=yes`） | `evidence/dry-run-2.json` |
| 只读盘点 | `python /tmp/d06_inventory_csv.py ownership-counts.csv`（同一分类器，只 SELECT） | 7 行 + 计数块 | `ownership-counts.csv` |
| apply #1 | `… apply --operator d06-drill --i-understand` | **applied=2, skipped=5, conflict=0**；批次 `f381f90e-0b0a-4571-aa03-b852065a3c6e` | `evidence/apply-1.json` |
| apply #2（重复） | 同上 | **applied=0, skipped=7**；两条 backfill 行 `change_version` 仍为 1 ⇒ **新增/修改 0**（幂等） | `evidence/apply-2.json` + `evidence/ownership-after-apply.txt` |
| 人工修订 | `UPDATE session_ownership SET user_id='d06-carol', change_version=2 WHERE session_id='drill-personal-edit'` | 1 行 | — |
| rollback | `… rollback --batch-id f381f90e-… --operator d06-drill --i-understand` | **reverted=1, conflict=1, skipped=0**；回退批次 `7197e613-00aa-40ef-bc78-58fbdb9ac4b2` | `evidence/rollback.json` |
| 回退后对账 | 只读查询 | 剩余登记：`drill-personal-edit\|d06-carol\|backfill\|2`（**人工修改被保留**）、`drill-public\|public-example\|public\|1`；`drill-personal` 的登记行**被删除** ⇒ 回到「有消息但无归属」的隔离态（**不恢复 fail-open**） | `evidence/ownership-after-rollback.txt` / `evidence/rollback-items.txt` / `evidence/batches.txt` |

### 5.3 与上一包的对账（可重复性佐证）

本包与 `2026-12-15-p0-08-batch1` 用的是**同一批合成会话 id** ⇒ 脱敏 id 与分类分布
**逐项一致**（`b217b80a6a8c`=conflict、`bbe8be617cad`=organization、`67ef8a056b00` /
`bf05e2705ee7`=personal、`5394626ee04f`=public、`a909ba636997` / `989fb1017869`=unknown；
total 7）。⇒ 盘点口径**跨包可复现**。

## 6. 验收矩阵逐项（C01–C06、X01–X02、V13-01/V13-02）

| 编号 | 绑定节点 | 实测 | 结论 |
|---|---|---|---|
| **P0-08.C01** 本人已归属 → 可读、正常续问 | `test_p0_08_acceptance.py::test_c01_owner_reads_and_continues`；`test_session_guard_api.py::TestD06RoleMatrix::test_regular_user_own_session_visible_on_every_operation` | 读 200 / 复制 200 / 导出 200 / 续问 200 | **通过** |
| **P0-08.C02** 普通他人 → 读取、删除、导出均拒绝 | `test_p0_08_acceptance.py::test_c02_foreign_session_blocked_every_endpoint`（chat/doc_qa/wiki_qa 三渠道）+ `test_session_guard_api.py::TestDeleteEndpointOwnership` / `TestExportEndpointOwnership` | 全 403，detail 中性、不回显归属者 | **通过** |
| **P0-08.C03** 历史无主或混合所有者 → 隔离、不自动认领 | `test_p0_08_acceptance.py::test_c03_untagged_and_conflicting_owner_is_isolated` / `::test_c03_usage_or_state_only_session_is_isolated`；本包 `TestD06RoleMatrix::test_regular_user_ownerless_session_denied_and_not_claimed` / `::test_regular_user_mixed_owner_session_detail_copy_continue_export_denied` | 全 403；登记表**不新增**行 | **通过** |
| **P0-08.C04** 全新合法会话 → 服务端绑定当前用户 | `test_p0_08_acceptance.py::test_c04_new_session_bound_to_current_user_then_isolated` / `::test_c04_concurrent_claim_yields_single_owner` | 绑定当前用户；并发只产生一个归属 | **通过** |
| **P0-08.C05** 本人已失权 → 旧结果、引用、下载不可用 | `test_p0_08_c05.py`（7 条：撤权拒绝 / 引用与下载 / 恢复授权 / 权威库不可用 503 / 无法归因隔离 / 仅影响相关回答 / 文档引用隔离） | 全绿 | **通过** |
| **P0-08.C06** 公开副本 → 可读脱敏内容、原件不可达 | `test_p0_08_acceptance.py::test_c06_public_example_is_redacted_and_source_unreachable`；`test_p0_09_t03_public_example.py::TestPublicExampleReadWriteBoundary` | 副本可读且脱敏；原件对他人 403；写/删/续问 403 | **通过** |
| **P0-08.X01** 已登记空会话与遗留无主同测 → 不能自动认领其他会话 | `test_p0_08_acceptance.py::test_x01_registered_empty_and_legacy_untagged_not_claimable` | 乙对两者均 403；登记不变 | **通过** |
| **P0-08.X02** 回填后人工修改再回退 → 保留人工修改并登记冲突 | `test_p0_08_acceptance.py::test_t08_rollback_restores_and_flags_manual_revision`；本包 §5.2 rollback（reverted=1 / conflict=1，`drill-personal-edit` 保留 `d06-carol` v2） | 人工修改保留 + 登记冲突 | **通过** |
| **P0-08.V13-01** 拒绝访问不新增消息、任务或副本；审计按既有规则写入 | 本包 `TestD06V13_01ZeroSideEffect::test_reject_paths_create_no_messages_tasks_or_copies` | 8 条拒绝路径后，`session_message` / `session_token_usage` / `session_query_state` / `analysis_hypothesis` / `evidence` / `session_ownership` 计数**逐项不变**；无 `fork-*` 副本；审计 = 管理员 2 次跨用户动作各 1 条 `SESSION_ACCESS`、普通用户 0 条 | **通过** |
| **P0-08.V13-02** 混合归属列表不暴露他人预览；未知依赖策略未决不签验收 | 前半：`test_p0_08_acceptance.py::test_t03_mixed_owner_previews_never_show_other_owner_content` + 本包 `::test_regular_user_mixed_session_list_shows_only_own_preview`（`BOB-SECRET` 不出现、`alice 的问题` 出现）<br>后半：J08「旧消息缺资产依赖 / 策略变化后恢复授权」的策略**仍未决**（`test_p103_t02_legacy_baseline.py` 已给出 `unknown` 标记口径，但「是否签验收」属 D07/G1 裁决） | 前半**通过**；后半**未决 ⇒ 本轮不签该项验收** | **部分通过（后半不签）** |

## 7. 覆盖率

命令：

```bash
pytest -q -p no:randomly --cov=app --cov-report=term-missing --cov-fail-under=0 \
  app/tests/integration/test_session_guard_api.py app/tests/integration/test_p0_08_acceptance.py \
  app/tests/integration/test_p0_08_c05.py app/tests/integration/test_p0_09_t03_public_example.py
```

| 模块 | Stmts | Miss | Cover |
|---|---|---|---|
| `app/api/v1/session_guard.py` | 58 | 22 | **62%**（见下方说明） |
| `app/services/messages_zh.py` | 356 | 0 | **100%** |
| **合计（两个改动模块）** | **414** | **22** | **94.69% ≥ 80% 门槛** |

⚠️ **`session_guard.py` 的 62% 是**测量归属**问题，不是覆盖缺口**（已取证）：

- 单测探针：只跑 `test_foreign_session_blocked_without_side_channel`（该用例**断言
  403**）⇒ 报告仍把 `raise HTTPException` 所在行（190）列为 missing ⇒ 归属自相矛盾
  （一条直线函数里 `if` 判定行被记为未执行，而其后的一行却被记为已执行）。
- 已执行行集合里**包含**本包新增块（`if isWrite:` 与其 `raise HTTPException(`），
  且新用例对**每条分支**都断言了 HTTP 状态码（200 / 403 / 204）。
- 结论：`pytest-cov`（coverage 7.15.4 + CPython 3.12.14 `sys.monitoring`）在本环境
  对该文件的行归属不可信。**以行为断言为准**：守卫的每条分支都有自动化断言
  （见 §6）。**登记为工具侧疑点 X-5**（不阻塞本包）。

## 8. 未执行 / 外部待验

见 `tasks.md` §「未执行 / 外部待验汇总」（X-1 生产盘点、X-2 治理授权角色、
X-3 公共示例列表入口、X-4 真机非 stub 身份读面）+ 本文件 §7 的 **X-5 覆盖率归属
疑点**。**本包未连生产、未写生产、未切流量、未外发业务内容、未代签验收、未 push。**


## 跨线交互：shadow 回放产物需重冻结（PR #232 integration shard 0）

CI 报 `app/tests/integration/test_v13_a02_shadow_replay.py::test_shadow_replay_matches_recorded_artifacts` 红。
闸门口径：**基线 run（main `b44d1f59`）0 失败 / PR run 1 失败 ⇒ 真实净新增**，非 flake。本地同形状复现。

### 差异（逐字段核对，只有 2 处）

| 场景 | 腿 | 字段 | 旧（main 冻结产物） | 新（本分支） |
|---|---|---|---|---|
| `chat-multi-turn` | **shadow** | turn2 `status` | 200 | **403** |
| `chat-retry` | **shadow** | run2 `status` | 200 | **403** |

连带（同两处的 shadow 腿）：`answerHash` 空串、`cost/tokensUsed/dataRows/sqlPresent/intent` 归零、
`keys` 变 `["detail"]`；`persist-count.csv` 对应两行 `llm_calls 6→3`、`token_usage 6→3`、`sql_reads 3→2`
（**被 403 拦下 ⇒ 该轮不再调模型、不再跑 SQL**）。
**legacy 与 candidate 两条腿一字未变**；其余 5 个场景一字未变（`chat-sync`/`chat-stream`/`chat-cancel`/`doc-qa`/`wiki-qa`）。

### 根因（五步链条，D06 的「管理员写只读」与 A02 的 shadow 写抑制相遇）

1. shadow 模式抑制**消息写入**（业务写入 0）；
2. 但**用量行照写**（A02 设计：计量保留）⇒ `has_records=True`；
3. **管理员身份从不做认领** —— `session_guard.assertSessionOwnership` 的 claim 分支位于 admin 分支**之后**
   （admin 分支直接 `return`）⇒ `registry_owner` 恒为 None；
4. ⇒ `owners={}` ⇒ 命中「**有记录但无任何归属（历史无主）**」；
5. ⇒ D06 新规则：管理员写「非本人独占」的会话 ⇒ **403**（`MSG_SESSION_ADMIN_WRITE_FORBIDDEN`）。

测试身份说明：集成 `client` 夹具走 stub 头，缺省身份是 `DEFAULT_STUB_USER_ID="anonymous"` +
角色 `("user","admin")` ⇒ **chat 场景本来就是管理员在发问**。

### 处置：重冻结产物（不改任何策略、不改 A02 的测试语义）

- **产品无回归**：真实链路（shadow 默认关）里消息带 `user_id` ⇒ `owners={anonymous}` ⇒ 独占 ⇒ 管理员可写。
  403 只出现在 shadow 腿（写抑制 ⇒ 归属不可解析）。
- **A02 的 parity 断言未受影响**：`candidate == legacy`（`differences=[]`）仍然成立；shadow 腿的
  「业务写入 0」结论也仍然成立。变的是 shadow 腿 turn2/run2 的**响应码**。
- 按 A02 提供的重冻结开关（`V13_A02_WRITE_ARTIFACTS=1`）重跑并**逐场景核对差异只有上表 2 处**，
  再提交 `shadow-diff.jsonl` + `persist-count.csv`。

### 证据降级点（登记给 D07 / G1）

shadow 腿的 `chat-multi-turn` / `chat-retry` **不再走完整多轮/重试流程**（第二轮被 403 拦下）⇒
这两处 shadow 证据只覆盖「第一轮 + 被拦下的第二轮」，**不能**当作「shadow 全程与真实同路径」的证据。
若需该证据，须在真实链路（非 shadow）或非管理员身份下另取。**本包不代为补测**（属 A02 归档资产）。

### 本地复跑

```
cd backend && python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v13_a02_shadow_replay.py
```
