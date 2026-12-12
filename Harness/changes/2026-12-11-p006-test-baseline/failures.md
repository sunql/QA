# P0-06 T1 失败面台账（2026-12-11）

> 方法：本地真实 PG（5433/qa_metadata_test + 4 个隔离库 p006s0..3）+ Neo4j 7688；
> 分片用仓内 `app/utils/ci_shard`（路径稳定哈希，与 CI 同款）；
> 失败归因判据 = 日志现象 + 涉及模块（**不用 git stash 做基线**——共享 stash 栈不可靠）。

## 0. 结论摘要

| 类别 | 数量 | 状态 |
|---|---|---|
| **D1 编排 pause_code 约束漏同步** | 15 用例 | ✅ **已修**（迁移 0204，`0652b4df`） |
| **D2 编排集成测试身份夹具缺失** | 15 用例 | ✅ **已修**（`e2b63fd5`） |
| **D3 孤儿测试树 `backend/tests/`（10 文件）** | 10 文件 | ⏳ **待处置**（本文件 §3，最高价值发现） |
| **B-1 模型服务不在线** | 抽样确认 | ⏳ 待 T2 |
| **B-2 结构性错配（假定空表）** | 待 integration 名单 | ⏳ 待 T3 |
| **B-3 残留（Milvus/向量）** | 待 integration 名单 | ⏳ 待 T4 |

## 1. D1（生产级缺陷，已修）

**现象**：15 个编排集成用例红（6 failed + 9 errors）；runner 写暂停态时
`asyncpg.exceptions.CheckViolationError: new row for relation
"agent_orchestration_run" violates check constraint "ck_agent_orchestration_run_pause_code"`
⇒ run 永远卡 RUNNING ⇒ 租约过期被新 worker 领起 ⇒ 再崩 ⇒ **无限重试循环**。

**根因**：0202 给 `PauseCode` 加了 `IDENTITY_UNRESTORABLE`（编排身份不可还原 ⇒
暂停 run），**没同步进 0135 建的 `pause_code` CHECK 约束**（8 个旧码）。

**修法**：迁移 **0204** 放宽约束（0202 已上生产不能改）+ ORM `CheckConstraint`
同步 + downgrade 先清该码的行。生产需随下一批发 0204。

**教训**：Python 枚举加值必须同步 DB CHECK 约束——PG 约束是最后一道网，它替我们
抓到了这个潜伏在生产里的缺陷。⇒ 进代码评审清单。

## 2. D2（测试夹具，已修）

**现象**：同上 15 个用例；修复 D1 后变成 `pause_code == 'IDENTITY_UNRESTORABLE'`
而非业务码（如 AMBIGUOUS）。

**根因**：0202 起编排 runner 必须能还原 run.created_by 的身份，**还原不出 ⇒ 暂停**。
集成测试造的 run 用桩身份（`created_by="tester"` / 请求头 `acceptance-*`），
库里无对应 users 行 ⇒ runner 一开始就暂停 ⇒ 业务断言走不到。

**修法（不动生产语义）**：新增 `app/tests/_orchestration_identity_support.ensureUser`，
在测试库里补真实 users 行。**角色与部门必须一起补**——桩认证（`getCurrentUser`）
在**请求头命中 DB 用户**时改用 **DB 里的 roles/departments**（请求头被丢弃）⇒
只建用户会把 admin 降级（审计 API 403）、owner ACL 也判不过（profile 创建 403）。

**验证**：编排集成 7 套件 51 passed。

## 3. D3 孤儿测试树（待处置，**最高价值发现**）

`backend/tests/` 下有 **10 个测试文件**（2026-09-29 的旧位置，从未迁移）：

```
backend/tests/unit/  test_chained_step_plan / test_formula_parser_cte /
                    test_kpi_match_cache / test_llm_client_tool_calling /
                    test_nl2sql_prior_cte / test_nl2sql_prompt_template /
                    test_nl2sql_validate_plan_cte / test_oracle_adapter_keys
backend/tests/integration/  test_chat_l4_agent / test_l4_agent_loop
```

**问题**：
1. **CI 不跑**：ci.yml 只扫 `app/tests/unit` 与 `app/tests/integration`；
2. **常规 pytest 也不跑**：`testpaths = ["app/tests"]`；
3. **import 是仓库根相对**（`from backend.app.domain...`）⇒ 只能在仓库根跑，
   从 `backend/` 跑直接 ImportError；
4. **8 个是唯一副本**（`test_kpi_match_cache` / `test_llm_client_tool_calling` 在
   主树有同名副本，其余 8 个没有）⇒ 被测模块
   （chained_step_plan / formula_parser_cte / nl2sql CTE 三件套 / oracle adapter keys）
   **至今零回归保护**。

**实测（从仓库根跑）**：45 passed / 6 failed（第一批）+ 29 passed / 14 failed（第二批）
⇒ **20 个用例与当前代码漂移**，两种可能：① 陈旧期望（代码有意改过，测试没跟）；
② ** unnoticed 回归**（代码改了没人发现）。逐条判定不能批量迁移。

| 失败用例 | 现象 | 判定（逐条实测） |
|---|---|---|
| `test_chained_step_prior_cte_render` | 期望 `WITH ratio_cte AS` | **陈旧期望**：实现已**有意**改为 WITH-less 片段（`chained_step_plan.render_prior_cte` docstring 明写"消费者自己拼一个 WITH"） |
| `test_oracle_adapter_returns_lowercase_keys` | `TableAclUnavailable: 缺少数据访问身份（RequestScope）` | **陈旧夹具**：数据表权限批次后 Oracle adapter 走表 ACL 守卫（fail-closed），测试未设 scope ⇒ 须补 `setScope(system)` |
| `test_generate_sql_*`（4 个 prior_cte） | `Nl2SqlError: 无法生成有效的查询 SQL` | **陈旧夹具**：根因是 `SimpleNamespace` 假 model config 缺 `temperature`（代码改从 ModelConfig 读） |
| `test_kpi_match_cache`（3 个） | `_FakeSession has no attribute 'new'` | **陈旧夹具**：假 session 缺 SQLAlchemy `new()` |
| `test_kpi_match_cache`（1 个 `DID NOT RAISE RuntimeError`） | 期望 hasCode 未 warmUp 时抛错 | **陈旧期望**：实现已**有意**改为返回 False 降级（`kpi_match_cache.hasCode` docstring 明写"降级到 LLM 流水线，不阻断用户"） |
| `test_llm_client_tool_calling` | `SimpleNamespace has no attribute temperature` | **陈旧夹具**：同上（假 model config 缺字段） |

⇒ **20 个失败全部是「夹具/期望漂移」，无隐藏回归**。但结论不是「可以无视」——
它们覆盖的模块（CTE 链式、formula parser、prior CTE 注入、Oracle adapter 键、
KPI 缓存、LLM 工具调用）**至今零回归保护**，而本次 D1/D2 两个缺陷正好是
「语义变了但没人发现」的同类。⇒ 建议迁移（修夹具）而不是删除。

**处置建议（待裁决）**：
- 把 10 个文件迁进 `backend/app/tests/{unit,integration}/` + import 改 `app.*`
  ⇒ 重新纳入 CI 分片；
- 迁入前逐个判定那 20 个失败：是**改期望**（陈旧）还是**改代码**（回归）——
  这一步需要人判断，不能机械迁移；
- 或者：判定成本高于收益时，**明确记录「这 10 个文件已废弃」**并删除（避免
  "看起来有测试、实际没人跑"的假象）。二者都比现状好。

## 4. B-1 / B-2 / B-3（integration 普查结论）

**普查方法**：backend/app/tests/integration 按 `ci_shard` 路径哈希分 4 片，
每片一个独立测试库 `qa_metadata_test_p006s{0..3}`（已迁移到 0204）。
⚠️ 两处**方法论纠错**（见 §5-5、§5-6）：只设 `TEST_DATABASE_URL` 不设
`DATABASE_URL` 会让依赖 app 会话工厂 / alembic 链的用例指向 dev 库 ⇒ 伪失败；
4 片并行会**抢同一个 Milvus** ⇒ 5 分钟超时崩溃。

### 已确认的真实失败（用正确 env 复跑逐条验证）

| 类别 | 文件 | 数量 | 现象 | 处置 |
|---|---|---|---|---|
| **B-2**（假定空表 vs seed 5 类 ERP） | `test_knowledge_compiler_reconcile.py` | 3 | `reconcile 不得改动 PG 业务数据 assert 6 == 1`（期望 1 实得 6 = 5 个 seed ERP 类 + 1） | **T3**：改相对断言（记基线行数比差值），不是清库 |
| **B-3**（Milvus 向量残留） | `test_ontology_reconcile_sync.py` | 8 | `assert 7 == 2` / `assert 5 == 0` —— 与 11-19 归因的**数字逐字吻合**（种子 5 + 自建 2） | **T4**：独立 collection 命名空间 + setup 只清自己前缀 |
| **B-1**（模型/召回降级连锁） | `test_multistep_global_filter.py` | 3 | `服务内部错误` + `assert 'query' == 'multi_step'`（多步降级成单查） | **T2**：mock/真实分离 |
| **陈旧夹具**（schema 约束演进） | `test_chat_l1_routing.py`、`test_evidence_metric_result.py` | 6 | `NotNullViolationError: null value in column "business_object.header_class_id"` —— 该列现已 NOT NULL，测试造数据不带它 | 修夹具（补 header_class_id） |
| **伪失败**（普查 harness 缺 `DATABASE_URL`） | `test_alembic_0098/0099/0102/0104/0132`、`test_backfill_kpi_id_mapping.py` | ~10 | 复跑（两个 env 都指测试库）**全部通过** | 已排除，不修 |
| **并行争用**（4 片共用 Milvus） | shard0 / shard2 | — | 5 分钟 pytest 超时取证栈落在 `pymilvus wait_for_creating_index` | 普查方法论：**Milvus 相关用例必须串行** |

### 待 T2 定位的 B-1 影响面

`embeddingClient` 只在 5 个测试文件里出现（`app/tests/_orchestration_support.py`、
`test_embedding_provider_factory.py`、`app/tests/integration/conftest.py`、
`test_agent_orchestration_acceptance.py`、`test_semantic_release_api.py`）⇒
多数已在 conftest 统一 mock；真正连端点的集中在**多步/召回链路**那几个。

## 4.1 补充：并行争用的教训（写入 T4 的验收）

- **B-1**：本地 embedding（11434）/ oMLX（507）不在线 ⇒ 依赖向量化的用例报
  「Embedding 调用失败: Connection error」⇒ 召回走降级路径 ⇒ 断言连锁失败。
  → T2（mock/真实分离）
- **B-2**：用例假定 `ontology_class` 为空，而测试库已 seed ERP 采购类 ⇒ 期望
  0/2/1 实得更多。→ T3（相对断言）
- **B-3**：Milvus 向量残留 ⇒ 期望条数实得更多。→ T4（命名空间隔离）

（integration 4 分片名单收尾后回填本节。）

## 5. 执行纪律（本次踩到的坑，进 T2）

1. **空参数 ⇒ pytest 回落到 testpaths 收全树**（CI 明令禁止的假绿陷阱）：
   zsh 没有 `mapfile` ⇒ 传参数组为空 ⇒ pytest 收了整个 `app/tests`（10242 用例）
   ⇒ 又慢又可能假绿。⇒ 本地跑分片用 `tr '\0' '\n' | xargs`（或显式 bash）。
2. **本地跑全量 unit 不可行**：10242 用例，4 片并行在本机（+docker 栈）8 分钟只
   3% ⇒ 全量约 4 小时。CI 单片 14 分钟是**独占 runner** 的数。⇒ 普查靶心放
   integration；unit 侧用采样 + CI 兜底。
3. **子 agent 死后留孤儿进程**：T1 agent 死后留下一个跑了 55 分钟 CPU 的全量
   pytest，与后续测试抢同一个 TRUNCATE 库 ⇒ 假失败。⇒ 派发长跑任务要记录 PID，
   回收时先杀孤儿。
4. **全量普查不要与其它测试并发**（TRUNCATE 争用）。
5. **隔离库要同时设 `TEST_DATABASE_URL` 和 `DATABASE_URL`**：只设前者时，
   依赖 app 会话工厂 / alembic 链 / backfill 脚本的用例会指向 dev 库 ⇒ 伪失败
   （本次误判了约 10 个）。CI 侧两者都设，本地普查必须照抄。
6. **跑长任务时不要切换 `/model`**：正在运行的 subagent 会带着**旧的模型名**发请求
   ⇒ API 返回 `400 The supported API model names are ..., but you passed ...` ⇒ agent
   直接死亡（本次 T2/T3/T4 与 T5 两个 agent 因此各死一次）。切模型前先等长任务结束，
   或切完再派新任务。
7. **Milvus 相关用例不能并行**：Milvus 是全局共享资源（collection 不按测试库隔离），
   4 片并行 ⇒ 建索引互等 ⇒ 5 分钟超时崩溃（shard0/shard2 复现）。⇒ Milvus 用例
   必须串行，或先做命名空间隔离（T4）才谈并行。


## 6. integration 既有红清理（2026-12-11 续，用户裁决「继续清」）

判据：**net-new 已能挡新增**，但 `absolute` 要求核心集合零红 ⇒ 需清既有红。
清理按「同一根因批量修」而非逐条，根因分类如下（复用性最高）。

### 6.1 五类根因（按出现频率）

| 类别 | 症状 | 修法 | 出现 |
|---|---|---|---|
| **S1 seed 基线** | `assert 48 == 8` / `assert 6 == 1` / `assert 2 == 20` | 断言相对基线（先读 id/count），列表断言过滤基线行 | wiki_coverage(14)、wiki_relation(2)、ontology_api(2)、ontology_drift(2)、seed_entity_mapping(1) |
| **S2 类名冲突** | `Key (class_name, version)=(Supplier, 1) already exists` / `422` | 测试类改用非 seed 名称（如 `SupplierProfile`） | ontology_api(2)、ontology_unified_id(1)、data_quality_api(2) |
| **S3 `getSettings` lru_cache** | 鉴权测试匿名请求 200（期望 403） | `monkeypatch.setenv(...)` 后 **必须** `getSettings.cache_clear()` | kpi_catalog、wiki_structure、wiki_conflict（**假绿**，比红更危险） |
| **S4 follow-up state 作用域** | `assert 'query' == 'multi_step'`（降级成单查） | `_saveQueryState(userId=None)` 写 `is_stub=True` ⇒ `_loadQueryState` 排除 ⇒ 必须传真实 `userId`/`user` | chat_follow_up_cascade(8)、multistep_global_filter(3) |
| **S5 陈旧契约** | 错误码 403→401、文案追加「治理优化」、只读语句 ALTER SESSION→SET TRANSACTION、pathlib→pathlib._local、L4 cost 单价改调用方传入 | 按**当前**行为更新断言；无法断言则报告 | mcp_auth(1)、chat_stream(2)、datasource_pool(2)、ci_conftest_chain(2)、chat_service_stream(2) |

### 6.2 平台/环境差异（CI-only，本地必绿）

| 差异 | 影响 | 修法 |
|---|---|---|
| Python 3.13 拆 `pathlib._local` | `__module__` 断言 | 按模块根名 `split(".")[0]` |
| Linux `tmp_path` 在 `/tmp` | 「不含 /tmp」断言 | 断言「路径 == 传入的 dump」 |
| CI 凭据 ≠ 本地凭据 | 密码字面量断言 | 从 DSN 解析真实口令 |
| CI 无 MinIO / 无 live model | artifact 测试、发布链路 | 环境红白名单（`ci-known-flaky-tests.json`） |

### 6.3 执行纪律（本轮踩到的）

1. **同一测试库不能并发跑**：两个 pytest ⇒ PG 死锁（本会话踩了 3 次）。
   派 agent 与自己做验证必须**串行**，或各用独立库（`qa_metadata_test_<suffix>`）。
2. **CI concurrency `cancel-in-progress: true`**：连续 push 会取消上一次 run
   ⇒ 拿不到可信结果。**一次推完，等它跑完再推下一次**。
3. **job 日志要 `gh api ... --allow-escape-sequences`**：`gh run view --log` 慢，
   `gh api repos/<o>/<r>/actions/jobs/<job_id>/logs` 加该 flag 才落盘。

### 6.4 进度

| 批 | 内容 | 状态 |
|---|---|---|
| 1 | wiki_coverage(14) + wiki_relation(2) | ✅ `9a9c5b09` |
| 2 | mcp_auth(5) + main.py 内层 path | ✅ `aaaa9b67` |
| 3 | ontology_api(4)+unified_id(1)+business_object_registry(3)+chat_follow_up_cascade(8) | ✅ `0a8fabe1` |
| 4 | 3 处鉴权假绿（getSettings 缓存） | ✅ `5caf372f` |
| 5 | unit 17 红 + CI-only 5 红 | ✅ `444034f5` / `4b2255dc` |
| 6 | 第二轮 8 个陈旧夹具（S6–S12） | ✅ `e3b4448e` |
| 7 | CI run 48801447974 的 5 个剩余红 | ✅ `effaac08` |

## 7. 第二轮：八个「陈旧夹具」根因（2026-12-11 续）

前五批修的是「断言值漂移」；这一轮八个文件全是**夹具本身过期**，即**测试打不到
它以为在打的那段代码**。这类红最危险：断言失败不等于产品坏了，但也绝不能靠
改断言掩盖——要先证明「mock 点仍然命中真实调用路径」。

### 7.1 S6 mock 点指向 DEPRECATED 别名（Milvus 三集合重构遗留）

**现象**：`test_import_execute_batches_embedding_sync` 报「导入后应整批补齐 2 类 +
3 属性共 5 条向量，实际 0」。

**根因**：Milvus 批 3b 三集合重构后，服务端调 `listEmbeddingsAcross3Collections()` /
`insertEmbeddingsDual()`；测试 mock 的是 `listAllEmbeddings` / `insertEmbeddings`
——这两个在 `milvus_client.py` 里已是 **DEPRECATED 别名**（后者直接转发到前者）。
⇒ **mock 点永不命中**，真实 Milvus 被读、`insertCalls` 恒为空。

**修法**：mock 改为**服务端真实调用点**（`insertEmbeddingsDual` /
`listEmbeddingsAcross3Collections`），并改用 `monkeypatch.setattr`（作用域自动还原，
不再手写 `try/finally: del`）。

**教训**：**别名/转发函数不能作为 mock 点**——转发会让 mock 静默失效，表现为
「断言恒 0」而非「报错」。⇒ mock 前先 `grep` 消费方的**实际调用名**。

### 7.2 S7 统一 ID 映射缺失（M0 Unified ID 重构遗留）

**现象**：`test_apply_isolated_join_edges::test_all_edges_created` 报
`assert 0 == 6`（fake Neo4j 一条边都没收到）。

**根因**：`createJoin` 入图前要经 `IdMappingService.resolveByExternal("CLASS", id)`
解析 `unified_id`，解析不到就**静默跳过** `linkClassJoin`。测试直接 ORM 落类
（绕过 `createClass`）⇒ `id_mapping` 表无对应行 ⇒ 图边永不产生。

**修法**：seed 时一并写 `IdMapping` 行（`buildUnifiedId("CLASS", str(id))`）。

**教训**：M0 之后**任何直接 ORM 落本体对象的测试**都必须补 `id_mapping`，否则
图谱侧静默无副作用——**PG 断言会绿，图断言会红**，而图断言往往才是被测契约。

### 7.3 S8 空计划被「方案B 半空计划闸门」拒绝

**现象**：`test_chat_semantic_routing_stream_done_carries_card` 只有 `error` 帧、
没有 `done` 帧（`assert 0 == 1`）。

**根因**：文件的 `_NoopLlm` 假 LLM 返回 `{"target":"x","selectedClasses":[],...}`；
2026-09-27「方案B 半空计划闸门」把「只有 target、其余全空」判为 `PLAN_EMPTY`
⇒ 计划阶段重试耗尽 ⇒ 抛 `Nl2SqlError` ⇒ **流式链路**产出 error 帧。
非流式链路被 `except Nl2SqlError` 吞成 200 ⇒ 同一个红只在流式用例暴露。

**修法**：假 LLM 改为返回**非空计划**（`selectedClasses:["Supplier"]`，取 conftest
补种的 header 类）。

**教训**：**「非流式绿、流式红」= 假 LLM 契约过期**，不是流式实现有 bug——
流式把非流式被吞掉的异常如实暴露出来。⇒ 两端契约要一起看。

### 7.4 S9 召回降级把 Nl2SqlError 改写成 200

**现象**：`test_receiptdetail_qty_alias::..._rejected_without_alias` 期望
400 + 两条「不属于选定的任何类」，实得 **200** + 「向量检索未返回相关本体类」。

**根因**：embedding 端点不在线 ⇒ 召回降级（`mode=fallback`）⇒
`chat_service` 的 `except Nl2SqlError` 分支**改写**成「向量未命中」的友好回答
（200）⇒ 计划校验失败的真实原因**被降级文案吞掉**。

**修法**：测试注入 `searchByKeyword` 假桩（返回本地类命中）⇒ 召回不进降级路径
⇒ 计划校验错误如实冒泡为 400。

**教训**：断言「错误消息/错误码」的用例，**必须先把召回钉在真实路径上**，
否则被降级分支改写。这是**断言强度问题**：用例想验的东西压根没跑到。

### 7.5 S10 对象存储写入次数不再恒为 1

**现象**：`test_rag_ingest_provenance` 报 `assert 3 == 1`（`put_object` 调了 3 次）。

**根因**：批 5b 解析产物清单落地后，上传链路除源文件外还写
`manifest.json` / `parse.json`。

**修法**：按**对象名**挑出源文件那一次（`endswith("provenance.md")`），断言其字节
等于原始内容。

### 7.6 S11 跨端契约漂移（多步 LLM 预算）

**现象**：`test_chat_hypothesis` 报 `assert 9 == 8`（LLM 总调用数比期望多 1）。

**根因**：多步链路新增了「全局过滤提取器」一次 LLM 调用 ⇒ 基线由 7 变 8。
用例的期望值是**写死的历史数字**。

**修法**：期望值 9 = 基线 8 + 假设 1，并在注释里写清单（拆步 1 + 全局过滤 1 +
2 数据步 ×(计划+SQL) 4 + 图表分类 1 + 汇总 1 + 假设 1）。**先打印实际调用序列
核对清单**，再改数字——否则就是把回归一起改绿。

### 7.7 S12 计数类断言必须相对基线（复现 S1，但换了一批文件）

`test_ontology_class_versioning::...list_classes...` 期望 `len(current) == 1`
实得 6（5 个 conftest 补种 header 类 + 1 个自建）⇒ 改为**筛出自己那个类**
再断言「只出现一次」——保留了原回归点（更新不产生新行），又不受 seed 影响。

### 7.8 这一轮的通用结论

**8 个红里 0 个是产品缺陷，8 个是夹具过期。** 但这不是「白干」：

- 前两类（S6/S7）会让**断言恒 0 / 恒空**，看起来像产品坏了，实际是测试没打到
  目标代码——**假红**；
- S9 会让**断言的 400 变成 200**，被测契约（计划校验报错）压根没跑到——**假绿**；
- S3（getSettings 缓存）此前也是假绿。

⇒ **失败分类必须落到「这条断言有没有真的跑到它想验的代码」这一层**，
不能只看「产品行为对不对」。⇒ 进 `check_core_test_set.py` 的后续审查清单。


## 8. 第三轮：与 CI run 逐条对账（2026-12-12）

CI run `48801447974`（head=`444034f5`）的 4 个 integration 分片共 **80 条失败**。
逐条对账（本地复跑真实 PG + Neo4j 7688 复核）结论：

| 归类 | 条数 | 处置 |
|---|---|---|
| **已由本批前几批提交修掉**（mcp_auth / chat_stream_api / document_catalog_api / index_publish_chain / ontology_drift_api / reindex_and_rollback / seed_entity_mapping / wiki_dedup / ontology_unified_id / chat_follow_up_cascade / kpi_tier_a / document_type_dictionary / sync_index_chain / wiki_* / kpi_catalog / business_object_registry / data_quality / ontology_api / apply_supplier_join_edges / local_import / chat_agent_run / chat_hypothesis / ontology_class_versioning / rag_ingest_provenance / receiptdetail_qty_alias / apply_isolated_join_edges） | 60 | 本批 6/7 两轮提交（`e3b4448e` / `effaac08`）已收口 |
| **MinIO 环境红**（`test_document_artifact_read_api` 15 + `test_document_artifact_lifecycle` 7） | 22 | 白名单 `.github/ci-known-flaky-tests.json` 已登记（CI 无 `MINIO_ENDPOINT`；本地带 MinIO 时全绿） |
| **本轮新修**（下表） | 5 | `effaac08` |

### 8.1 本轮新修的 5 条

| 文件 | 根因 | 类别 |
|---|---|---|
| `test_apply_dim_imaterial_join_edges` | 源列写死 `MATERIAL_COLUMN`，但 EDGES 里两条 DTL 边用 `ITEM_COLUMN`；且缺 `IdMapping` ⇒ Neo4j 入图断言不成立 | S7 + 陈旧断言 |
| `test_classify_and_recall` | `_saveQueryState` 不带 `userId` ⇒ 写 `is_stub=True` ⇒ 读侧排除 ⇒ 状态读不回来 ⇒ REFINE 退化成 QUERY | S4 |
| `test_chat_service_state` | Oracle/PG 的 ASC 默认即 NULLS LAST，方言化改写（`a1c0004d`，2026-10-30）按方言默认值**省略** NULLS 子句；断言写于 2026-10-17（方言化之前） | 陈旧期望（**生产正确**） |
| `test_evidence_sql_hook` | `business_object.header_class_id` 自 0133 起 NOT NULL + 唯一索引 ⇒ 必须给测试自有的 header 类 | schema 演进 |
| `test_graphic_persistence` | 批 5b 解析产物落地后 `put_object` 不再「第一次就是媒体对象」⇒ 按 `media/` 前缀挑 | S10 |

### 8.2 一条重要区分：产品缺陷 vs 陈旧期望

`test_chat_service_state` 这条**不能按「红了就改断言」处理**——先判定生产行为
对不对，再决定改哪边。核对 `nl2sql_refine._nullsFirst`：Oracle/PG 的 ASC 默认
NULLS LAST ⇒ 与方言默认一致时省略 NULLS 子句是**有意**的（`a1c0004d` 的提交
说明明写「ORDER BY 改写保留方言语法：Oracle/PG DESC 不输出 NULLS LAST」）。
⇒ **改断言，不改代码**。

⇒ **判别顺序固定为：① 查实现的意图注释/提交说明 → ② 生产行为对 ⇒ 改断言；
③ 生产行为错 ⇒ 改代码 + 补回归测试。** 不能倒过来。

### 8.3 核心 34 套件在 CI 的失败面

CI 80 条失败里，落在核心 34 套件的只有 **5 条**（全在 `test_mcp_auth.py`，
已在批 2 修掉）。⇒ 核心集合的 CI 失败面本来就是窄的；`absolute` 模式切过去的
主要障碍是 **unit 分片**（17 红已修完，待 CI 复核），不是 integration。

## 9. 第四轮：unit shard3 的 14 条红（2026-12-12）

> ⚠️ **可达性更正（2026-12-12 代码评审）**：§9.1 说的「唯一的真产品缺陷」其实是
> **DTO 健壮性问题** —— `None` 只可能来自未 flush 的内存 `DataSource` 实例；
> 生产的唯一构造路径（`datasource_service.create`）在 flush 之后才返回，且该列
> `NOT NULL` ⇒ **生产读不到 `None`** ⇒ 不是「生产 500」。修它有价值（修好 2 条
> unit 红 + 防御性加固），但**不应按生产缺陷的严重度归类**。

CI run `48801447974` 的 unit shard3 红 20 条：6 条是已登记的 SECRET_KEY 环境红
（白名单覆盖），另 **14 条**此前**从未被任何提交覆盖**——因为该分片在基线 run
`48745289314` 里是 **cancelled**（失败集合为空）⇒ 「净新增 0」的假结论掩盖了它们。

### 9.1 唯一的真产品缺陷

**`DataSourceRead.table_acl_enabled` 会 500**。

- **现象**：`ValidationError: table_acl_enabled / Input should be a valid boolean
  (input_value=None)`。
- **根因**：SQLAlchemy 的列默认值在 **flush 时**才落到实例上 ⇒ 内存里刚 new
  出来（尚未 flush）的 `DataSource` 实例上 `table_acl_enabled` 是 **None**；
  而 pydantic 的 `Field(default=False)` 只在属性**缺失**时生效，属性**存在且为
  None** 直接报校验错。
- **修法**：加 `before` validator 把 None 读作 False。DB 侧该列是
  `NOT NULL DEFAULT false`（0201）⇒ 库里的行永远不是 NULL ⇒「读到 None」只可能
  来自未 flush 的内存对象 ⇒ 按 DB 默认读作 False 与库口径一致。
  **不是**猜成 True——那会让 ACL 意外收紧（fail-open 变 fail-closed 的方向错）。
- **真实库读路径不受影响**（该列非 NULL，refresh 后是 False）。

### 9.2 两条守卫误报（假红）

| 守卫 | 误报原因 | 修法 |
|---|---|---|
| `test_no_sqlite_fallback` | `grep -r "sqlite" app/tests/` **判词** ⇒ 把「散文里声明禁令」（"禁止 sqlite 内存库"）和「反向用例」（`dialect="sqlite"`、断言 sqlite DSN 被拒）也判红 | 改 **AST 判定**真实语法节点里的 sqlite 用法（`import sqlite3` / `sqlite3.connect` / `create_engine("sqlite://")`）⇒ 散文与反向用例免疫，真违规照样抓住。配套**变异反证**用例 |
| `test_orm_check_constraints` | 把「迁移自带、降级自删、**无 ORM 模型**」的本地表（0158 的 journal）算进比对 ⇒ 该表的约束永远「ORM 没声明」 | 只比对 **ORM 建模了的表**。守卫的立论是「ORM 没声明 ⇒ alembic 提议 DROP 约束」，但对无 ORM 模型的表 alembic 提议的是 **DROP 整张表** ⇒ 属**表级**漂移（`alembic check` 的 `remove_table` 一项），不在本守卫职责内 |

⇒ 与 `test_procurement_scope_ruling._MIGRATION_LOCAL_TABLES` 是同一豁免概念。

### 9.3 陈旧期望 / schema 演进（产品行为正确，改断言）

| 用例 | 原因 |
|---|---|
| `test_agent_orchestration_schemas`（PauseCode 集合） | 0202/0204 起新增 `IDENTITY_UNRESTORABLE`（DB 约束已含）⇒ 枚举断言补该码 |
| `test_agent_orchestration_menu_seed`（compose profile） | `document-worker`（`f3b40053`）、`parse-engine`（`fa10adbd`）是有意新增的 profile 门控服务 ⇒「恰好一个」改为「每个服务恰好挂一个 profile + 服务集合是已知白名单」（守住原断言的本意：防运维启动命令含义漂移） |
| `test_compose_centos_overlay` | `backend` 因字体 SELinux relabel 进入 overlay（`af0ccc9a`）⇒ 白名单两服务 → 三服务 |
| `test_dependencies`（stub disabled） | **假绿**：① 直接调 `getCurrentUser()` 时 Header 形参是 wrapper 对象（真值、无 `.lower()`）⇒ 抛 AttributeError 走不到闸门；② `getSettings()` 是 `lru_cache`，`setenv` 后不清缓存 ⇒ 闸门不触发。⇒ 显式传 `header=None` + `cache_clear()` |
| `test_report_sections`（chartSteps） | `chartSteps` 自 PDF 导出补「数据表」（`8913892b`）起多带 `tableOption` 键 ⇒ 期望补该键 |
| `test_workflow_models`（命令表列集合 / 迁移列集合与 ORM 一致） | `business_command.payload_hash` 由 0160 的 `add_column` 追加 ⇒ 守卫此前只读 `create_table` 声明的列，漏了追加 ⇒ 补登记追加来源 |

### 9.4 本轮的两个通用教训

1. **「cancelled 的分片」会掩盖真实失败**：基线 run 的 shard3 被取消 ⇒ 失败集合
   为空 ⇒ 净新增对差得 0 ⇒ 14 条真实红被当成「没有新增」。⇒ 判基线可用性时，
   **cancelled 分片不算「无失败」**，只算「该分片无基线」。
2. **守卫的判据必须落到「它要防的那件事」**：sqlite 守卫要防的是「建 sqlite 库」
   （不是「提到 sqlite 这个词」）；CHECK 守卫要防的是「ORM 少声明约束」
   （不是「DB 有约束而 ORM 那张表压根不存在」）。判据一落到词面/存在性上，
   就会持续假红 ⇒ 人开始习惯性忽略守卫 ⇒ 守卫失去价值。

⇒ 与 §7 的 S6（mock 点失效）同源：**断言打到哪儿**比**断言值对不对**更先决定
这条用例有没有价值。

## 10. merge-gate 的真实阻塞不是「红」，是「cancelled」（2026-12-12）

CI run `48801447974` 的 merge-gate 判 `退出码 2`（`UNUSABLE_JOBS`）。本地复跑
`app.utils.ci_failure_set --base-run 48745289314 --pr-run 48801447974` 复现同一结论：

```
结论：不可合并（UNUSABLE_JOBS）
净新增 14 条 / 净丢失 38 条
原因：存在不可用 job（失败集合不可信 ⇒ 必须复跑后重新对差）：
  Backend / unit shard 3 (基线, job=149847281115): cancelled
  Backend / unit shard 1 (PR, job=150040244099): cancelled
  Backend / unit shard 2 (PR, job=150040244479): cancelled
```

### 10.1 「净新增 14 条」是**取消**造成的假象，不是真红

基线侧 unit shard3 **cancelled**（失败集合为空）⇒ 对差时它这一侧的「失败」是 0；
PR 侧 unit shard3 真的跑了 ⇒ 有 20 条失败 ⇒ 「净新增 20」⇒ 对差报 14。
**但这 20 条本轮已全部修完**（批 8，unit shard3 本地 2864 passed / 0 failed）。

⇒ **cancelled 的分片既不能当「无失败」，也不能当「有失败」**——它根本不可用。

### 10.2 根因：`concurrency.cancel-in-progress: true`

`ci.yml` 的 job 级 concurrency 在新 push 到来时取消上一轮 run ⇒ **被取消的 job
没有完成标记、失败集合为空**。本轮连推了多次 ⇒ 基线 run 与 PR run 各有 2–3 个
分片被取消 ⇒ 闸门按设计 fail-closed（退出码 2）。

⇒ 这与 §9.3 是同一件事的两面：**取消的分片既掩盖真实红（§9.3），又制造假净新增
（§10.1）**。两个方向都指向同一条纪律：

> **一次推完，等它跑完，再推下一次。**
> 连续 push ⇒ 被取消的分片 ⇒ 闸门 fail-closed（退出码 2）或假「净新增 0」。

### 10.3 切 `absolute` 的最后一步因此是「推一轮干净的」

`absolute` 模式判的是「核心集合内**任何**失败 ⇒ 红」。核心集合包含 unit 全部分片
⇒ 分片被取消 ⇒ 该 job 无失败集合 ⇒ 核心 job 未跑完 ⇒ `check_core_test_set.py`
判红（core job 必须 conclusion ∈ {success, failure}）。

⇒ 切 `absolute` 之前必须有一轮**所有分片都跑完**（无 cancelled）的 CI run 作为
证据。本地全绿 ≠ CI 全绿（CI 有 MinIO / SECRET_KEY / Python 3.13 等环境差异）。

## 11. 自审：改动有没有削弱守卫 / 掩盖真缺陷（2026-12-12）

评审 agent 撞 429（额度上限）⇒ 自审四个风险点。**结论：发现并修掉了 3 处
「改窄了覆盖面但没补配套」的缺口**。

### 11.1 CHECK 约束守卫收窄 ⇒ 补表级配套守卫

**问题**：把 `_readDbConstraints` 改成「只比对 ORM 建模了的表」后，**无 ORM 模型的
表**这一类漂移就从守卫视野里消失了 —— 而这类表的真正风险是 alembic 提议
**DROP 整张表**（实测 `alembic check` 报 `remove_table`），不是 DROP 某个约束。

**且本仓的 `alembic check` 不是 CI 闸门**（还报着别的差异：remove_fk /
modify_nullable / …）⇒ 表级漂移**没有别的自动化防线** ⇒ 「移出视野」=
「没人管」。

**补法**（`5579f29d`）：同文件加配套守卫
`test_every_db_table_has_an_orm_model_or_is_explicitly_exempt` ——
DB 每张表都要有 ORM 模型，或在显式豁免名单里（`_MIGRATION_LOCAL_TABLES`：
0158 的 journal —— 迁移自带、降级自删、刻意不建 ORM 模型）；反向也查。
**变异反证已实测**：真造一张无 ORM 模型的表 ⇒ 守卫转红并报出表名。

### 11.2 sqlite 守卫从穷举函数名改模式判定（两处漏判）

**问题**：初版用穷举函数名列表 ⇒ 漏了两种真实形态：
① **本仓自己的 camelCase 建库入口**（`scripts/db_snapshot_guard.buildSessionFactory`
   —— 仓内命名约定是 camelCase，穷举必漏）；
② **限定名调用**（`sqlalchemy.create_engine(...)` ⇒ 根名是模块名「sqlalchemy」，
   判根名会漏）。

**补法**（`8751b5af` / `d0a8c422`）：改为**模式判定**（函数名含 engine /
sessionfactory / sessionmaker / 或以 connect 结尾），且**限定名调用时根名与属性名
都要判**。配套反证用例各加一个正样本。

⚠️ 刻意**不含** `db` 之类宽泛片段：`db_snapshot_guard.pgDump(...)` 是「拿 DSN
传给外部命令」而非建库（反向用例正要用它）。

### 11.3 `table_acl_enabled` 的 DTO 改动不影响 ACL 判定

**自审问题**：把 None 读作 False，会不会掩盖「ACL 已开」的真状态？

**核实**：全部 ACL 判定点都**直接读 ORM 属性**，不经过 DTO：
`app/services/data_access_guard.py:173`、`app/api/v1/data_permission.py:180,211`、
`app/services/agent_tools_nl2sql.py:173`、
`app/services/recall_datasource_filter.py:216`。
DB 侧该列是 `NOT NULL DEFAULT false`（0201）⇒ 库里的行永远不是 NULL。
⇒ DTO 改动只影响**读 API 的响应组装**，不触碰任何 fail-closed 判定。**无安全回归**。

### 11.4 六处「陈旧期望」逐条核实（改断言而不是改产品）

| 断言 | 核实方式 | 结论 |
|---|---|---|
| PauseCode + `IDENTITY_UNRESTORABLE` | `psql` 读 DB CHECK 约束 | DB 有 9 个码，枚举有 9 个 ⇒ 断言缺 1 个，成立 |
| compose profile 白名单 | `git log -S` | `e047cd74` 建 document-worker、`f3b40053` 加 profile 门控、`fa10adbd` 建 parse-engine ⇒ 三个都是有意新增 |
| centos overlay + `backend` | `git show af0ccc9a` | 字体 `:ro,z` SELinux relabel ⇒ 有意新增 |
| `chartSteps` + `tableOption` | `git log -S` | `8913892b`（PDF 导出补「数据表」）⇒ 有意新增 |
| `business_command.payload_hash` | 迁移 `0160` 的 `op.add_column` | 有意追加；守卫只读 `create_table` ⇒ 漏了追加 |
| Oracle/PG 的 ASC 不输出 NULLS | 跑 `rewriteOrderBy` + 查 sqlglot 方言行为 | 实测输出 `ORDER BY QTY ASC`（无 NULLS 子句）⇒ 与 `a1c0004d` 的提交说明一致。**语义等价性也核实过**：Oracle 的 ASC 默认就是 NULLS LAST ⇒ 省略子句与写 `ASC NULLS LAST` 语义相同（sqlglot 30.22.0 对 oracle 方言渲染 `ORDER BY a ASC`，不带 NULLS 子句）⇒ 不是「静默改了排序语义」 |

⇒ **六处都是「产品有意变更、断言没跟上」**，改断言正确。

### 11.5 本地全量 integration 跑不完整 ≠ 回归（环境原因）

本地串行跑全量 integration 在 60% 卡住（faulthandler 300s 超时）。定位到
`test_milvus_document_fields.py`（索引 ~2585）—— **同一文件单独跑 103 秒全绿**。
⇒ 是**与本地栈共用同一 Milvus** 的 flush 配额争用（本地栈的
backend / document-worker 也在写同一个 Milvus）⇒ 环境原因，非本次改动引入。

⇒ **本地全量 integration 不是可靠信号**（CI 每分片独占一个 Milvus ⇒ 无争用）；
本批的验证依据是「改动文件逐个定向跑 + unit shard3 全量 2864 passed」。

## 12. 本地全量跑法的两条硬纪律（2026-12-12 补充）

本轮跑核心 34 套件时连续踩了两次同一类坑，**都是自己制造的**：

### 12.1 同一测试库不能并发跑（PG 死锁 / 夹具挂死）

第一次：core-34（用 `qa_metadata_test_unit14`）跑着时，我又起了 unit 复验
（**同一个库**）⇒ 两个进程的 `_truncateAll` 互相等 ⇒ 表现为「某个 async 夹具
在 setup 里挂死 >5 分钟」⇒ faulthandler 打印栈。

第二次：core-34 自己跑时与 unit 复验撞上。

⇒ **一个测试库一次只跑一个 pytest 进程**；要并行就用**不同的库**
（本仓已有 `qa_metadata_test_p006s0..3` 这类分片库）。

### 12.2 「夹具里挂死」不等于「被测代码有 bug」

栈显示挂在 `pytest_asyncio` 的 `_async_fixture_wrapper`（**夹具 setup**），
而不是测试函数体 ⇒ 首判是「环境/并发问题」，不是产品缺陷。
判别动作：**把该文件单独跑一遍**——`test_agent_tool_acl.py` 单独跑
**30 passed / 22 秒** ⇒ 证明被测代码没问题，是并发/环境问题。

⇒ 与 §7.8 同一条纪律的延伸：**先确认「这条用例在干净环境里能跑」，
再讨论它红不红。**

### 12.3 本地全量的第二重环境墙：与本地栈共用 Milvus

§11.5 已记：本地全量 integration 在 60% 卡住（`test_milvus_document_fields.py`，
同一文件单独跑 103 秒全绿）⇒ 与本地栈（backend / document-worker 也在写同一个
Milvus）的 flush 配额争用。

⇒ **本地全量 integration 不可作为门禁证据**；CI 每分片独占一个 Milvus ⇒ 无争用。
本批的验证依据：改动文件定向跑 + unit shard3 全量 + CI 全量。

## 13. unit 分片的 40 分钟上限 = 判据丢失的元凶（2026-12-12）

CI run `48901873838`（`c47a3946`）暴露的**最后一块拼图**：

```
Backend / unit shard 0   cancelled   start=23:56:17  end=00:36:33   (= 40m16s)
Backend / unit shard 1   cancelled   start=23:56:18  end=00:36:32   (= 40m14s)
```

⇒ 撞的是 **job 的 `timeout-minutes: 40`**，不是失败。
⇒ 且日志显示它们分别跑到 **95% / 98%** —— **差一点点就完了**。

⚠️ **为什么这是「判据丢失」而不只是「跑不完」**：
**cancelled 的 job 没有完成标记、失败集合是空的** ⇒
1. 「失败集合对差」把它当成「0 条失败」⇒ **掩盖真实红**（基线 shard3 的 14 条
   就是这样被藏了两个 run）；
2. 闸门判 `UNUSABLE_JOBS`（退出码 2）⇒ **基线不可用** ⇒ 每个 PR 都要人工
   复跑基线才能合并。

⇒ 原 `ci.yml` 注释里的「单分片实测最坏 14.1 分钟」是**本地**测量（本地 5 进程
并行抢同一个 PG 的保守值），**不能代表 CI**（每个 runner 的 CPU/IO 更慢）。

⇒ 修法（`da32771d`）：上限 **40 → 90 分钟**，与 integration 分片对齐（余量 ~2 倍）。

⇒ **更根本的修法**是让 unit 套件变快（拆慢用例 / 减 DB round-trip），属独立工作；
本条先保证「不会因为跑不完而失去判据」。

### 13.1 完整的因果链（本批的最终形态）

```
unit 套件在 CI 上 >40 分钟
   └─▶ 分片被 cancel
        └─▶ 失败集合为空
             ├─▶ 对差「净新增 0」⇒ 掩盖真实红（14 条 unit 红躲了两个 run）
             └─▶ 闸门 UNUSABLE_JOBS ⇒ 一切判据失效（merge-gate 一直红）
                  └─▶ 连推掩盖了它（每次推都取消上一轮 ⇒ 每轮都有 cancelled 分片）
```

⇒ **「连推」的危害比看起来大**：它保证了「每一轮都有 cancelled 分片」⇒
闸门**永远** UNUSABLE ⇒ 本批前几轮「推了 CI 才知道红在哪」的迭代全被它挡住。

⇒ 纪律（§10 + §13 合看）：
1. **一次推完，等它跑完**（别为了补文档再推）；
2. **给足 job 上限**（cancelled = 没有判据，比红更糟）。

### 13.2 unit 套件为什么在 CI 上要 45 分钟（根因，2026-12-12）

`backend/app/tests/unit/conftest.py` 有**两个 autouse 夹具**，**每个用例**都要付：

| 夹具 | 每个用例做的事 |
|---|---|
| `seedEngine` | `_truncateAll(engine)` —— **TRUNCATE 全库**（RESTART IDENTITY CASCADE） |
| `warmBusinessObjectRegistry` | `seedDataDomains` + `seedLayerRules` + `seedHeaderOntologyClasses` + `seedBusinessObjects` + **3 次 registry warmUp**（各一次 SELECT 全量） |
| `warmFeatureRuleRegistry` | `seedFeatureRules` + 1 次 warmUp |

⇒ 10242 个用例 × (1 次全库 TRUNCATE + 4~5 次 seed + 4 次全量 SELECT) ⇒
CI 上单分片 ~2500 个用例 ⇒ **~45 分钟**。

⇒ **根治方向**（属独立工作，本批不做，风险高）：
- 把「TRUNCATE + seed」从 autouse 改成**按需**（只有真正读库的用例才需要）；
- 或用**模板库 + 每用例只重置改动过的表**（代替全库 TRUNCATE）；
- registry warmUp 改成**惰性 + 按失效事件**（多数用例根本不碰 registry）。

⚠️ 动 autouse 夹具会影响**所有** unit 用例的隔离语义 ⇒ 必须逐用例回归，
不能在 P0-06 里顺手做。本批只把上限提到 90 分钟（保证判据不丢）。

### 13.4 「主动推掉」比「等撞上限」安全（2026-12-12 实测）

docs 轮（`48920338932`）的 `integration shard 2` 跑了 **79 分钟**（上一轮 38.7m）
⇒ CI runner 负载波动。两个选择：

| 选择 | run 级 conclusion | 基线选取（jq `.conclusion != "cancelled"`） | 后果 |
|---|---|---|---|
| **等它撞 90 分钟上限** | `failure`（其它 job 已完成 ⇒ run 不是 cancelled） | **被选为基线** | 该 run 含 job 级 cancelled ⇒ 工具判 **UNUSABLE_JOBS** ⇒ 下一轮闸门红（且与代码无关） |
| **主动推一轮把它取消掉** | `cancelled` | **被跳过** | 基线自动回落到上一个**完整**的 run ⇒ 下一轮可正常对差 |

实测：主动推之后 `48920338932` 的 conclusion 确实是 `cancelled`，新 run 的基线
就是完整的 `48914631671` ⇒ 闸门可正常裁决。

⇒ **判据：job 级 cancelled 与 run 级 cancelled 在基线选取里待遇完全不同** ——
前者让基线「不可用」（闸门 fail-closed），后者让基线「不存在」（自动回落）。
⇒ CI runner 变慢时，**主动推一轮把慢 run 取消掉**，比等它撞上限更安全。

⚠️ 代价：那一轮的结论作废（白跑），且新 run 仍可能遇到同样的慢 runner。
⇒ 根治仍是 §13.2 的「让 unit/integration 套件变快」。

## 14. 统计口径的坑：`ERROR` ≠ `FAILED`（2026-12-12）

**现象**：连续两轮我用 `grep "FAILED app/tests"` 统计失败面 ⇒ 得出「基线与本轮
完全一致、零真红」的结论。**但那是统计漏了。**

`test_chat_stream_l1_l4.py` 的 2 条**夹具 setup ERROR**
（`business_object.header_class_id` NOT NULL，0133 schema 演进）在失败集合里
表现为 **`ERROR`** 而非 `FAILED` ⇒ 只匹配 `FAILED` 的统计**整个漏掉**。

⇒ 用 `FAILED|ERROR` 重算：

| run | FAILED\|ERROR 总数 |
|---|---|
| `48914631671`（基线） | 37 |
| `48928114693` | 37 |

⇒ 集合**完全一致**（净新增 0、净丢失 0）⇒ 那 2 条**不是新红**，但它们让**那两个
用例什么都没验**（在夹具里就 ERROR 了）。

⇒ **教训**：
1. **失败面统计必须同时匹配 `FAILED` 与 `ERROR`** —— 夹具 setup 失败是「用例
   什么都没跑」，比断言失败更隐蔽（它不进 `FAILED` 列表）。
2. **分片归属要用 CI 的真实算法**：本地 `app/utils/ci_shard.py` 是**路径哈希**，
   而 CI 的 **integration 分片是 `find | sort` + 下标 mod N**
   （`ci.yml` 里内联的 bash，只有 **unit** 用 `ci_shard`）⇒ **两者算法不同**，
   本地算出的分片与 CI 实际归属对不上。⚠️ 且 index-mod-N 意味着
   **新增/删除/改名任何 integration 文件都会让其后所有文件轮转一位** ⇒
   两个用**同一个 BO code** 的文件可能因此落进同一分片（同库）⇒ 主键撞车。
   （`test_chat_stream_l1_l4.py` 与 `test_stream_meta_single_frame.py` 就是
   这么撞的 —— 已用各自的 BO code 断掉这颗雷。）

⇒ 配套动作：新增 `test_ci_test_fixture_schema_contract.py`（AST 扫全部
`BusinessObject(...)` ⇒ 缺 `header_class_id` 即报错），把这类「schema 演进 ⇒
陈旧夹具」从「靠人翻日志」变成「机器拦」。
