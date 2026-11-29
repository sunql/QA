# 批 0：文档上传异步化底座 —— 设计

## 背景

现状 `POST /documents/upload` **同步**跑完整条流水线（解析→MinIO→切分→逐条 embedding→写 Milvus→catalog），
201 在全部完成后才返回；大文件/大批量上传阻塞请求、失败无重试、中断无回执、无后台处理状态。
（详见 [差距分析](../../../analysis/QA-System_文档上传与解析入库_差距分析_2026-11-28.md) 批 0 行。）

设计稿（`docs/1125/…V0.1.md` §2/3/5/6）定义了目标态。本批是设计稿四批的**底座**：
异步化 + 幂等 + 任务表 + 独立 Worker，**不引入**版本表/统一解析 JSON/复核/Milvus v2（批 1/2a/3）。

## 目标

1. `POST /documents/upload-async`（202 回执，弹窗可关闭，后台继续处理）
2. `GET /documents/{id}/processing`（阶段/页数/失败诊断，前端可退避轮询）
3. `POST /documents/{id}/jobs`（RETRY / REINDEX，幂等去重）
4. 独立 Worker 容器（`qa-document-worker`，SKIP LOCKED + 租约，**长耗时处理在事务外**）
5. `processingMode=INDEX | ARCHIVE_ONLY`
6. 降级开关 `DOCUMENT_ASYNC_ENABLED`
7. 顺手修 4 个现存 bug（见 §Bug）
8. 轻量防御：魔数校验 + 解压预算

## 决策记录（用户确认）

| 决策点 | 结论 |
|---|---|
| Worker 部署 | **新增独立容器** `qa-document-worker`（与 backend 同镜像、command 覆盖，同 agent-orchestration-worker 范式） |
| 病毒扫描 | **轻量防御先行**（魔数 + 解压预算 + 解析器既有防御）；ClamAV 推迟（生产 DMZ 无外网 ⇒ 病毒库离线更新的运营负担） |
| 批 0 处理管线 | **复用 rag_service 现有同步逻辑**（parse→chunk→embed→Milvus→catalog），挪到 Worker 事务外执行；不引入版本表/统一 JSON |
| 旧接口 | `POST /upload` 保留（迁移期兼容脚本） |
| 大小边界 | 统一 **50MB**（设计稿 §3） |

## 架构

```
前端上传弹窗 → POST /documents/upload-async（202，弹窗可关闭）
                 ├→ 登记上传意图（幂等） → MinIO 流式存原件（流式 SHA-256 + 魔数校验）
                 └→ 同事务登记 catalog + processing_job
                      ↓
qa-document-worker（独立容器）：
    FOR UPDATE SKIP LOCKED 领取 → 立即提交租约 → 事务外执行
    复用 rag_service 管线：parse → chunk → embed → Milvus → catalog 更新
                      ↓
前端列表/详情轮询 GET /documents/{id}/processing（可退避，离开页面停止）
```

## 数据模型（迁移 `0175`，两张新表，零回填）

### `document_upload_intent`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | BigIntPk | |
| `actor_scope` | String(64) | 创建者（user id） |
| `idempotency_key` | String(64) | 客户端幂等键 |
| `request_fingerprint` | String(64) | sha256(文件内容 + 元数据) |
| `object_key` | String(512) | MinIO 对象键 |
| `state` | String(24) | RECEIVED / COMMITTED / FAILED |
| `response_ref` | JSONB | 回执快照（重放用） |
| `expires_at` | DateTime | 保留窗口 |

约束：**唯一索引** `(actor_scope, idempotency_key)`（作用域内幂等）。

### `document_processing_job`

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | BigIntPk | |
| `catalog_id` | BigIntFk → document_catalog.id | |
| `stage` | String(24) | PARSE / INDEX |
| `state` | String(24) | QUEUED / LEASED / RUNNING / SUCCEEDED / FAILED |
| `attempt` | Integer | 已试次数 |
| `priority` | Integer | 默认 0；大者优先 |
| `next_run_at` | DateTime | 退避后的下次可领时间 |
| `lease_until` / `lease_token` | DateTime / String(36) | 租约（过期可重领；过期执行者产物按 token 拒绝） |
| `error_code` / `error_message` | String / Text | 失败诊断 |
| `page_count` / `duration_ms` | Integer / Integer | 观测（引擎可提供时） |

约束：**部分唯一索引** `(catalog_id, stage)` WHERE state IN (QUEUED, LEASED, RUNNING)
⇒ 同一目标同阶段仅一个活动任务。索引 `ix_document_job_state`（state, next_run_at）。

> 既有**部分唯一索引形状必须 ORM 与迁移双向一致**（本仓 schema drift 的已知坑）。

## 端点契约

```
POST /api/v1/documents/upload-async
  multipart 文件 + 既有元数据（type/owner/version/effective_date/security_level）
  + processingMode=INDEX|ARCHIVE_ONLY + Idempotency-Key header
  202 → {id, documentId, jobId, sourceStatus:"STORED", processingStatus:"QUEUED",
         searchStatus:"NOT_PUBLISHED"}          （INDEX 模式）
  201 → 同上但 processingStatus:"ARCHIVED"，无 jobId（ARCHIVE_ONLY）
  409 → 幂等键冲突（同键不同内容）
  200 → 同键同内容 ⇒ 重放已有回执
  409 → DOCUMENT_ASYNC_ENABLED=false（提示用旧接口）

GET /api/v1/documents/{id}/processing
  200 → {catalogId, stage, state, attempt, pageCount?, error?, durationMs?}

POST /api/v1/documents/{id}/jobs
  {kind: RETRY|REINDEX, idempotencyKey}
  202 → 同目标同类活动任务原子去重（活动任务存在 ⇒ 返回既有 job）
  RETRY：FAILED 任务重置为 QUEUED（attempt 保留计数）
  REINDEX：对已归档/已成功的 catalog 重跑完整管线（替代既有手工 /vectorize；
           目录上的手动向量化按钮改调此入口）
```

权限与密级：沿用目录的访问控制（与现有上传一致）。

## 接收路径（upload-async 顺序）

1. `DOCUMENT_ASYNC_ENABLED=false` ⇒ 409
2. 幂等键登记 intent（同键同指纹 ⇒ 重放回执；同键不同指纹 ⇒ 409）
3. **魔数校验**：`%PDF-`（pdf）/ `PK\x03\x04`（docx/xlsx/xlsm）；txt/md 无魔数跳过；伪造后缀 ⇒ 400
4. **流式**写 MinIO：边读边计数（超 50MB ⇒ 413）+ 计算 SHA-256（不整文件进内存）
5. **解压预算**：docx/xlsx 打开时校验条目数 ≤ 500 且总解压大小 ≤ 200MB（zip 炸弹 ⇒ 400）
6. 同事务：登记 catalog + job（+ intent 状态 COMMITTED）
7. PG 提交失败 ⇒ 补偿：按 intent.object_key 删除孤立对象（限本 intent 创建的对象，
   不删被其他目录引用的全局内容寻址对象）

## Worker（`backend/app/workers/document_worker.py`，进程 `python -m app.workers.document_worker`）

- 领取：`UPDATE … SET state=LEASED, lease_token=uuid, lease_until=now()+10min
  WHERE id = (SELECT id FROM document_processing_job
              WHERE state = 'QUEUED' AND next_run_at <= now()
              ORDER BY priority DESC, next_run_at LIMIT 1
              FOR UPDATE SKIP LOCKED) RETURNING *` ⇒ **立即 commit**（租约落库）。
  重试语义：非终态失败（attempt < 3）把 state 置回 **QUEUED** 并按退避推 `next_run_at`
  ⇒ 可被重新领取；`FAILED`（attempt ≥ 3）是**终态**，仅经 RETRY 接口重置。
- 执行（**事务外**，复用 rag_service 管线）：读 MinIO 原件 → parse → chunk → embed → 写 Milvus → catalog 更新
- 阶段推进：`UPDATE … SET state/stage … WHERE id=? AND lease_token=? AND state='LEASED'`
  （租约令牌 + 状态比较 ⇒ 过期执行者的产物不被采纳）
- 失败：`attempt+1`，`next_run_at = now + 2^attempt × 60s`（指数退避）；
  `attempt ≥ 3` ⇒ `FAILED` + error 落库；**原件保留**，可经 jobs 接口 RETRY
- 轮询间隔：空队列 5s；有任务连续处理
- 独立进程启动（`main.py` 启动链**不**包含它——独立容器跑）

## 处理管线（批 0 = 现有逻辑搬运）

Worker 执行的 INDEX 管线 = 现 `rag_service` 上传后的同步段（parse → chunk → embed →
Milvus 写入 → catalog 状态/`vectorized_at` 更新），**行为一致**；
差异仅在于：执行在 Worker 事务外、阶段状态可查询、失败可重试。

## 降级开关

`DOCUMENT_ASYNC_ENABLED=false` ⇒ `upload-async` 返回 409（提示用旧同步接口）；
已接收任务与原件保留、Worker 继续消费。旧 `POST /upload` 不受开关影响。

## Bug 修复（本批顺手）

| bug | 修法 |
|---|---|
| 回执 camelCase（UI `undefined · N chunks`） | 前端切 `upload-async`（camelCase 回执）⇒ 自然消失；旧接口兼容期不动 |
| Excel 截断元数据（原行数恒等于上限） | `document_parser.py:704-710`：截断**前**记录原行数 |
| 大小边界不一致（1024MB vs 50MB 文案） | 统一 **50MB**；同步/异步入口共用常量 |
| 整文件读进内存（OOM 风险） | 异步路径流式计数 + SHA-256（同步路径兼容期保持，文档标注） |

## 错误处理

| 场景 | 行为 |
|---|---|
| 同键同内容 | 重放已有回执（200/202） |
| 同键不同内容 | 409 |
| 大小超限 | 413（50MB） |
| 格式不支持/伪造后缀 | 400 |
| zip 炸弹 | 400 |
| PG 提交失败 | 补偿删孤立对象 + intent FAILED |
| Worker 崩溃/租约过期 | 任务可重领；过期执行者产物按 lease_token 拒绝 |
| attempt ≥ 3 | FAILED；原件保留；RETRY 可重置 |
| 解析空白/加密/格式错误 | 阶段内 FAILED + error_message 用户可读 |
| 降级开关关闭 | 409 提示用旧接口 |

## 前端

- 上传弹窗：调 `upload-async`；成功 ⇒ 显示「已归档，后台处理中」（含 jobId）；
  弹窗**可关闭**（后台继续）
- `DocumentsPage`：列表行加处理状态标签（轮询 `GET /processing`，1s 起步指数退避至 10s，
  页面离开停止；终态停止）
- ARCHIVE_ONLY 选项（radio：建知识索引 / 仅归档）
- 失败行：显示 error 摘要 + 「重试」按钮（调 jobs RETRY）

## 测试

**后端单测**
- 意图幂等：同键同内容重放 / 同键不同内容 409
- 魔数校验：伪造后缀 400；合法类型通过；txt 无魔数跳过
- 解压预算：条目数超限 / 总解压超限 ⇒ 400
- Worker 领取：SKIP LOCKED 双 worker 不重复；租约过期可重领；过期 token 产物拒绝
- 退避：attempt 递增、next_run_at 指数、≥3 FAILED
- 降级开关：false ⇒ 409

**集成**
- upload-async 全链路：202 → worker 消费 → SUCCEEDED → catalog 状态/`vectorized_at`
- ARCHIVE_ONLY：201、无 job、`vectorized_at` 为空
- RETRY：FAILED → QUEUED → 重跑
- REINDEX 去重：活动任务存在 ⇒ 返回既有 job
- 降级开关关闭 ⇒ 409
- 兼容：旧 `/upload` 仍工作

**前端**
- 弹窗回执渲染、轮询退避、存量兼容（后端未部署新字段时退化）

## 影响面与部署

- **迁移 `0175`**：两张新表（零回填）
- **新增生产容器**：`qa-document-worker`（compose 新服务，与 backend 同镜像、command 覆盖）
- **config 新键**：`DOCUMENT_ASYNC_ENABLED`（**默认 false** ⇒ 灰度可控：
  新镜像上线后行为与旧版一致，运维确认稳定后显式打开）
- 顺序：迁移 0175 先于 worker 容器启动（worker 启动即查新表）
- 前端先上 ⇒ 后端未部署时 `upload-async` 404 ⇒ **前端需按 404 回落旧接口**
  （向后兼容的调用降级，见前端节）

## 非目标（后续批次）

版本表（批 1）、统一解析 JSON 与复核（批 2a）、格式引擎（批 2b）、Milvus v2（批 3）、
Neo4j 证据化（批 4）、ClamAV（合规驱动单独立项）、REPARSE/REGRAPH job 类型。

## 关联

- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md`
- 差距分析：`docs/analysis/QA-System_文档上传与解析入库_差距分析_2026-11-28.md`
- 盲区分析：`docs/analysis/QA-System_文档上传解析_设计稿之外盲区分析_2026-11-28.md`
- Worker 范式参考：`backend/app/workers/workflow_worker.py`（**只参考独立进程形态**，
  同事务 claim/execute 模式**不照抄**——设计稿 §6.2 要求租约后事务外执行）
