# P1-07 模型网关｜任务节点清单（tasks）

- 批次 2 · 工作包 P1-07 · 2026-12-15 · 基线 `6bbbcb82`
- 任务书：`docs/1211/1214/QA_Batch2_5_Harness_V1.2/05_P1-07_模型网关_Harness_V1.2.md`

> 每个节点勾选 = 「有可执行断言 / 有证据路径」，不是「文档描述」。

---

## P1-07.T01　能力注册与现状对照【核对】

- [x] **完成判据**　清单覆盖四类能力 × 六个维度，逐格标注「已实现 + 证据路径」或「缺口」；缺口带 `文件:行号`。表格入 `baseline.md`。

**产出**：`baseline.md` §2（四类能力 × 六维度，逐格带证据/缺口行号）
+ §3（通过 / 缺口 / 阻塞三张清单）。

**核查方式**：逐个打开候选位置核实（`model_router_service.py` / `model_config_service.py` /
`crypto.py` / `token_usage_service.py` / `embedding_service.py` / `embedding_provider_service.py` /
`llm_retry_policy.py` / `model_config.py` API / `llm_config`·`session_token_usage`·`embedding_provider` 三表）。

---

## P1-07.T02　路由契约冻结【按缺口补修】

- [x] **完成判据**　契约以可执行断言落地（单测），不是文档描述；既有 `selectFallbackModel` 若已满足则记录证据并跳过实现。

**结论**：`selectFallbackModel` 的**成本/启用/exclude** 语义已满足（证据：
`app/services/model_router_service.py:96`），但**能力维度此前不存在** ⇒ 跨能力降级
在数据层可表达、不可断言 ⇒ 属**缺口**，须补修。

**实现**：
1. `app/domain/enums.py` → `ModelCapability`（chat/embedding/rerank/vision）
2. `llm_config.capability_type`（迁移 0214，`NOT NULL DEFAULT 'chat'` + CHECK）
3. `app/services/model_gateway/capability.py` → 能力池矩阵与过滤（纯函数，不改入参）
4. `app/services/model_router_service.py` → `selectModel` / `selectFallbackModel`
   **共用同一份能力池** ⇒ 降级链天然不跨能力

**断言**：`app/tests/unit/test_model_gateway_capability.py::TestCapabilityContract`（6 条）
+ `app/tests/integration/test_p107_model_gateway.py::TestCapabilityContract`（3 条）。

---

## P1-07.T03　敏感数据路由【按缺口补修】

- [x] **完成判据**　「未授权外部模型」被拒的用例为 RED→GREEN；授权路径不受影响；拒绝时的用户可见提示明确（不是 500 空体）。

**实现**：
1. `app/services/model_gateway/sensitivity.py`
   - 受控口径 = `data_source.table_acl_enabled`（**与数据表权限同源**，不另建一套；
     默认 false ⇒ 零行为变化）
   - 内部/外部模型判定（provider=ollama 或 endpoint 指向回环/私有网段/内网主机名）
   - 授权名单 = `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（运行时可调）
2. `app/domain/exceptions.py` → `ControlledDataModelDenied`（继承 `PermissionDeniedError`
   ⇒ **403**；`classifyError` 归 PERMISSION ⇒ **passthrough 文案直达用户**）
3. `app/services/chat_service.py` → 候选池过**两道闸**；显式选模型同样过闸

**断言**：`test_p107_model_gateway.py::TestControlledDataRouting`（4 条）
+ `test_model_gateway_capability.py::TestControlledDataRouting`（7 条）。

---

## P1-07.T04　故障降级与降级边界【按缺口补修】

- [x] **完成判据**　正常 / 超时 / 失败 / 无候选 / 重试上限 五条路径各有断言；降级链不出现跨能力。

**实现**：
1. 降级池与主模型**同能力**（T02 顺带解决）
2. 候选池为空 ⇒ `NoModelForCapabilityError`（**503** + 明确文案），不再退化为 400/500
3. 受控数据下候选池为空 ⇒ `ControlledDataModelDenied`（**403** + 明确文案）
4. 重试上限**复用** `app/services/llm_retry_policy.py`（`RETRY_MAX_ATTEMPTS=2`、退避 1~4s），**不另建**
5. 强制指定模型时，降级池不再用全量配置（此前可落到无 key 配置）

**断言**：`test_p107_model_gateway.py::TestFallbackBoundary`（4 条）+ `fallback-matrix.csv`（15 条路径）。

---

## P1-07.T05　计量完整性【补证】

- [x] **完成判据**　计量口径表（能力 × 成功/失败/重试 × 是否落库）逐格有证据；缺失的链路补测试。

**产出**：`metering-coverage.csv`（33 格，逐格带证据位置）。

**补的测试**：`test_p107_model_gateway.py::TestMeteringCompleteness`（3 条）：
成功 / 降级（两条口径）/ 失败无候选。

**补的实现**：「失败且无降级候选 ⇒ 计量整条消失」的缺口 ——
新增 `UsageMixin._recordFailedUsage`（用途 `failed_<purpose>`，估算口径，
token 取得到才取，**不伪造**），接线于
`chat_service._callWithFallback` 的两条失败分支。

**登记为后置的计量缺口**（不改，只记）：研究步骤 SQL 生成、特征规则 LLM 解析、
数据质量规则 LLM 生成、导入增强 LLM、本体发现候选生成、文档向量化链路
—— 详见 `metering-coverage.csv` 中「是否落库 = 否(缺口)」的行与 `summary.md` 交接清单。

---

## P1-07.T06　Embedding 版本与索引绑定【按缺口补修】

- [x] **完成判径**　跨版本检索被拒（或按既定口径过滤）的用例 RED→GREEN；判定依据落在**数据或元数据**上，不靠运行时猜测。

**实现**：
1. `document_index_run.embedding_model` / `embedding_dimension`（迁移 0214）
2. 写入侧：记录**实际激活的** provider 模型名 + 维度
   （此前写的是 env 默认模型名 ⇒ 索引行无法判定归属哪个模型）
3. 读取侧：`rag_service._searchDocumentsV2` 在指针过滤后追加身份比对，
   不一致 ⇒ **丢弃命中**（fail-closed）
4. 判定输入全部来自 DB 行（`embedding_provider` 激活行 + `document_index_run` 行）
   ⇒ **不靠运行时猜测**

**兼容口径**：存量行身份为 NULL ⇒ **放行并记账**（`legacy-unknown-identity`），
理由与重建债见 `design.md` §6.4 与 `summary.md`。

**断言**：`test_model_gateway_capability.py::TestEmbeddingIdentityBinding`（4 条）
+ `test_p107_model_gateway.py::TestEmbeddingVersionBinding`（2 条）。

---

## P1-07.T07　密钥与日志卫生【按缺口补修】

- [x] **完成判据**　日志与错误路径扫描用例（构造含密钥的异常）⇒ 断言不出现明文。

**既有事实（记录并跳过重写）**：密文落库（`crypto.py:37-41`）；响应模型不含明文；
业务日志不含明文 key（`model_config_service.py:136-146` 只打字段名）。

**缺口与实现**：**错误详情**这条通道此前会把上游异常原文回传前端。
三道防线：
1. `app/infrastructure/security/redaction.py`（新）
2. `app/services/error_payload.py`（新）+ `app/main.py` + `app/tests/_testapp.py`
   （**生产/测试共用收口**，避免口径分叉）
3. `llm_retry_policy.py` / `chat_service.py` / `chat_stream_output.py`
   的 LLM 异常日志点脱敏

**断言**：`test_p107_model_gateway.py::TestSecretHygiene`（2 条）。

---

## P1-07.T08　回归、恢复演练与交接【交付】

- [x] **完成判据**　演练记录含命令、退出码、实际行为与恢复耗时；交接清单列出后置项与责任人。

- [x] 复跑受影响套件（命令、退出码见 `verification.md`）
- [x] 回退演练（迁移 downgrade + 模型停用/启用 ⇒ 路由回到预期且计量不丢）见 `rollback.md`
- [x] 六份归档 + 专项 CSV 齐备（本目录）
- [x] 交接清单（后置项、接口契约、复跑命令、责任人）见 `summary.md`

---

## 最小验收矩阵对照

| 编号 | 输入与动作 | 预期 | 本批状态 | 断言位置 |
|---|---|---|---|---|
| C01 | 同一能力内多模型可用 | 按既定规则选中其一 | ✅ 已验 | `test_p107_model_gateway.py::TestCapabilityContract::test_chat_request_ignores_embedding_model_in_mixed_pool` |
| C02 | 主模型超时 | 走同能力 fallback；无候选时快速失败并给明确提示 | ✅ 已验 | `TestFallbackBoundary::test_primary_failure_falls_back_to_same_capability_model` / `::test_no_candidate_gives_clear_error_not_500` |
| C03 | Chat 请求且仅 Embedding 模型可用 | 拒绝（跨能力不降级） | ✅ 已验 | `TestCapabilityContract::test_chat_request_with_only_embedding_model_is_rejected` |
| C04 | 敏感标记请求 + 仅外部模型可用 | 拒绝且提示明确 | ✅ 已验 | `TestControlledDataRouting::test_controlled_datasource_with_only_external_model_is_rejected` |
| C05 | 重试达到上限 | 停止重试并报失败 | ✅ 已验 | `TestFallbackBoundary::test_retry_attempts_are_bounded` |
| C06 | 调用失败 / 重试 | 计量口径与文档一致 | ✅ 已验 | `TestMeteringCompleteness`（3 条）+ `metering-coverage.csv` |
| C07 | Embedding 换模型后检索旧索引 | 不混用（拒绝或按口径过滤） | ✅ 已验 | `TestEmbeddingVersionBinding` + `TestEmbeddingIdentityBinding` |
| C08 | 异常路径日志 | 无明文密钥 | ✅ 已验 | `TestSecretHygiene::test_plaintext_key_never_appears_in_error_payload` |
| X01 | 既有用例被改动 | 需说明理由并复跑旧套件 | ✅ **未改动既有用例**（新增两个测试文件 + 新增实现模块） | `verification.md` §回归 |
| X02 | 需新增迁移 | 下一个可用迁移号 + 可逆性 + 演练记录 | ✅ 迁移 `0214`（down_revision=0213）+ `rollback.md` 演练 | `rollback.md` |
