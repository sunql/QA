# P1-07 回退演练（rollback drill）

> 2026-12-15 · 分支 `feat/p1-07-model-gateway` · 专用库 `qa_metadata_test_p107`（5433，alembic head `0214`）
> 回退目标 = **上一可用配置**（基线 `6bbbcb82` / alembic `0213`）

## 1. 本包改了什么（决定回退方式）

| 项 | 性质 | 回退方式 |
|---|---|---|
| 迁移 `0214`（`down_revision=0213`） | **纯增列**：`llm_config.capability_type`（NOT NULL，默认 `chat` + CHECK）、`document_index_run.embedding_model`（可空）、`document_index_run.embedding_dimension`（可空） | `alembic downgrade 0213`（drop 三列 + drop CHECK） |
| 行为接线（`model_router_service` / `chat_service` / `chat_usage` / `main` / `openai_client` / `embedding_client` / `llm_retry_policy` / `chat_stream_output`） | 纯代码 | `git checkout -- <文件>`（**保留新模块与新测试**，否则 import 不成立） |

**数据可逆性**：`capability_type` 的信息量是「存量行全是 chat」⇒ 可由默认值**无损重建**；
`embedding_model` / `embedding_dimension` 是**只增的观测字段**，删列即丢弃观测值
（读取侧把 NULL 视为「身份未知」并按既定口径放行 ⇒ 不影响任何业务判定）。

## 2. 演练一：迁移 downgrade / upgrade 往返

```bash
cd backend
export DATABASE_URL="$(sed -n 's/^DATABASE_URL=//p' .env | sed 's#/[^/]*$#/qa_metadata_test_p107#')"
.venv/bin/python -m alembic current          # 0214 (head)
.venv/bin/python -m alembic downgrade 0213   # 0213
.venv/bin/python -m alembic upgrade head     # 0214 (head)
```

| 阶段 | alembic 版本 | `llm_config` 行数 | `document_index_run` 行数 | 退出码 |
|---|---|---|---|---|
| 演练前 | `0214 (head)` | 0 | 1 | 0 |
| downgrade → `0213` 后 | `0213` | 0 | 1 | 0 |
| upgrade → `0214` 后 | `0214 (head)` | 0 | 1 | 0 |

⇒ **往返成功、数据无损**（两次迁移的日志均为
`Running downgrade 0214 -> 0213` / `Running upgrade 0213 -> 0214`，无报错）。

## 3. 演练二：存量行的默认能力值（上线零行为变化）

```sql
INSERT INTO llm_config (model_name, provider, cost_per_1k_input, cost_per_1k_output,
                        max_input_tokens, weight, cost_threshold, is_active, temperature,
                        disable_thinking, created_time, updated_time)
VALUES ('drill-chat-model','openai',0.1,0.2,8000,10,0.05,true,0.3,false, now(), now())
RETURNING capability_type;
```

⇒ 返回 **`chat`**（默认值生效），随即将该演练行删除（`DELETE 1`）。
⇒ 结论：**存量行在迁移后逐字等价于「全部是对话模型」** ⇒ 上线时路由行为零变化
（此前 Chat 选不中 Embedding 模型，是因为两张表根本没有这个维度，而不是靠约定）。

## 4. 演练三：模型停用 / 启用 ⇒ 路由回到预期且计量不丢

口径与证据落在用例里（`app/tests/unit/test_model_gateway_capability.py`、
`app/tests/integration/test_p107_model_gateway.py`）：

| 场景 | 期望 | 用例 |
|---|---|---|
| 停用（`is_active=false`）某对话模型 | 同能力内回退到**其它对话模型**；**不会**落到 embedding 模型 | `TestCapabilityContract::test_fallback_stays_within_same_capability`、`::test_fallback_never_returns_other_capability_model` |
| 只有 embedding 模型可用时发 Chat 请求 | **拒绝**（403/明确提示），不降级 | `::test_chat_request_with_only_embedding_model_is_rejected` |
| 重新启用该对话模型 | 路由**回到该模型**；计量（`session_token_usage`）不丢、不重复 | `test_p107_model_gateway.py` 计量段 |

> 计量口径：**每次调用一条**；重试按既有 `llm_retry_policy` 的上限，
> 不因降级链产生重复计费（见 `metering-coverage.csv`）。

## 5. 生产回滚步骤（若需要）

```bash
# ① 备份（生产）
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > pg_pre_p1-07_$(date +%Y%m%d_%H%M).sql

# ② 降库（用**新镜像**执行 downgrade，旧镜像起不来新库）
docker run --rm --network qa-system_default \
  -v /opt/qa-system/docker/.env:/app/.env:ro \
  qa-backend:offline alembic downgrade 0213

# ③ 回退代码接线（保留新模块/新测试，避免 import 断裂）
git checkout -- backend/app/services/{model_router_service,chat_service,chat_usage}.py \
                backend/app/main.py \
                backend/app/infrastructure/llm/{openai_client,embedding_client}.py \
                backend/app/services/{llm_retry_policy,chat_stream_output}.py

# ④ 换镜像 + 强制重建（worker 与 backend 同镜像，必须一起 recreate）
qa_compose up -d --no-build --no-deps --force-recreate backend agent-orchestration-worker

# ⑤ 复核
docker exec qa-backend alembic current          # 期望 0213
curl -fsS http://localhost:8000/api/v1/health    # 期望 200
```

## 6. 回退的已知副作用（如实登记）

1. `document_index_run` 的 embedding 身份列被丢弃 ⇒ 重建索引后需再跑一次 `0214` 升级补齐
   （**不重建也不影响业务判定**，读取侧按「身份未知」放行）。
2. `llm_config.capability_type` 丢失 ⇒ 全部行回到默认 `chat` ⇒ **embedding 模型会被误标为 chat**
   ⇒ 若期间启用了 embedding 模型条目，回退后必须重新升级并复核这些行。
3. 受控数据路由闸（`system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`）随代码回退而失效 ⇒
   回退窗口内**受控数据可再次流向外部模型** ⇒ 回退期间按 C2 的口径临时放行或停用外部模型。
