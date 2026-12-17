# D04 · P1-07 验证记录（verification）

> 包号：D04 · P1-07　｜　基线：`993e7718`　｜　本包提交：`a61a599a` + `cc51945b`　｜　日期：2026-12-17
> 环境别名：`qa_metadata_test_v13d04` / Milvus `qa_v13d04` / Neo4j `bolt://localhost:7688`
> 所有命令均经 `python3 /tmp/qa_pytest_lock.py`（同机全局互斥，pytest **必须串行**）

---

## 0. 复跑前置

```bash
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v13-d04/backend
source /tmp/d04_env.sh
#   TEST_DATABASE_URL=postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d04
#   MILVUS_DB_NAME=qa_v13d04
#   TEST_NEO4J_URI=bolt://localhost:7688
#   PYTHONPATH=<worktree>/backend   （保证 import 的是本 worktree 的代码）
```

## 1. 起始基线（改动前，绿）

| 套件 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| P1-07 相关单测 | `pytest -q -p no:randomly app/tests/unit/test_model_router.py app/tests/unit/test_embedding_service.py app/tests/unit/test_llm_retry_policy.py app/tests/unit/test_model_gateway_capability.py` | **78 passed** | 0 |
| P1-07 集成 | `pytest -q -p no:randomly app/tests/integration/test_p107_model_gateway.py` | **19 passed** | 0 |

## 2. 本包新增用例（TDD：先红后绿）

### 2.1 路由许可交集（单测）—— `app/tests/unit/test_v13_d04_route_authorization.py`

| 阶段 | 命令 | 结果 |
|---|---|---|
| RED | 同上（`app/services/model_gateway/authorization.py` 尚不存在） | ❌ `ModuleNotFoundError: No module named 'app.services.model_gateway.authorization'`（收集期失败） |
| GREEN | 同上 | ✅ **16 passed** |

覆盖：默认不过滤 / 空名单拒绝外部 / 名单内放行 / 内部模型恒授权 / 不改入参 /
**旧亲和被撤授权**（2 条）/ **软预算只在合规集合降级**（2 条）/
**降级候选过交集**（2 条）/ **rerank·vision 不可用**（3 条）/ 环境上下文（3 条）/
**早期分支顺序不变量 + 登记口径**（7 条，提交 `cc51945b`）。

### 2.2 重试总预算（单测）—— `app/tests/unit/test_v13_d04_retry_budget.py`

| 阶段 | 结果 |
|---|---|
| RED | ❌ `ModuleNotFoundError: app.infrastructure.llm.transient_retry` |
| GREEN | ✅ **12 passed** |

覆盖：总预算 == 2 / SDK 内部层 == 0 / 瞬态重试恰好 1 次 / 429 属瞬态 /
永久错误不重试 / 成功不重试 / 连接错误属瞬态 / 未知异常不重试 /
**应用层 × 客户端层不叠乘（真实调用次数 == 2）** / 抑制开关让位 /
SDK 客户端 `max_retries == 0` + 显式有界超时（OpenAI + Embedding 各 1 条）。

### 2.3 用量对账（单测）—— `app/tests/unit/test_v13_d04_usage_reconcile.py`

| 阶段 | 结果 |
|---|---|
| RED | ❌ `ModuleNotFoundError: app.services.usage_reconciliation_service` |
| GREEN | ✅ **10 passed** |

覆盖：合计 / 留痕行与成功行分开 / NULL 执行号合法 / 单号归并 / 混号不折叠 /
一致判定 / **双计费被识别**（tokenDelta > 0）/ **漏记被识别**（< 0）/
成本舍入容差 / 不给条件不扫全表。

### 2.4 配额并发占用与释放（单测）—— `app/tests/unit/test_v13_d04_concurrency_quota.py`

| 阶段 | 结果 |
|---|---|
| RED | ❌ 收集期失败（模块尚不存在） |
| GREEN | ✅ **4 passed** |

覆盖：不超发（峰值 ≤ limit）/ 持有者取消归还槽位 / 等待者取消不泄漏 /
**被取消的等待者从未发起调用**（⇒ 用量一致）。

### 2.5 早期 LLM-resolution 分支（单测）—— `app/tests/unit/test_v13_d04_route_authorization.py::TestEarlyBranchesAreGated` / `::TestRegisterAuthorizationForDatasource`

> 补 D04.02 的**取证漏判**（详见 `summary.md` §5.6）：供应商风险 / Agent 直调 /
> L4 三条分支在 `_buildPipelineContext` **之前**就解析 LLM 客户端 ⇒ 交集尚未
> 登记 ⇒ 绕过授权闸。修正提交 `cc51945b`。

| 阶段 | 结果 |
|---|---|
| RED | ❌ `AssertionError: assert '_registerAuthorizationForDatasource' in '    async def _handleSupplier360(...'`（用例最初写错了方法名：`_handleSupplier360` **不调 LLM** ⇒ 不需要登记；已改为断言真正解析客户端的两条分支，并**反向**断言「不调 LLM 的分支不引入多余登记」） |
| GREEN | ✅ **+7 条通过**（授权单测 16 → **23 passed**，exit 0） |

### 2.6 路由策略（集成，真实 PG + 完整 API 链路）—— `app/tests/integration/test_v13_d04_route_policy.py`

| 阶段 | 结果 |
|---|---|
| RED | ❌ 5 failed（未授权模型仍被调用 / 撤授权后仍沿用旧亲和 / 预算降级挑到未授权模型） |
| GREEN | ✅ **5 passed** |

覆盖：**空名单 ⇒ provider 调用 0 次**（V13-01）/ **无候选 ⇒ 调用 0 次** /
**撤授权后不得沿用旧亲和**（并断言第 2 轮计量行里**不再出现**旧模型）/
**撤授权且无合规模型 ⇒ 403 且调用 0 次** / **超预算只在合规集合降级**（API 级）。

### 2.7 用量对账（集成）—— `app/tests/integration/test_v13_d04_usage_reconcile.py`

| 阶段 | 结果 |
|---|---|
| RED | ❌ 收集期失败（模块与迁移尚不存在） |
| GREEN | ✅ **5 passed**（+ 1 条取证型 CSV 输出用例） |

覆盖：**账本 token 合计 == 响应报告值**（正常路径）/ **执行号已挂且同一轮只有一把号** /
**第二轮是新号**（两轮不混）/ **chat 的调用不冒领 wiki 账本** /
**降级路径账本仍一致且失败尝试有留痕**。

## 3. 回归（改动后，绿）

| 范围 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 本包全部单测 | `pytest -q -p no:randomly app/tests/unit/test_v13_d04_*.py` | **50 passed**（早期分支修正后：授权 23 + 重试 12 + 对账 10 + 并发 4 + 1 = 50） | 0 |
| 本包全部集成 | `pytest -q -p no:randomly app/tests/integration/test_v13_d04_*.py` | **11 passed** | 0 |
| 早期分支修正后回归 | `pytest -q -p no:randomly test_v13_d04_route_authorization.py test_chat_service.py test_agent_loop_security.py test_agent_loop_final_sql.py test_v13_d04_route_policy.py test_v13_d04_usage_reconcile.py test_p107_model_gateway.py test_chat_api.py` | **251 passed** | 0 |
| 路由/计量/chat 集成回归 | `pytest -q -p no:randomly test_p107_model_gateway.py test_v13_d04_route_policy.py test_v13_d04_usage_reconcile.py test_chat_api.py test_chat_model_routing_fallback.py test_token_usage_service.py test_model_config_api.py` | **78 passed** | 0 |
| LLM/路由/重试 单测回归 | `pytest -q -p no:randomly test_chat_service.py test_report_templates.py test_research_model_selection.py test_research_agent_ports.py test_llm_client.py test_llm_streaming.py test_llm_concurrency_manager.py test_fallback_backoff.py test_multi_step_retry.py test_nl2sql_transient_retry.py test_embedding_service.py test_embedding_provider_factory.py test_llm_retry_policy.py test_model_router.py test_model_gateway_capability.py` | **421 passed** | 0 |
| 格式检查 | `git diff --check` | 无输出（无空白错误） | 0 |
| 静态检查 | `ruff check`（仅本包新增文件） | All checks passed! | 0 |
| 迁移 | `alembic upgrade head` | `alembic_version = 0217` | 0 |
| 迁移落库自证 | `information_schema.columns` / `pg_indexes` | `session_token_usage.execution_id` = `uuid / NULLABLE`；索引 `idx_session_usage_execution` 存在 | 0 |

⚠️ `alembic check` 在本包之后仍报 **New upgrade operations detected**，但
**逐条都与本包无关**（`procurement_chase_decision` / `procurement_chase_draft` /
`procurement_chase_line` 的可空与注释、`entity_mapping` / `feature_definition`
的 FK、`procurement_object_reconciliation_journal` 表）——**没有一条涉及
`session_token_usage` / `execution_id`** ⇒ 本包的迁移与 ORM **一致**。
该漂移属**既有**状态（其他包域内），登记给 D07 / 批次门禁，本包**不修**
（修它会越界改动他人子系统的 schema）。

⚠️ **未执行**的全量后端套件：未跑（耗时 + 同机其它线占用 pytest 锁）。
本包的改动面集中在「模型路由 / LLM 客户端 / 计量」，上表两组回归已覆盖
其直接依赖与直接消费者；**全量门禁由批次统一执行**。

## 4. §4 验收矩阵逐项结论

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 | 本包结论 | 绑定节点 |
|---|---|---|---|---|---|
| **P1-07.X01** | 同一请求命中旧亲和模型但授权已撤 | 排除旧模型，无许可时受控拒绝 | 复验 | ✅ **通过**（单测 2 条 + 集成 2 条） | `test_v13_d04_route_authorization.py::TestAffinityIsRejudged`；`test_v13_d04_route_policy.py::TestAffinityRevocation` |
| **P1-07.X02** | 超预算且最便宜模型禁止外发 | 软预算仅在合规集合降级，硬配额耗尽不调用 | 复验 | ✅ **通过**（软预算部分：单测 2 条 + 集成 1 条）／⚠️ **硬配额部分**：编排 run 级预算由行锁串行判定，本包**未改**该子系统 ⇒ **外部待验**（A02 / D05 域内） | `test_v13_d04_route_authorization.py::TestBudgetDegradationStaysAuthorized`；`test_v13_d04_route_policy.py::TestBudgetDegradationWithinAuthorizedSet` |
| **P1-07.X03** | 超时、限流、永久错误各一次 | 仅瞬时错误有限重试，记录实际调用次数 | 复验 | ✅ **通过**（503 / 429 各重试 1 次；401 一次都不重试；总尝试 == 2；无叠乘） | `test_v13_d04_retry_budget.py::TestClientLevelBoundedRetry`、`::TestNoRetryMultiplication` |
| **P1-07.X04** | 并发争用最后配额后取消 | 不超发，释放占用并保持用量一致 | 复验 | ✅ **通过**（4 条单测） | `test_v13_d04_concurrency_quota.py` |
| **P1-07.X05** | 同维不同模型和不同维度各换一次 | 旧索引不混入新空间，候选失败可恢复 | 复验 | ✅ **已有证据**（沿用 0214 `embedding_identity`：`model-mismatch` / `index-run-missing` 均 fail-closed）＋**需 B01 重建证据**（换版走新索引）⇒ **外部待验** | `test_p107_model_gateway.py::TestEmbeddingVersionBinding`（沿用 P1-07 批 2）；重建由 B01 / D07 |
| **P1-07.X06** | 流式已出首段再失败 | 不重复输出，不重复计费 | 复验 | ✅ **已有证据**（沿用批 2：已出 token ⇒ 不降级、记 `answer_stream_failed` 0 token）＋**本包补**「客户端层只重试建流、不重试已产出 chunk」 | `test_p107_model_gateway.py`（沿用）；`app/infrastructure/llm/openai_client.py::completeStream` |
| **P1-07.X07** | 重排和视觉均未配置 | 明确能力不可用，不偷偷调用外部模型 | 复验 | ✅ **通过**（单测 3 条：rerank / vision / 能力优先于授权） | `test_v13_d04_route_authorization.py::TestCapabilityUnavailable` |
| **P1-07.X08** | 失败一次后成功再重放记录 | 实际尝试可追踪，账单不重计，日志无敏感正文 | 复验 | ✅ **通过**（失败留痕 `fallback_*` + 账本 == 报告值（tokenDelta == 0）；密钥卫生沿用批 2 两条） | `test_v13_d04_usage_reconcile.py::TestFailedAttemptIsAuditedNotDoubleCounted`；`test_p107_model_gateway.py::TestSecretHygiene`（沿用） |
| **P1-07.V13-01** | 未授权外部请求 0 次，同能力降级，重试有界 | 记录输入、期望及实测差异 | 本轮取证 | ✅ **通过**（provider 替身计数 == 0；同能力降级沿用批 2；重试上限 == 2） | `test_v13_d04_route_policy.py::TestNoUnauthorizedExternalCall`；`test_v13_d04_retry_budget.py` |
| **P1-07.V13-02** | 断流与失败有记录，计费成功调用无漏记或双计 | 记录输入、期望及实测差异 | 本轮取证 | ✅ **通过**（账本 token 合计 == 响应报告值，差 0；失败尝试有留痕行；执行号已挂） | `test_v13_d04_usage_reconcile.py::TestLedgerMatchesReportedUsage` |

### 4.1 实测差异记录（V13-01 / V13-02）

| 项 | 期望 | 实测 | 差异 |
|---|---|---|---|
| V13-01 未授权外部请求次数 | 0 | **0** | 无 |
| V13-01 同能力降级 | 降级到同能力模型，跨能力禁止 | 同能力降级成功（200）；跨能力用例沿用批 2 通过 | 无 |
| V13-01 重试上限 | 一次逻辑调用总尝试 ≤ 2 | **2**（SDK 0 × 客户端 2 × 应用 1） | 无（修复前为 6） |
| V13-02 断流/失败留痕 | 有行 | `failed_*` / `fallback_*` / `answer_stream_failed` 三类均**有行** | 无 |
| V13-02 成功调用记账 | 不漏记、不双计 | 账本 token 合计 − 报告值 = **0**（正常路径与降级路径均是） | 无 |

## 5. 逐项「已有证据 / 仅补测 / 需修改 / 外部待验」

见 `tasks.md`（逐条登记）。摘要：

- **需修改**（本包落地）：许可交集下沉路由层、旧亲和与降级重新判定、
  SDK 内部重试层关闭 + 显式超时、客户端层有界重试与应用层不叠乘、
  迁移 0217 + 计量挂执行号、对账服务。
- **仅补测**：并发闸的占用与释放（实现本已正确）。
- **已有证据**：能力契约、显式模型闸、失败路径计量、Embedding 身份绑定、
  密钥卫生、跨能力禁止降级。
- **外部待验**：① doc_qa / wiki_qa / 研究 / 报表 的受控判定（入口无 `datasourceId`）；
  ② 编排硬配额（run 级预算，A02 / D05 域内）；③ 向量换版重建（B01）；
  ④ 生产灰度下的真实 provider 调用计数（D07 / 发布负责人）。

## 6. 覆盖率说明

本包新增代码的**行为**由上述 43 条单测 + 11 条集成用例逐条覆盖
（授权交集 / 重试预算 / 对账 / 并发四组）。**行覆盖率数字本轮未产出**
（未配置 `pytest-cov` 的定向覆盖率跑）⇒ 记「未测项 + 原因 + 复跑命令」：

```bash
cd backend && source /tmp/d04_env.sh
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  --cov=app.services.model_gateway --cov=app.services.model_router_service \
  --cov=app.services.llm_retry_policy --cov=app.services.token_usage_service \
  --cov=app.services.usage_reconciliation_service \
  --cov=app.infrastructure.llm.transient_retry --cov=app.infrastructure.llm.openai_client \
  app/tests/unit/test_v13_d04_route_authorization.py \
  app/tests/unit/test_v13_d04_retry_budget.py \
  app/tests/unit/test_v13_d04_usage_reconcile.py \
  app/tests/unit/test_v13_d04_concurrency_quota.py
```

⚠️ 仓库既有 80% 门槛由 P0-06 门禁统一裁决，本包**不单跑**覆盖率门禁
（避免与批次判据文件冲突）。

## 7. 脱敏与证据位置

- 测试库：`qa_metadata_test_v13d04`（可销毁）；表 `session_token_usage` /
  `wiki_token_usage` / `llm_config` / `data_source`。
- 证据文件：本目录 `route-policy.csv` / `usage-diff.csv` / `reject-tests.md`
  + `tasks.md` / `design.md` / `baseline.md` / `rollback.md` / `summary.md`。
- **脱敏**：本包所有证据**不含**任何密钥、连接串口令、业务数据正文；
  `reject-tests.md` 中的示例只出现模型名与错误文案；
  数据库口令只存在于本地 `/tmp/d04_env.sh`（**不入库**）。
- 业务源：Oracle **只读**、本包**未连**；无外发。
