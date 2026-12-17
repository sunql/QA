# D04 · P1-07 模型路由与用量对账 —— 交接清单（summary）

> 包号：**D04 · P1-07**　｜　分支：`feat/v13-d04-p1-07`　｜　基线：`993e7718`（origin/main）　｜　本包提交：`a61a599a` + `cc51945b`（未 push）
> 日期：2026-12-17　｜　责任边界：**公共路由 + 计量能力**
> 交接对象：**A02**（Chat 编排）、**B01**（向量重建）、**D07**（跨线联验）

---

## 1. 本包做了什么（一句话）

把**「受控数据 ⇒ 模型授权」这道闸从 chat 入口下沉到路由器**（于是选主模型 /
旧亲和 / 降级三条路径共用同一份合规集合），把 **SDK 内部重试层与应用层重试
的叠乘收敛成单一总预算**（6 次 ⇒ 2 次），并给**计量流水挂上执行号**以便
按执行号对账（账本 token 合计必须等于响应报告值）。

**没有另建一套并行网关** —— `model_router_service` / `llm_retry_policy` /
`token_usage_service` / `model_gateway/*` 全部保留原样，只在边界补判据。

## 2. 变更清单

### 2.1 新增

| 文件 | 作用 |
|---|---|
| `backend/app/services/model_gateway/authorization.py` | 不可变的 `AuthorizationContext`（受控 + 授权名单 + 数据源 id）+ 交集判定 + **ContextVar 载体**（`recordAuthorization` / `peekAuthorization` / `clearAuthorization`） |
| `backend/app/infrastructure/llm/transient_retry.py` | 重试总预算 SSOT（`TOTAL_ATTEMPT_BUDGET=2` / `SDK_INTERNAL_MAX_RETRIES=0`）+ 瞬态判定 + 有界重试 + `suppressClientRetry()` 抑制开关 |
| `backend/app/services/usage_reconciliation_service.py` | 用量对账：`reconcileUsageRows` / `diffAgainstReported` / `loadUsageRows` |
| `backend/alembic/versions/0217_session_usage_execution_id.py` | 迁移：`session_token_usage.execution_id`（UUID，可空）+ 索引 |
| `backend/app/tests/unit/test_v13_d04_route_authorization.py` | 路由许可交集单测（16 条） |
| `backend/app/tests/unit/test_v13_d04_retry_budget.py` | 重试总预算单测（12 条） |
| `backend/app/tests/unit/test_v13_d04_usage_reconcile.py` | 对账纯函数单测（10 条） |
| `backend/app/tests/unit/test_v13_d04_concurrency_quota.py` | 配额并发占用与释放单测（4 条） |
| `backend/app/tests/integration/test_v13_d04_route_policy.py` | 路由策略集成（5 条，真实 PG + 完整 API 链路） |
| `backend/app/tests/integration/test_v13_d04_usage_reconcile.py` | 用量对账集成（6 条，含 1 条取证型 CSV 输出） |

### 2.2 修改

| 文件 | 改动 |
|---|---|
| `app/services/model_router_service.py` | **许可交集下沉**：候选池在能力过滤**之后**、加权/阈值/**亲和判定之前**再过授权交集；`selectFallbackModel` 同样过交集；交集为空且受控 ⇒ 403 |
| `app/services/chat_service.py` | 计算 `controlled`/`allowlist` → `recordAuthorization(authz)`；`processMessage` finally → `clearAuthorization()`；**新增** `_registerAuthorizationForDatasource()`（供早于 `_buildPipelineContext` 的分支登记交集） |
| `app/services/chat_stream_entry.py` | `processMessageStream` finally → `clearAuthorization()` |
| `app/infrastructure/llm/openai_client.py` | `max_retries=0` + 显式 `timeout`；`complete` / `complete_with_tools` 在并发闸内跑**有界重试**；`completeStream` **只**重试「建流」（未产出 chunk ⇒ 重发安全） |
| `app/infrastructure/llm/embedding_client.py` | 同上（无流式） |
| `app/services/llm_retry_policy.py` | 重试窗口内 `suppressClientRetry()` ⇒ 两层不叠乘；重新导出总预算 SSOT |
| `app/config.py` | `LLM_REQUEST_TIMEOUT_SECONDS`（默认 120）/ `LLM_SDK_MAX_RETRIES`（默认 0） |
| `app/services/token_usage_service.py` | `recordUsage(executionId=...)` ⇒ 未给出时自动取 `execution_recorder.peekExecution()` |
| `app/domain/models.py` | `SessionTokenUsage.execution_id`（UUID，可空）+ 索引 |
| `app/services/chat_domain.py` | **两处**在解析 LLM 客户端前登记交集（供应商风险 / Agent 直调） |
| `app/services/chat_l4.py` | **一处**在解析 LLM 客户端前登记交集（L4 Agent 循环） |
| `app/services/chat_helpers.py` / `chat_multistep.py` / `chat_stream_multistep.py` / `chat_usage.py` / `chat_stream_output.py` / `chat_stream_query.py` | **净零**（中途试过逐层传参，因替身形状问题已**全部回退**，见 §5） |

### 2.3 刻意未改动

- `app/services/execution_recorder.py`（A02 域内）
- `app/services/model_gateway/capability.py`、`sensitivity.py`、`embedding_identity.py`
  （P1-07 批 2 的成果，原样复用）
- 向量发布链 / Milvus（B01 域内）
- `app/services/agent_orchestration_*`（A02 / D05 域内）
- `frontend/**`（本包无前端改动）
- `.github/ci-core-test-set.json`（判据文件由批次末统一入集）

## 3. 逐项执行清单结论（详见 `tasks.md`）

| 编号 | 结论 |
|---|---|
| **D04.01** | ✅ **已有证据** —— `route-policy.csv`（25 行：能力 / 数据主体 / 数据级别 / 供应商 / 闸门 / 计量落点 / 缺口）。rerank、vision **无入口 ⇒ 只登记缺失，不虚报接入**；OCR 是 sidecar ⇒ 写「不适用」 |
| **D04.02** | ✅ **需修改（已落地）** —— 许可交集下沉到路由层；指定模型 / 旧亲和 / 降级三条路径都重新判定；**空名单 ⇒ provider 调用计数 = 0**（集成断言）。⚠️ doc_qa / wiki_qa / 研究 / 报表 的入口**无 `datasourceId`** ⇒ 无法判定受控 ⇒ **外部待验**（不虚报） |
| **D04.03** | ✅ **需修改（已落地）** —— SDK 内部层关闭（`max_retries=0`）+ 显式超时；客户端层有界重试 + 应用层抑制 ⇒ **总尝试 6 ⇒ 2**；配额并发占用与释放**仅补测**（实现本已正确）。⚠️ 编排 run 级硬配额**外部待验**（A02 / D05 域内） |
| **D04.04** | ✅ **需修改（已落地）** —— 迁移 0217 + 计量挂执行号 + 对账服务；账本 token 合计 == 响应报告值（差 0）⇒ 不漏记不双计；chat 的调用**不冒领** wiki 账本。模型/维度切换**零改动**（沿用 0214，换版走新索引交 B01） |

## 4. 验收矩阵结论（详见 `verification.md` §4）

| 编号 | 结论 |
|---|---|
| P1-07.X01 旧亲和但授权已撤 | ✅ 通过（单测 2 + 集成 2） |
| P1-07.X02 超预算 + 便宜模型禁外发 | ✅ 软预算部分通过（单测 2 + 集成 1）；⚠️ 硬配额部分**外部待验** |
| P1-07.X03 超时/限流/永久错误 | ✅ 通过（瞬态重试 1 次；永久错误 0 次；总尝试 == 2） |
| P1-07.X04 并发争用最后配额后取消 | ✅ 通过（4 条） |
| P1-07.X05 同维/异维换版 | ✅ 已有证据（0214 身份绑定，沿用批 2）；⚠️ 重建证据**外部待验**（B01） |
| P1-07.X06 流式已出首段再失败 | ✅ 已有证据（沿用批 2）+ 本包补「只重试建流」 |
| P1-07.X07 重排/视觉未配置 | ✅ 通过（单测 3） |
| P1-07.X08 失败后成功再重放 | ✅ 通过（留痕行 + 账本 == 报告值 + 密钥卫生沿用批 2） |
| P1-07.V13-01 未授权外部请求 0 次 | ✅ 通过（provider 替身计数 == 0） |
| P1-07.V13-02 断流/失败有记录、成功调用无漏记双计 | ✅ 通过（tokenDelta == 0） |

## 5. 过程中踩到并修正的坑（供 review 参考）

1. **替身形状 ≠ 生产形状**：给 `ModelRouterService.selectModel` 加 `authorization`
   参数 ⇒ 仓内**十余处**测试替身（`def selectModel(self, configs, prompt, ctx)`）
   全部 `TypeError` ⇒ 7 个既有用例红。
   ⇒ **改用 ContextVar 承载许可交集**，路由器的公开签名**零变化** ⇒ 替身与生产
   代码都无需改。（中途逐层传参的改动已**全部回退**，本包对这些文件净零。）
2. **上下文残留**：ContextVar 在测试里（同任务连续多次请求）会残留上一轮的
   「受控 + 名单」⇒ 在 chat 入口的 `finally` 里 `clearAuthorization()`。
3. **亲和窗口按计量行数计**：一轮 chat 落 4 行 ⇒ 默认窗口 3 **一轮即失效**
   ⇒ 任何依赖亲和的用例必须放大窗口（本包 X01 集成用例设为 100）。
4. **执行号可能为空且是对的**：计划阶段的调用**先于**执行号建立 ⇒ `nl2sql` 行
   的 `execution_id` 为 NULL（实测见 `usage-diff.csv`）⇒ 对账归入「未归属执行」，
   **不编造号**。
5. **成本舍入**：账本列是 `Numeric(10,6)` ⇒ 对账的成本判据用 1e-6 容差，
   token 判据则**逐个相等**（差 1 个就是重复或漏记）。
6. **早退分支绕过闸门（取证漏判，已修正，提交 `cc51945b`）**：
   「chat 入口之内 ⇒ 自动继承交集」的推断**不成立** —— 供应商风险 / Agent 直调 /
   L4 三条分支在 `_buildPipelineContext` **之前**就解析出 LLM 客户端 ⇒
   交集尚未登记 ⇒ 绕过授权闸。修正 = 在解析客户端前显式登记
   （`_registerAuthorizationForDatasource`）。⇒ **凡是有「早退分支」的编排，
   都不能假设「入口级上下文」自动覆盖**。

## 6. 交接件（→ A02 / B01 / D07）

| 文件 | 内容 | 接收方 |
|---|---|---|
| `route-policy.csv` | 全部 LLM/embedding 调用路径 × 能力/主体/数据级别/供应商/闸门/计量落点/缺口 | A02 / B01 / D07 |
| `usage-diff.csv` | 一次真实 chat 的**实测**对账行（账本 vs 报告值，delta = 0） | A02 / B01 / D07 |
| `reject-tests.md` | 31 条拒绝/降级/放行负例及其自动化节点与实测结论 + 未执行项及复跑命令 | D07 |
| `baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` | 六件套 | D07 |

## 7. 未完成项 / 后置项（含责任人与复跑条件）

| # | 项 | 为什么没在本包做 | 责任人 | 复跑条件 |
|---|---|---|---|---|
| P1 | **doc_qa / wiki_qa / 研究 / 报表 的受控授权闸** | 这四个入口的请求体**没有 `datasourceId`** ⇒ 无法按「表级数据权限」判定受控。**不另立第二套敏感判定**（P1-07 批 2 的口径原则）⇒ 登记为缺口，不虚报 | 产品侧（补 `datasourceId` 或另立口径）+ 各入口负责人 | 口径确定后按 `test_v13_d04_route_policy.py` 同款模板补测 |
| P2 | **编排 run 级硬配额**（iteration/tool/cost/time）的并发占用与释放核验 | 属 A02 / D05 域内；本包只取证其用**行锁**（`with_for_update` + `populate_existing`）串行判定 ⇒ 不存在并发超发 | A02 / D05 | 与编排相关用例同跑 |
| P3 | **向量换版重建证据** | B01 域内；本包零改动向量发布链 | B01 | `Harness/changes/2026-12-16-v13-b01-p0-02/` 的恢复演练 |
| P4 | **5 条无计量链路 + 2 条 embedding 无计量** | 涉及研究 / 特征规则 / DQ 规则 / 导入 / 本体发现 / 文档向量化 / 查询向量写入七个子系统 | 各子系统负责人 | 见 `route-policy.csv` 的「无计量-缺口」行 |
| P5 | **迁移号 `0217` 的批次内协调** | 同批多线并行；若他包也占 `0217` ⇒ 按批次合并顺序顺延 | 批次主控 | 合并前统一 renumber 并复跑 `alembic check` |
| P6 | **生产灰度下的真实 provider 调用计数** | 本包不部署生产、不外发 | 发布负责人 / D07 | 按 D07 清单执行 |
| P7 | **覆盖率数字** | 未单跑覆盖率（避免与 P0-06 判据文件冲突）；行为由 49 单测 + 11 集成逐条覆盖 | 批次门禁统一裁决 | 见 `verification.md` §6 的命令 |

## 8. 上线前置（**必读**）

1. **迁移号协调**（P5）。
2. **受控数据授权名单**：受控数据的语义是「**默认拒绝**」（名单为空 ⇒ 无外部
   模型被授权）。生产若现役外部模型处理受控数据，**必须先写**
   `system_config.LLM_CONTROLLED_DATA_ALLOWED_MODELS`（逗号分隔 `model_name`），
   否则受控数据源的问答会**明确失败**（403）。
   - 未开表级权限的数据源（默认 `table_acl_enabled=false`）**完全不受影响**
     ⇒ 灰度期零行为变化。
3. **超时口径变更**：LLM 请求超时从 SDK 默认 600s 收紧到 120s
   （`LLM_REQUEST_TIMEOUT_SECONDS`）。若现役 provider 偶发 >120s 的慢响应，
   上线前先把该 env 调回 600。

## 9. 最终判定

| 判定项 | 结论 | 依据 |
|---|---|---|
| **能否交接** | ✅ **可以** | 六个专项文件 + 三件交付件齐备；全部自动化节点可复跑（命令与环境别名已登记）；未执行项已写明原因与复跑命令 |
| **能否验收** | ✅ **可以（D04 包内范围）** | §4 矩阵 X01–X08 / V13-01 / V13-02 逐项有结论与绑定节点；8/10 项完全通过，2 项（X02 硬配额部分、X05 重建证据）明确标为**外部待验**并写明责任人与复跑条件 |
| **是否可启用** | ⚠️ **本包不可单独启用** | ① 迁移 `0217` 需批次主控协调编号；② 生产启用前必须写授权名单 + 确认超时口径；③ 受影响入口（受控数据源的 chat）在**灰度观测**下才能开；**本包未部署生产、未外发、未代签** ⇒ 生产放行由 D07 / 发布负责人裁决 |

## 10. 提交清单（分支 `feat/v13-d04-p1-07`，**未 push**）

| commit | 内容 |
|---|---|
| `a61a599a` | 代码主体：许可交集下沉路由层 / 重试总预算统一 / 迁移 0217 + 执行号对账 |
| `1f79df3f` | 归档：六件套 + `route-policy.csv` / `usage-diff.csv` / `reject-tests.md` |
| `31f3066b` | 归档补记：迁移落库自证 + `alembic check` 既有漂移说明 |
| `cc51945b` | 代码修正：早期 LLM-resolution 分支（供应商风险 / Agent 直调 / L4）也过许可交集 |
| `9a67e24f` | 归档更正：早期分支覆盖面的结论（§2.5 / §5.6 / tasks / route-policy / reject-tests） |
| `f9ece922` | 归档更正：本包用例计数（49 单测 + 11 集成） |
| `a983288c` | chore：早期分支登记时「数据源读失败」日志降噪（不打堆栈） |

基线：`993e7718`（origin/main）。

## 11. 合并注意事项

- 本包与**未合并的 A02 PR #229** 同改 `chat_service.py` / `chat_stream_entry.py`
  （本包只登记/清理许可交集上下文；**不碰** #229 的执行号 / 幂等 / 取消逻辑）。
  ⇒ 建议 **A02 先合、本包后合**。
- 本包**未 push**（按纪律由负责人合并）。
