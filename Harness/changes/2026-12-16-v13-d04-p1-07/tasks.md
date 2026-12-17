# D04 · P1-07 任务台账（tasks）

> 包号：D04 · P1-07　｜　基线：`993e7718`　｜　本包提交：`a61a599a` + `cc51945b`　｜　日期：2026-12-17
> 状态标记：**已有证据**（复用既有实现且证据充分）｜**仅补测**（不改实现，补自动化断言）
> ｜**需修改**（确认缺陷 ⇒ 先写失败用例 ⇒ 最小修改 ⇒ 复跑）｜**外部待验**（需别的包/环境/生产）

---

## D04.01 —— 列实际调用路径（能力 / 主体 / 数据级别 / 供应商）

| # | 动作 | 状态 | 证据 / 结论 |
|---|---|---|---|
| D04.01.1 | 枚举全部 LLM / embedding 调用入口 | **已有证据** | `route-policy.csv`（25 行，覆盖 chat 同步/流式/多步/澄清/图表标签/显式模型、L4、供应商风险、Agent 直调、doc_qa、wiki_qa、wiki 向量、学习、研究、报表、合同条款、文档关系、假设、特征规则、DQ 规则、导入增强、本体发现、文档向量化、查询向量、OCR、rerank、vision） |
| D04.01.2 | 标注能力 / 数据主体 / 数据级别 / 供应商 | **已有证据** | `route-policy.csv` 同表；「供应商」列区分 **内部**（ollama / 回环 endpoint）与**外部**（公网代理 / 云 API），判据见 `model_gateway/sensitivity.py::isInternalModel` |
| D04.01.3 | **无客户端的只登记缺失，不虚报接入** | **已有证据** | rerank / vision：**无调用入口** ⇒ `route-policy.csv` 状态列写「缺口-入口不存在」；OCR 是 sidecar（非 LLM）⇒ 写「不适用」而非「已接入」 |
| D04.01.4 | 计量缺口复核 | **已有证据** | 5 条 chat 链 + 2 条 embedding 链无计量（沿用 P1-07 批 2 `metering-coverage.csv`，本包复核行号仍在） |

## D04.02 —— 在原路由强制许可交集

| # | 动作 | 状态 | 证据 / 结论 |
|---|---|---|---|
| D04.02.1 | 取证：授权闸此前只在 chat 入口 | **已有证据** | `baseline.md` §G01（6 个路由调用点逐一列出，5 处无授权闸） |
| D04.02.2 | 把许可交集**下沉到路由器** | **需修改** | 新增 `model_gateway/authorization.py`；`model_router_service.py` 的 `selectModel` / `selectFallbackModel` 在能力过滤之后做交集（交集在**亲和判定之前**） |
| D04.02.3 | 指定模型重新判定 | **已有证据** | chat 显式分支既有能力闸（422）+ 授权闸（403）；本包未改语义，补集成断言 |
| D04.02.4 | **旧亲和**重新判定 | **需修改** | 路由器亲和分支改为在**交集之后**取 `priorModelId` ⇒ 撤授权的旧模型被排除（单测 2 条 + 集成 2 条） |
| D04.02.5 | **降级**重新判定 | **需修改** | `selectFallbackModel` 内做交集；合规集合为空 ⇒ 返回 `None`（上层明确失败） |
| D04.02.6 | 受控数据**空名单**拒绝外部调用，**模拟供应商计数 = 0** | **需修改** | 集成用例用**会计数的** provider 替身断言 `llm.calls == 0`（`test_v13_d04_route_policy.py`） |
| D04.02.7 | 软预算降级只在合规集合内（X02） | **需修改** | 路由器的「超预算 → 最便宜」与「超阈值 → 最便宜」两处都改为在**合规集合**里挑（单测 2 条 + 集成 1 条） |
| D04.02.8 | rerank / vision 未配置 ⇒ 明确不可用（X07） | **需修改** | 能力闸先于授权闸判定（单测 3 条） |
| D04.02.9 | 覆盖其它入口（L4 / 供应商风险 / doc_qa / wiki_qa / 研究 / 报表） | **需修改（chat 内三条早退分支已补）+ 外部待验** | ⚠️ 取证时误判「chat 入口之内 ⇒ 自动继承交集」，**已修正**（提交 `cc51945b`）：供应商风险 / Agent 直调 / L4 三条分支在 `_buildPipelineContext` **之前**就解析 LLM 客户端 ⇒ 交集未登记 ⇒ 绕过闸门；已新增 `_registerAuthorizationForDatasource` 并在三处接线（单测钉死顺序不变量）。doc_qa / wiki_qa / 研究 / 报表 的请求体**无 `datasourceId`** ⇒ **无法**按「表级数据权限」判定受控 ⇒ 登记为缺口（`route-policy.csv`），**不虚报**已接入。需产品侧补 `datasourceId` 或另立敏感口径 |

## D04.03 —— 配额并发占用与释放 + 统一重试总预算

| # | 动作 | 状态 | 证据 / 结论 |
|---|---|---|---|
| D04.03.1 | 取证：SDK 内部重试 × 应用层重试**叠乘**（3×2=6） | **已有证据** | `baseline.md` §G03（实测 SDK 默认 `max_retries=2` / `timeout=600s`） |
| D04.03.2 | 关闭 SDK 内部重试层 + 显式超时 | **需修改** | `openai_client` / `embedding_client`：`max_retries=0` + `timeout=LLM_REQUEST_TIMEOUT_SECONDS`（默认 120s） |
| D04.03.3 | 客户端层承担唯一的同模型重试 | **需修改** | 新增 `infrastructure/llm/transient_retry.py`（瞬态判定 + 有界重试 + 退避） |
| D04.03.4 | 应用层重试窗口内**抑制**客户端层重试（不叠乘） | **需修改** | `llm_retry_policy._retryWithBackoff` 包在 `suppressClientRetry()` 内；单测断言真实调用次数 == 2（不是 4） |
| D04.03.5 | 配额并发占用与释放（X04） | **仅补测** | 并发闸实现**已正确**（`async with` ⇒ 异常/取消都归还）；补 4 条单测：不超发 / 等待者取消不泄漏 / 持有者取消归还 / 被取消者从未发起调用（用量一致） |
| D04.03.6 | 硬配额（编排 run 级 iteration/tool/cost/time） | **外部待验** | `agent_orchestration_store.assertExecutionAllowed` 用**行锁**（`with_for_update` + `populate_existing`）串行判定 ⇒ 不存在并发超发。本包**未改**该子系统（A02 / D05 域内）⇒ 登记待验 |
| D04.03.7 | 超时 / 取消 / 429 / 无候选 / 异常**均结束计量** | **已有证据 + 仅补测** | 失败路径计量（`failed_*`）与降级留痕（`fallback_*`）在 P1-07 批 2 已实现；本包补「降级路径整体对账」（账本 == 报告值）与「重试次数有界」断言 |

## D04.04 —— 按 executionId 对账 + 账本防重复

| # | 动作 | 状态 | 证据 / 结论 |
|---|---|---|---|
| D04.04.1 | 取证：计量流水**无执行号** | **已有证据** | `baseline.md` §G04（`session_token_usage` 只有 `session_id`） |
| D04.04.2 | 计量行挂执行号 | **需修改** | 迁移 `0217_session_usage_execution_id.py`（UUID，可空 + 索引）+ ORM 字段 + `TokenUsageService.recordUsage(executionId=)` 自动取 `execution_recorder.peekExecution()` |
| D04.04.3 | 对账服务（按 executionId 归并 + 与报告值比对） | **需修改** | 新增 `services/usage_reconciliation_service.py`（纯函数 `reconcileUsageRows` / `diffAgainstReported` + 读侧 `loadUsageRows`） |
| D04.04.4 | **Wiki / 向量既有账本防重复** | **需修改 + 仅补测** | 三个账本刻意分表；本包加断言：chat 的调用**不**出现在 wiki 账本；账本 token 合计 == 响应报告值（差 0） |
| D04.04.5 | 模型 / 维度切换交 B01 走新索引 | **已有证据（零改动）** | 沿用迁移 0214 `model_gateway/embedding_identity.py`（不符 ⇒ fail-closed 丢弃旧索引命中）；本包**不碰** Milvus 发布链 |
| D04.04.6 | 逐入口测试**开关关闭** | **需修改 + 仅补测** | 每个新增能力都有「关闭即等价旧行为」的分支（见 `design.md` §5.6），逐条有自动化节点 |

## 跨项：迁移编号协调

| 项 | 内容 |
|---|---|
| 本包占用 | `0217`（基于 head `0216`） |
| 风险 | 同批次其它线（D05 / D06 / D07 / A02 / B01 …）若也占 `0217` ⇒ 合并前统一 renumber |
| 可逆性 | `execution_id` 是**只增的观测字段** ⇒ downgrade 直接 drop 列 + 索引即可，无数据损失 |
| 协调人 | 批次主控（与 P1-07 批 2 的 P7 同一处置口径） |

## 跨项：与未合并 PR #229（A02）的关系

- #229（`feat/v13-a02-p1-01`）改的是 Chat 编排 / 执行号 / 幂等 / 取消；
- 本包**不依赖** #229：`execution_recorder.beginExecution` / `currentOrNewExecution`
  已在 main（`8234970b` 起的 `2026-12-16-p101-execution-id-entries`）；
- 本包与 #229 的**重叠面**：都碰 `chat_service.py` / `chat_stream_entry.py`
  （本包只在两处登记/清理许可交集上下文），**不碰** #229 的执行号 / 幂等 / 取消逻辑；
- ⇒ 合并冲突面**小**，但同文件 ⇒ 由负责人按顺序合并（建议 A02 先合，本包后合）。
