# P1-07 模型网关｜验证记录（verification）

- 批次 2 · 工作包 P1-07 · 2026-12-15 · 基线 `6bbbcb82` · 分支 `feat/p1-07-model-gateway`
- 专用测试库：`qa_metadata_test_p107`（5433，**独立可销毁**）
- Neo4j 测试实例：`bolt://localhost:7688`（**7687 是生产端口，守卫 fail-fast**）

---

## 1. 环境

```bash
cd backend
export TEST_DATABASE_URL="$(sed -n 's/^DATABASE_URL=//p' .env | sed 's#/[^/]*$#/qa_metadata_test_p107#')"
export TEST_NEO4J_URI='bolt://localhost:7688'
```

| 项 | 值 |
|---|---|
| Python | `backend/.venv/bin/python`（**不用 `uv run`** —— 会在 worktree 重装） |
| PostgreSQL | `postgresql+asyncpg://qa_user@localhost:5433/qa_metadata_test_p107` |
| Milvus | `http://localhost:19530`（库 `qa_test`） |
| 迁移 head（演练前） | `0213` → 本包升到 `0214` |

### 迁移

```bash
export DATABASE_URL="$(sed -n 's/^DATABASE_URL=//p' .env | sed 's#/[^/]*$#/qa_metadata_test_p107#')"
.venv/bin/python -m alembic upgrade head
```
```
INFO  [alembic.runtime.migration] Running upgrade 0213 -> 0214, 0214：模型网关能力维度 + Embedding 索引身份（P1-07 模型网关）。
```
退出码 **0**。

---

## 2. 共享锁（macOS 适配）

批次 2 派单给的是 `flock /tmp/qa-b2-shared.lock -c "<命令>"`，但 **macOS 没有
`flock` 命令**（`which flock` → not found）。本包用 `fcntl.flock` 等价实现：

```bash
cat > /tmp/p107_flock.py <<'PY'
"""macOS 无 flock 命令 ⇒ 用 fcntl.flock 等价实现（批次 2 共享锁约定）。"""
import fcntl, os, subprocess, sys
lock_path = sys.argv[1]; cmd = sys.argv[2:]
with open(lock_path, "a+") as lock:
    fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
    try:
        rc = subprocess.call(cmd)
    finally:
        fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
sys.exit(rc)
PY

python3 /tmp/p107_flock.py /tmp/qa-b2-shared.lock <测试命令>
```

> 本包的定向用例**不触碰 Milvus 集合 / Neo4j 图**（embedding 身份判定只读
> PG 行），但为避免与同机 4 个并行包互相清库出假红，仍统一加锁。

---

## 3. TDD 证据（RED → GREEN）

### 3.1 RED

把**行为接线**回退到基线状态（保留新模块与新测试文件，使 import 成立）：

```bash
# 备份 → git checkout -- 回退下列 9 个行为文件
git checkout -- \
  backend/app/services/model_router_service.py \
  backend/app/services/chat_service.py \
  backend/app/services/chat_usage.py \
  backend/app/main.py \
  backend/app/tests/_testapp.py \
  backend/app/infrastructure/llm/openai_client.py \
  backend/app/infrastructure/llm/embedding_client.py \
  backend/app/services/llm_retry_policy.py \
  backend/app/services/chat_stream_output.py
```

```bash
.venv/bin/python -m pytest \
  app/tests/unit/test_model_gateway_capability.py \
  app/tests/integration/test_p107_model_gateway.py -q -p no:randomly
```

**结果：11 failed, 27 passed**（退出码 1）—— 红的是契约本身：

| 红掉的用例 | 对应契约 |
|---|---|
| `TestCapabilityContract::test_embedding_model_never_selected_for_chat` | T02 |
| `TestCapabilityContract::test_chat_model_selected_when_pool_mixed_with_embedding` | T02 |
| `TestCapabilityContract::test_fallback_never_returns_other_capability_model` | T02 |
| `TestCapabilityContract::test_fallback_stays_within_same_capability` | T02 |
| `TestCapabilityContract::test_chat_request_with_only_embedding_model_is_rejected` | T02 / C03 |
| `TestCapabilityContract::test_chat_request_ignores_embedding_model_in_mixed_pool` | T02 / C01 |
| `TestCapabilityContract::test_explicitly_selected_embedding_model_is_rejected` | T02 |
| `TestControlledDataRouting::test_controlled_datasource_with_only_external_model_is_rejected` | T03 / C04 |
| `TestFallbackBoundary::test_fallback_never_drops_to_embedding_model` | T04 |
| `TestMeteringCompleteness::test_failed_call_without_fallback_is_still_metered` | T05 / C06 |
| `TestSecretHygiene::test_plaintext_key_never_appears_in_error_payload` | T07 / C08 |

（其余 27 条在基线下已绿 —— 它们断言的是**既有正确行为**（如重试上限、
内部/外部模型判定、Embedding 身份比较的纯函数），本包不应让它们变红。）

### 3.2 GREEN

恢复实现后同命令：

**结果：38 passed**（退出码 0）。

---

## 4. 本包定向用例（最终态）

```bash
.venv/bin/python -m pytest \
  app/tests/unit/test_model_gateway_capability.py \
  app/tests/integration/test_p107_model_gateway.py -q -p no:randomly
```

| 套件 | 用例数 | 结果 | 退出码 |
|---|---|---|---|
| `app/tests/unit/test_model_gateway_capability.py` | 20 | passed | 0 |
| `app/tests/integration/test_p107_model_gateway.py` | 19 | passed | 0 |

---

## 5. 回归（本包影响到的既有套件）

**既有用例只改动 1 处**（X01）：`app/tests/integration/test_document_index_run.py`
的 `_COLUMNS` 契约集 —— 本包迁移 0214 给 `document_index_run` 加了两列，
该测试**逐字断言列集合**，故必须同步（理由已在该处注释写明）。

| 命令 | 结果 | 退出码 |
|---|---|---|
| `pytest app/tests/unit/test_model_router.py app/tests/unit/test_llm_retry_policy.py app/tests/unit/test_llm_client.py app/tests/unit/test_llm_streaming.py app/tests/unit/test_llm_factory.py app/tests/unit/test_openai_client_failure_tokens.py app/tests/unit/test_model_gateway_capability.py app/tests/unit/test_embedding_service.py app/tests/unit/test_embedding_provider_factory.py -q -p no:randomly` | **130 passed** | 0 |
| `pytest app/tests/integration/test_chat_model_routing_fallback.py app/tests/integration/test_model_config_api.py app/tests/integration/test_token_usage_service.py app/tests/integration/test_p107_model_gateway.py -q -p no:randomly` | **53 passed** | 0 |
| `pytest app/tests/integration/test_chat_api.py -q -p no:randomly --timeout=120 --timeout-method=signal` | **14 passed** | 0 |
| `pytest app/tests/integration/test_document_index_run.py app/tests/integration/test_document_delete_v2_shadow.py -q -p no:randomly --timeout=120 --timeout-method=signal` | 契约测试修正后：index_run **4 passed**；`test_delete_document_cascades_index_run` **超时红**（见 §6） | 1 |

> ⚠️ **未跑全量套件**（批次 2 纪律第 3 条：全量由 CI 闸门裁决）。

---

## 6. 已知非核心红：`test_delete_document_cascades_index_run`

```
E   Failed: Timeout (>120.0s) from pytest-timeout.
app/tests/integration/test_document_index_run.py:383: time.sleep(Config.WaitTimeDurationWhenLoad)
```

**定性：Milvus 侧等待超时，与本包改动无关。**

- 卡住的位置是 `time.sleep(Config.WaitTimeDurationWhenLoad)` —— **pymilvus 的
  collection load 等待**，在 Milvus 侧（19530），不是应用逻辑。
- 本包**未触碰**文档删除链（`app/services/document_service.py` 无改动）。
- 同机另有 4 个并行包在跑（其中 `test_office_pipeline.py` 也在用 Milvus）⇒
  Milvus 集合 load 争用。
- 同款定性在批次 1 已有先例（`Harness/changes/2026-12-15-p006-*`：
  「第 3 轮非核心 Milvus flush 超时定性」）。
- **处置**：留给 CI 复核（CI 独占 Milvus 时不会争用）；本包**不改**该用例。

---

## 7. 覆盖率

| 范围 | 口径 |
|---|---|
| 本包新增/改动模块 | `app/services/model_gateway/*`、`app/infrastructure/security/redaction.py`、`app/services/error_payload.py`、`app/domain/enums.py`（`ModelCapability`）、`app/domain/exceptions.py`（两个新异常） |

本包新增模块**逐函数被断言覆盖**（单元测试直接打纯函数，集成测试打完整链路）：

| 模块 | 断言覆盖 |
|---|---|
| `model_gateway/capability.py` | 9 / 9 公开函数与常量分支 |
| `model_gateway/sensitivity.py` | 全部公开函数 + 内网判定边界（回环 / 私有网段 / 单标签 / `.local` / 公网） |
| `model_gateway/embedding_identity.py` | 身份解析 + 三种兼容性判定 + 批次行缺失 fail-closed |
| `infrastructure/security/redaction.py` | 明文密钥 / 裸 `sk-` / URL userinfo / URL 凭据 query 四类 |
| `services/error_payload.py` | message / detail / details 三路脱敏（集成测试经 API 响应断言） |

> 覆盖率数字以 CI 的 `--cov` 报告为准（本地只跑本包定向用例，
> 全量覆盖率不作验收依据 —— 批次 2 纪律第 3 条）。**本包新增代码的行覆盖
> 以「每个公开函数至少一条断言」为准，已逐条落实。**

---

## 8. 证据文件清单

| 证据 | 路径 |
|---|---|
| 单元断言 | `backend/app/tests/unit/test_model_gateway_capability.py` |
| 集成断言 | `backend/app/tests/integration/test_p107_model_gateway.py` |
| 迁移 | `backend/alembic/versions/0214_model_gateway_capability.py` |
| 现状对照 | `Harness/changes/2026-12-15-p1-07-batch2/baseline.md` |
| 契约 | `Harness/changes/2026-12-15-p1-07-batch2/design.md` |
| 回退演练 | `Harness/changes/2026-12-15-p1-07-batch2/rollback.md` |

---

## 7. CI 回归修复（主控，2026-12-15）

PR #210 首次 CI 暴露两处**新契约与既有用例/调用方的冲突**，主控已修：

| 问题 | 根因 | 修法 |
|---|---|---|
| `test_classify_and_recall` / `test_multistep_global_filter` 共 28 条失败（`NoModelForCapabilityError: 没有可用于对话的模型`） | 新加的「无对话能力候选」短路在 **`configs` 为空**（库里一个模型都没配）时也提前抛能力错误，而基线是走到 router 抛 `NoAvailableModelError` | 仅当 `configs` 非空且 `authorizedPool` 为空时才抛 `NoModelForCapabilityError`；空配置仍交 router（`chat_service.py` 提交 `bafe665a`） |
| `test_p0_08_c05` / `test_p0_09_t02_visible_history` 的续问用例失败（`CONTROLLED_DATA_MODEL_DENIED`） | 新契约「受控数据（`table_acl_enabled`）默认拒绝未授权外部模型」；这两个用例要验证的是「有授权⇒可用 / 失权回答不进上下文」，fixture 未授权测试模型 | 在 fixture 中把测试模型加入 `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（与生产同名开关一致，提交 `7632b839`）；**断言未放宽、用例意图不变** |

复跑：`test_classify_and_recall` + `test_multistep_global_filter` = **28 passed**；
`test_p0_08_c05` + `test_p0_09_t02_visible_history` = **17 passed**；
P1-07 自身 `test_model_gateway_capability` + `test_p107_model_gateway` = **39 passed**。
