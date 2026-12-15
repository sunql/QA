# P1-07 模型网关｜Harness 开发任务书 V1.2（批次 2）

QA-System · 2026-12-15 · 批次 2 · 顺序 13/25（主计划第 2 批第 4 包）

> **本文件可独立使用。** 它是 P1-07 唯一的独立任务书（此前 P1-07 只有
> `docs/1211/03_P1详细设计_V1.0.md` §P1-07 的 6 行概要，没有可勾选节点）。
> 依据：`docs/1211/1214/QA_ONT_Harness_V1.1/QA_P0_P1_ONT_Development_Plan_20261214_V1.0.md`
> §2 表第 13 行 + §5 P1-07 节点 + `docs/1211/03_P1详细设计_V1.0.md` §P1-07。
> 批次纪律见同目录 `00_批次2_派单说明_V1.2.md`。

## 1. 直接交给实现者的指令

在 sunql/QA 中执行 P1-07。本文件可独立使用。读取适用的 `AGENTS.md` / `CLAUDE.md` /
`Harness/agents/owner.md` 与对应规则、同主题既有变更记录。以工作区实际 HEAD 为准；
比对批次 2 冻结基点（见派单说明），**禁止覆盖他人改动或重置分支**。
先列**通过、缺口、阻塞**三张清单，再完成本批所有可执行项：实现、测试、回退演练、归档。
不要停在方案层。

**已有实现先核查再动手**（本包是"统一覆盖待核"，不是"从零建"）：仓内**已有**模型选择、
降级、计量与密钥加密实现 ⇒ 逐条核对「已满足 / 缺证 / 缺口」，**只补缺证与缺口**，
不要重写既有实现，不要另建并行的一套网关。

**执行规则**：复用项找到等价实现与适用证据就记录路径并跳过开发；证据不足先跑原测试；
覆盖不足只补测试；只有可复现缺口才先写失败用例再最小修复，最后复跑相关旧套件。
对后置项仅登记接口、责任人和复跑条件。勿因一个外部依赖不可用而停止其他工作。

## 2. 目标与范围

统一**模型请求、路由与计量**：Chat / Embedding / Rerank / Vision 四类能力的注册与选择、
超时与并发与配额、敏感数据路由约束、故障降级边界、Embedding 版本与索引绑定，
以及**每次调用可统计**（Token 与成本）。

**不在本包范围**：模型配置的增删改查 UI（既有 `frontend/src/pages/ModelConfigPage.tsx` 不动）、
向量底座切换（批 3a/3b 另批）、语义发布（另批）。

## 3. 现状核查及代码定位（**先核实再下结论**）

候选定位（**必须逐个打开核实，记 commit SHA 与行号**；路径可能已移动）：

| 关注面 | 候选位置 |
|---|---|
| 模型配置与密钥加密 | `backend/app/services/model_config_service.py`（`ModelConfigService`）、`backend/app/infrastructure/security/crypto.py`（Fernet） |
| 路由与降级 | `backend/app/services/model_router_service.py`（`ModelRouterService.selectModel` / `selectFallbackModel` / `estimatePromptCost` / `_weightedChoice` / `_fallbackChoice`） |
| 计量 | `backend/app/services/token_usage_service.py`、`backend/app/services/wiki_token_usage_service.py`、`backend/app/services/l4_token_profile*.py`、`session_token_usage` 表 |
| Embedding 侧 | `backend/app/services/embedding_service.py`、`embedding_provider_service.py`、`backend/app/api/v1/embedding_provider.py`、`embedding_provider` 表 |
| 重试与超时 | `backend/app/services/llm_retry_policy.py`、`backend/app/services/llm_json_fence.py` |
| 管理面 API | `backend/app/api/v1/model_config.py` |
| 数据模型 | `llm_config`（provider / model_name / cost_per_1k_input / cost_per_1k_output / max_input_tokens / weight / cost_threshold / is_active / temperature / disable_thinking / api_key_encrypted）、`session_token_usage`、`embedding_provider` |

**必须回答的现状问题**（写进 `Harness/changes/<日期>-p1-07-batch2/baseline.md`）：

1. 四类能力（Chat / Embedding / Rerank / Vision）**各自是否已有独立调用入口**？
   还是 Chat 走 `model_router_service`、Embedding 走独立 provider、Rerank/Vision 尚无？
2. `selectModel` 的输入维度是什么（provider？能力类型？成本阈值？权重？），
   **同一能力类型之外是否可能互相降级**（例如 Chat 降级到 Embedding 模型）？
3. 计量写入点在哪几条链路（chat / streaming / 多步 / wiki / embedding），
   **是否每条都落 `session_token_usage`**？失败/重试的调用是否重复计费？
4. 密钥是否**只以密文落库、且不进日志**（`api_key_encrypted` + 日志脱敏）？
5. Embedding 模型变更后，**既有索引是否会被混用**（向量与 embedding 版本绑定）？

## 4. 可勾选增量任务

### P1-07.T01　能力注册与现状对照【核对】
建立四类能力（Chat / Embedding / Rerank / Vision）的**能力清单**：每类列出
「配置来源 / 调用入口 / 计量落点 / 超时与重试 / 降级候选 / 现状缺口」。
- [ ] **完成判据**　清单覆盖四类能力 × 六个维度，逐格标注「已实现 + 证据路径」或「缺口」；
  缺口必须带 `文件:行号`。表格入 `baseline.md`。

### P1-07.T02　路由契约冻结【按缺口补修】
冻结**能力类型不串**的路由契约：同一能力内按既有规则（成本阈值 / 权重 / fallback）选择，
**跨能力不得降级**（Chat 失败不得落到 Embedding 模型；Embedding 失败不得落到 Chat 模型）。
- [ ] **完成判据**　契约以可执行断言落地（单测），不是文档描述；
  既有 `selectFallbackModel` 若已满足则记录证据并跳过实现。

### P1-07.T03　敏感数据路由【按缺口补修】
带敏感标记/受控数据的请求**不得路由到未授权的外部模型**；判定口径与数据表权限同源
（复用既有 `assertSensitiveAccessCurrent` 口径，不另建一套）。
- [ ] **完成判据**　「未授权外部模型」被拒的用例为 RED→GREEN；授权路径不受影响；
  拒绝时的**用户可见提示**明确（不是 500 空体）。

### P1-07.T04　故障降级与降级边界【按缺口补修】
主模型超时/失败 → 走既有 fallback；**fallback 候选集不得为空**（无可用模型时快速失败并给明确提示），
**不得无限重试**，重试次数与退避须有上限（复用 `llm_retry_policy`）。
- [ ] **完成判据**　正常 / 超时 / 失败 / 无候选 / 重试上限 五条路径各有断言；
  降级链**不出现跨能力**。

### P1-07.T05　计量完整性【补证】
每类能力的每次调用（成功 / 失败 / 重试）都能在 `session_token_usage` 查到对应记录，
且**重试不重复计费**（或按既定口径重复，必须在文档写明）。
- [ ] **完成判据**　计量口径表（能力 × 成功/失败/重试 × 是否落库）逐格有证据；
  缺失的链路补测试。

### P1-07.T06　Embedding 版本与索引绑定【按缺口补修】
Embedding 模型/版本变更后，**旧索引不得被新模型混用检索**；
文档/索引行必须能判定其 embedding 模型与版本。
- [ ] **完成判径**　跨版本检索被拒（或按既定口径过滤）的用例 RED→GREEN；
  判定依据落在**数据或元数据**上，不靠运行时猜测。

### P1-07.T07　密钥与日志卫生【按缺口补修】
密钥**只以密文落库**；请求/响应日志、错误消息、审计记录**不得出现明文密钥**。
- [ ] **完成判据**　日志与错误路径扫描用例（构造含密钥的异常）⇒ 断言不出现明文。

### P1-07.T08　回归、恢复演练与交接【交付】
复跑受影响套件；做一次**回退演练**（停用/启用某模型配置 ⇒ 路由回到预期且计量不丢）；
产出 `Harness/changes/<日期>-p1-07-batch2/` 六份归档 + 交接清单。
- [ ] **完成判据**　演练记录含命令、退出码、实际行为与恢复耗时；交接清单列出后置项与责任人。

## 5. 最小验收矩阵

| 编号 | 输入与动作 | 预期 | 本批状态 |
|---|---|---|---|
| P1-07.C01 | 同一能力内多模型可用 | 按既定规则选中其一 | 待复验 |
| P1-07.C02 | 主模型超时 | 走同能力 fallback；无候选时快速失败并给明确提示 | 待复验 |
| P1-07.C03 | Chat 请求且仅 Embedding 模型可用 | 拒绝（跨能力不降级） | 待复验 |
| P1-07.C04 | 敏感标记请求 + 仅外部模型可用 | 拒绝且提示明确 | 待复验 |
| P1-07.C05 | 重试达到上限 | 停止重试并报失败 | 待复验 |
| P1-07.C06 | 调用失败 / 重试 | 计量口径与文档一致 | 待复验 |
| P1-07.C07 | Embedding 换模型后检索旧索引 | 不混用（拒绝或按口径过滤） | 待复验 |
| P1-07.C08 | 异常路径日志 | 无明文密钥 | 待复验 |
| P1-07.X01 | 既有用例被改动 | 需说明理由并复跑旧套件 | 待验证 |
| P1-07.X02 | 需新增迁移 | 下一个可用迁移号 + 可逆性 + 演练记录 | 待验证 |

## 6. 验证命令与证据

先确认应用、测试与 Alembic 实际连接均为**独立可销毁的专用 PG**（批次 2 每包一库，
见派单说明）；**不得使用生产数据、真实外发、共享库写入或 SQLite 替代 PG 验收**。
从仓库根目录运行；旧路径若已移动则替换为同一测试的实际位置。
记录命令、退出码、通过/失败/跳过、覆盖率与原始证据相对路径。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_model_router_service.py)
  for suite in "${suites[@]}"; do test -f "$suite" || echo "缺: $suite"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
```

> 只覆盖起始回归。**本地只跑本包的定向用例**；涉及 Milvus / Neo4j 共享状态的用例
> 必须用派单说明里的 flock 锁串行执行（或留给 CI 复核），避免与同机其它包互相清库出假红。

**专项交付**　`baseline.md`（四能力现状对照表）、`design.md`（路由与降级契约）、
`access.csv`（调用入口 × 能力 × 计量落点 × 权限）、`fallback-matrix.csv`、
`metering-coverage.csv`、`rollback.md`（回退演练）、`verification.md`、`summary.md`。

## 7. 回退、归档与交接

- **回退**：本包默认**不改数据模型**；若确需迁移，必须给出下一个可用迁移号、
  数据可逆性、downgrade 边界与演练记录，并先冻结「回退目标 = 上一可用配置」。
- **归档**：`Harness/changes/<日期>-p1-07-batch2/` 下 `baseline.md` / `design.md` /
  `tasks.md` / `verification.md` / `rollback.md` / `summary.md` + 专项 CSV。
- **交接**：列出未完成项、接口契约、复跑命令与责任人。

## 8. 全局约束（违反即算问题）

1. **不可变数据**：始终创建新对象，禁止原地修改。
2. **SQL 安全**：业务查询仅允许只读 SELECT，经 SQL Guard 校验。
3. **Token 计量**：每次 LLM 调用必须记录 Token 消耗与成本（**本包的核心判据之一**）。
4. **TDD**：先写测试（RED）→ 实现（GREEN）→ 重构（IMPROVE），覆盖率 ≥ 80%。
5. **小文件**：200–400 行为宜，不超过 800 行；函数 < 50 行；嵌套 ≤ 4 层。
6. **显式错误处理**：每层显式处理；UI 层给友好提示，服务端记录详细上下文。
7. **密钥纪律**：**绝不硬编码密钥**；`SECRET_KEY` 必须**复用**，绝不重新生成。
8. **真实数据库测试**：后端测试必须用真实 PostgreSQL + 完整 API 链路 + 真实数据库对象，
   **禁止 sqlite 内存库 + 直接调用 service**。
9. **不改判据文件**：`.github/ci-core-test-set.json` 由 P0-06 统一在批次末一次性入集，
   **本包不得修改**。
10. **不自行**：不推送、不合并、不发版、不回填生产、不改远端规则。
