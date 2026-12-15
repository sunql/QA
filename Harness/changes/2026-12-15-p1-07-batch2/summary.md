# P1-07 模型网关｜交接清单（summary）

- 批次 2 · 工作包 P1-07 · 2026-12-15 · 基线 `6bbbcb82` · 分支 `feat/p1-07-model-gateway`
- 状态：**DONE_WITH_CONCERNS**（功能与验收全部完成；两项需批次主控/运维配合，见 §3）

---

## 1. 本包做了什么（一句话）

给既有的模型选择/降级/计量链路**补上三道缺失的判据**：①**能力维度**
（跨能力不得降级）、②**受控数据的模型授权**（受控数据不得发给未授权外部模型）、
③**Embedding 模型身份与索引批次绑定**（换版不混用向量）；并把**失败路径的计量**
与**错误路径的密钥脱敏**补齐。**没有另建一套并行网关** —— 既有
`model_router_service` / `model_config_service` / `token_usage_service` /
`llm_retry_policy` 全部保留原样，只在边界补判据。

---

## 2. 变更清单

### 2.1 新增

| 文件 | 作用 |
|---|---|
| `backend/alembic/versions/0214_model_gateway_capability.py` | 迁移：`llm_config.capability_type` + `document_index_run.embedding_model/_dimension` |
| `backend/app/services/model_gateway/__init__.py` | 包入口 |
| `backend/app/services/model_gateway/capability.py` | 能力词表与候选池矩阵（T02） |
| `backend/app/services/model_gateway/sensitivity.py` | 受控数据 → 模型授权（T03） |
| `backend/app/services/model_gateway/embedding_identity.py` | Embedding 身份与索引批次绑定（T06） |
| `backend/app/infrastructure/security/redaction.py` | 密钥脱敏原语（T07） |
| `backend/app/services/error_payload.py` | 错误序列化边界的脱敏收口（T07） |
| `backend/app/tests/unit/test_model_gateway_capability.py` | 单元断言（20 条） |
| `backend/app/tests/integration/test_p107_model_gateway.py` | 集成断言（18 条，真实 PG + 完整 API 链路） |

### 2.2 修改（既有文件，**只补判据，不重写**）

| 文件 | 改动 |
|---|---|
| `app/domain/enums.py` | 新增 `ModelCapability` |
| `app/domain/exceptions.py` | 新增 `NoModelForCapabilityError`（503）、`ControlledDataModelDenied`（403） |
| `app/domain/models.py` | `LlmConfig.capability_type` + CHECK 约束 |
| `app/domain/document_index_models.py` | `DocumentIndexRun.embedding_model/_dimension` |
| `app/domain/schemas.py` | `LlmConfigCreate/Update/Read` 加 `capability_type` |
| `app/services/messages_zh.py` | 4 条用户面向文案 |
| `app/services/model_config_service.py` | 能力取值校验 + 落库 |
| `app/services/model_router_service.py` | **能力闸**（选主模型与选降级模型共用一份池） |
| `app/services/chat_service.py` | 候选池过能力闸 + 授权闸；显式选模型同过闸；失败无候选时留痕 |
| `app/services/chat_usage.py` | 新增 `_recordFailedUsage`（失败路径计量） |
| `app/services/chat_constants.py` | 新增 `USAGE_PURPOSE_FAILED_PREFIX` |
| `app/services/rag_service.py` | v2 检索追加 embedding 身份隔离 |
| `app/services/document_index_run_open.py` | 写入侧记**实际** embedding 身份 |
| `app/infrastructure/llm/openai_client.py` / `embedding_client.py` | 错误路径脱敏 |
| `app/services/llm_retry_policy.py` / `chat_stream_output.py` | LLM 异常日志点脱敏 |
| `app/main.py` / `app/tests/_testapp.py` | 错误响应体统一脱敏收口 |

### 2.3 未改动（刻意）

- `frontend/src/pages/ModelConfigPage.tsx`（任务书明令不动）
- `.github/ci-core-test-set.json`（判据文件，批次末由 P0-06 统一入集）
- `docs/1211/**`（任务书只读）
- 既有测试文件（**零改动** —— 只新增两个测试文件）

---

## 3. 未完成项 / 后置项（含责任人与复跑条件）

| # | 项 | 为什么没在本包做 | 责任人 | 复跑命令 / 条件 |
|---|---|---|---|---|
| P1 | **provider 级超时**（`llm_config` 超时列 + 客户端显式 `timeout`/`max_retries`） | 需新增列，且 OpenAI SDK 内部**隐式重试层**（默认 2 次、600s 超时）要一并处理，属「改数据模型 + 改 SDK 行为」，超出本包「默认不改数据模型」边界 | 模型网关 V1.3 批次 | `app/tests/unit/test_llm_client.py` + `app/tests/unit/test_llm_streaming.py` |
| P2 | **Embedding 计量并入 `session_token_usage`** | `wiki_token_usage` 是**刻意**分表（`app/domain/wiki_learning_models.py:11`），改动波及学习/导入链路 | 与知识库批次对齐（口径决策先行） | `app/tests/integration/test_token_usage_service.py` |
| P3 | **Embedding 链接入重试/超时策略** | 当前 SDK 默认；与 P1 同批 | 同 P1 | 同 P1 |
| P4 | **`embedding_provider` CRUD 补 admin 校验** | 属管理面授权面，影响既有前端行为 | 与 ONT-02 / 管理面批次对齐 | `app/tests/integration/test_embedding_provider_api.py` |
| P5 | **Rerank / Vision 能力实体化** | 本包定位是「统一覆盖待核」而非「新建能力」；能力词表与契约已就位（将来加入口时不可能串到 chat 池） | 需求提出时 | 本包能力契约套件 |
| P6 | **存量 `document_index_run` 的 embedding 身份回填** | 存量行的 `model_id` 是 env 值（**不可考**）⇒ 只能靠**重建**补齐 | 运维（重建索引） | 重建后 `SELECT count(*) FROM document_index_run WHERE embedding_model IS NULL` 归零 |
| P7 | **迁移号 `0214` 的批次内协调** | 同批 4 包并行、同从 `6bbbcb82` 拉出；若他包也占 `0214`，需按批次合并顺序（P1-07 先合）顺延 | **批次主控** | 合并前统一 renumber 并复跑 `alembic check` |
| P8 | **研究步骤 SQL 生成等 5 条链路的计量补齐** | 涉及研究/发现/特征规则/数据质量/导入五个子系统，改动面远超本包 | 各子系统负责人 | 见 `metering-coverage.csv` 中「否(缺口)」的行 |
| P10 | **受控数据授权闸扩展到 doc_qa / wiki_qa / L4 / 研究 / 报表入口** | 本包把闸门接在 **chat 入口**（唯一带 `datasourceId` 且会发受控业务数据的入口）。其余入口判定口径不同（`DocQaRequest` 无 `datasourceId`；`chat_l4` 是可降级契约，接闸会静默降级而非明确拒绝）。**能力闸不受此限** —— 它在路由器收口，所有入口都受约束 | 后续批（模型网关 V1.3）与各入口负责人对齐 | `app/tests/integration/test_p107_model_gateway.py` |
| P9 | **受控数据授权名单的默认策略** | 本包按任务书 C04 取**默认拒绝**（名单为空 ⇒ 无外部模型被授权）。生产若现役外部模型处理受控数据，**上线前必须先写名单** | 运维 + 主控 | 见 §4 的上线前置 |

---

## 4. 上线前置（**必读**）

本包**不改生产**，但合入后若要发版，有两条前置：

1. **迁移号协调**（P7）。
2. **受控数据授权名单**：本包默认「外部模型未授权」。若生产有
   `table_acl_enabled = true` 的数据源且其问答走外部模型，
   **必须先写** `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`
   （逗号分隔 `model_name`），否则受控数据源的问答会**明确失败**（403）。
   - 未开表级权限的数据源（默认）**完全不受影响** ⇒ 灰度期零行为变化。

---

## 5. 接口契约（供后续批次对接）

```python
# 能力维度
from app.domain.enums import ModelCapability
from app.services.model_gateway.capability import (
    CAPABILITY_CHAT_POOL, capabilityOf, filterByCapability, isCapabilityCompatible,
)
from app.services.model_gateway.sensitivity import (
    isControlledDatasource, isInternalModel, resolveControlledModelAllowlist,
    filterAuthorizedForControlledData, assertAuthorizedForControlledData,
)
from app.services.model_gateway.embedding_identity import (
    EmbeddingIdentity, resolveCurrentEmbeddingIdentity,
    checkRunEmbeddingCompatibility, resolveCompatibleIndexRuns,
)
```

**数据契约**：

| 表 | 列 | 语义 |
|---|---|---|
| `llm_config` | `capability_type` | 能力类型（chat/embedding/rerank/vision），默认 chat |
| `document_index_run` | `embedding_model` / `embedding_dimension` | 建该批向量时**实际**使用的 embedding 模型身份（NULL = 未知/存量） |

**运行时契约**：

| `system_config` key | 语义 |
|---|---|
| `LLM_CONTROLLED_DATA_ALLOWED_MODELS` | 受控数据可用的外部模型授权名单（逗号分隔 `model_name`；空 = 无外部模型被授权） |

---

## 6. 复跑命令（本包定向用例）

```bash
cd backend
export TEST_DATABASE_URL="$(sed -n 's/^DATABASE_URL=//p' .env | sed 's#/[^/]*$#/qa_metadata_test_p107#')"
export TEST_NEO4J_URI='bolt://localhost:7688'          # 7687 是生产端口

# 本包定向（unit + integration）
.venv/bin/python -m pytest \
  app/tests/unit/test_model_gateway_capability.py \
  app/tests/integration/test_p107_model_gateway.py \
  -q -p no:randomly
```

> ⚠️ **macOS 无 `flock` 命令**：批次 2 派单里的 `flock /tmp/qa-b2-shared.lock -c …`
> 在 macOS 上不可用，本包用 `fcntl.flock` 等价实现（脚本见 `verification.md` §2）。
> 同机并行包请沿用各自约定。

---

## 7. 归档索引

| 文件 | 内容 |
|---|---|
| `baseline.md` | 四类能力 × 六维度现状对照 + 通过/缺口/阻塞三张清单 |
| `design.md` | 路由与降级契约（能力 / 授权 / 降级 / 计量 / Embedding 身份 / 密钥卫生） |
| `tasks.md` | T01–T08 逐节点勾选 + 最小验收矩阵对照 |
| `verification.md` | 验证命令、退出码、覆盖率、RED→GREEN 证据 |
| `rollback.md` | 回退演练（迁移 downgrade + 模型停用/启用） |
| `summary.md` | 本文（交接清单） |
| `access.csv` | 调用入口 × 能力 × 计量落点 × 权限 |
| `fallback-matrix.csv` | 降级链矩阵（15 条路径） |
| `metering-coverage.csv` | 计量口径表（33 格） |
| `report.md` | 本包交付报告（状态 / 提交 / 顾虑） |
