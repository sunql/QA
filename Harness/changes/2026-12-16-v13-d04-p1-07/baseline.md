# D04 · P1-07 模型路由与用量对账 —— 起始基线（baseline）

> 包号：D04 · P1-07　｜　分支：`feat/v13-d04-p1-07`　｜　基线 commit：`993e7718`（origin/main）
> 本包代码提交：`a61a599a` + `cc51945b`（未 push；合并由负责人执行）
> 日期：2026-12-17　｜　责任边界：**公共路由 + 计量能力**（Chat 编排归 A02；向量重建归 B01；跨线验收归 D07）

---

## 1. 环境别名与数据版本

| 项 | 值 |
|---|---|
| 工作区 | `/Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system/.worktrees/v13-d04` |
| 分支 | `feat/v13-d04-p1-07`（基于 `origin/main` = `993e7718`） |
| 测试库 | `qa_metadata_test_v13d04`（`postgresql+asyncpg://qa_user:***@localhost:5433/qa_metadata_test_v13d04`） |
| Milvus 库 | `MILVUS_DB_NAME=qa_v13d04`（共享 Milvus，**不** drop `default` 库集合） |
| Neo4j | `TEST_NEO4J_URI=bolt://localhost:7688`（**不**碰 7687） |
| 迁移 head | `0216`（本包新增 `0217` ⇒ 合并前需与批次主控核对编号） |
| 数据版本 | `alembic upgrade head` 由 `_ensureSchema()` 在集成夹具里自动执行 |
| 串行约束 | 所有 pytest 经 `python3 /tmp/qa_pytest_lock.py`（fcntl 排他锁） |

⚠️ **本 worktree 没有 `backend/.env`**：数据库口令从主检出 `backend/.env` 的
`DATABASE_URL` 抄取、库名换成本包的 `qa_metadata_test_v13d04`；
`SECRET_KEY` 由 `backend/app/tests/conftest.py` 在导入前无条件覆盖为临时
Fernet 密钥（**不**读也不改真实密钥）。

## 2. 前序成果（直接复用，未重复实现）

| 来源 | 复用的东西 |
|---|---|
| `Harness/changes/2026-12-15-p1-07-batch2/`（P1-07 批 2） | 能力类型（`llm_config.capability_type`，迁移 0214）、受控数据判定（`model_gateway/sensitivity.py`）、Embedding 身份绑定（`model_gateway/embedding_identity.py`）、失败路径计量（`chat_usage._recordFailedUsage`）、密钥脱敏（`infrastructure/security/redaction.py`） |
| `Harness/changes/2026-12-16-v13-a01-p1-02/` | 统一知识检索入口适配（默认关） |
| `Harness/changes/2026-12-16-p101-execution-id-entries/` | 执行号载体（`execution_recorder.beginExecution` / `currentOrNewExecution`）、Chat/Agent/API 三入口带 `executionId` |
| `Harness/changes/2026-12-16-v13-b01-p0-02/` | 真实 Milvus 发布/恢复（向量换版走新索引） |

## 3. 起始状态：实测到的缺口登记

> 全部来自**本包自己的取证**（读码 + 跑基线），不是引用旧文档。

### G01 —— 许可交集**不在路由层**（D04.02 的根因）

- 受控数据授权闸此前**只**接在 `chat_service._buildPipelineContext` 一处
  （`app/services/chat_service.py`）。
- `ModelRouterService.selectModel` / `selectFallbackModel` **自身不做交集** ⇒
  凡是直接调路由器的链路都拿不到这道闸。实测调用点共 6 处：

| 调用点 | 有 datasource 上下文？ | 能力闸 | 受控授权闸 |
|---|---|---|---|
| `chat_service.py:1182`（chat 主链路） | 有 | 有（路由器内） | 有（**入口侧**过滤） |
| `chat_l4.py:239`（L4 Agent 循环） | 取 LLM 时**还没有** ds | 有 | **无** |
| `report_template_service.py:471`（报表摘要） | 无 | 有 | **无** |
| `rag_qa_service.py:215`（doc_qa） | 无（`DocQaRequest` 无 `datasourceId`） | 有 | **无** |
| `wiki_qa_service.py:203`（wiki_qa） | 无 | 有 | **无** |
| `research_agent_model_resolution.py:137`（研究） | 无 | 有 | **无** |

⇒ 「受控数据不得发给未授权外部模型」此前**只在一条链路上成立**。

### G02 —— 「指定模型 / 旧亲和 / 降级」三条路径未**统一**重新判定

- 显式指定 `modelId`：走 `chat_service` 的显式分支（能力闸 + 授权闸）⇒ 已有。
- 旧亲和：`ModelRouterService.selectModel` 的亲和分支在**能力过滤之后**取
  `priorModelId`；授权过滤**根本不在路由器里** ⇒ 撤授权的旧亲和模型
  （若其它闸放行）可能被沿用。
- 降级：`selectFallbackModel` 与选主模型**共用能力池**，但**没有**授权交集。

### G03 —— 重试总预算**叠乘**（D04.03 的根因）

实测（`backend/app/infrastructure/llm/`）：

| 层 | 实测值 | 来源 |
|---|---|---|
| OpenAI SDK 内部重试 | `max_retries` **默认 2** ⇒ 每次 `create()` 最多 3 次真实 HTTP | 未传参 ⇒ SDK 默认 |
| SDK 默认超时 | `read/write/pool = 600s` | 未传 `timeout` ⇒ SDK 默认 |
| 应用层重试 | `RETRY_MAX_ATTEMPTS = 2`（tenacity，退避 1s~4s） | `app/services/llm_retry_policy.py` |

⇒ **一次逻辑调用最多 3 × 2 = 6 次真实 HTTP 请求**（429 风暴下成倍放大），
真实调用次数与成本都不可预测。`app/config.py` 里**没有**任何 LLM 超时/重试旋钮。

### G04 —— 计量流水**没有执行号**（D04.04 的根因）

`session_token_usage` 只有 `session_id`，**没有 `execution_id`** ⇒ 一轮对话
产生的多条计量行（plan / sql / chart / answer / 降级 / 失败留痕）无法归并到
「哪一次执行」，对账只能靠时间窗猜。
（`session_message.execution_id` / `evidence.execution_id` 自迁移 0210 起就有。）

### G05 —— 计量**缺口**（沿用 P1-07 批 2 的 `metering-coverage.csv`，本包复核）

无计量的 LLM 调用链（5 条）：研究步骤 SQL 生成、特征规则解析、数据质量规则
生成、导入增强、本体发现候选生成；另有文档向量化与查询向量写入两条 embedding
链也无计量。

### G06 —— 能力词表里有、**入口不存在**（不虚报接入）

- **rerank**：全仓无调用入口；
- **vision**：无**独立**入口（图片走 OCR sidecar；vision 是 chat 池超集）。

### G07 —— 亲和窗口按**计量行数**计

`TokenUsageService.getSessionTurnCount` 数的是 `session_token_usage` 的**行数**，
而一轮 chat 会落 4 行（plan / sql / chart / answer）⇒ 默认窗口
`sessionAffinityTurns=3` 在**一轮**之后即失效。
⇒ 不是缺陷（是口径事实），但**任何依赖亲和的用例都必须把窗口放大**
（本包的 X01 集成用例即因此把窗口设为 100）。已登记，供 A02 参考。

## 4. 起始验证（基线跑通记录）

```bash
cd backend
source /tmp/d04_env.sh
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_model_router.py \
  app/tests/unit/test_embedding_service.py \
  app/tests/unit/test_llm_retry_policy.py \
  app/tests/unit/test_model_gateway_capability.py
# → 78 passed（exit 0）

python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_p107_model_gateway.py
# → 19 passed（exit 0）
```

⇒ 基线绿，本包的改动可以与「既有失败」区分开。

## 5. 与其它包的边界（不改他人接口）

| 包 | 边界 | 本包做法 |
|---|---|---|
| A02（Chat 编排 / 执行号） | `chat_service.py` / `chat_usage.py` / `chat_stream_*.py` / `execution_recorder.py` 由 A02 主导 | 本包**只在** `chat_service.py` 增加「登记 / 清理许可交集上下文」两处调用；**不改** A02 的执行号/幂等/取消逻辑；`execution_recorder` **零改动** |
| B01（向量发布 / 恢复） | 向量换版走新索引 | 本包**不碰** Milvus 发布链；Embedding 身份判定沿用 0214（`embedding_identity.py`），本包**零改动** |
| D07（跨线联验） | 汇总与放行 | 本包交 `route-policy.csv` / `usage-diff.csv` / `reject-tests.md` + 可重跑命令 |

⚠️ **本包刻意不改路由器的公开签名**（`selectModel(configs, prompt, ctx)` /
`selectFallbackModel(configs, excludeId)`）：仓内有**十余处测试替身**实现了
这两个方法（``def selectModel(self, configs, prompt, ctx)``），加参数会让
所有替身立刻失效（替身形状 ≠ 生产形状）⇒ 许可交集改用 **ContextVar**
（`model_gateway/authorization.py`）承载。
