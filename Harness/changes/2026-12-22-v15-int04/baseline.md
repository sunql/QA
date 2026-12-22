# INT-04 基线（baseline）与 T01 盘点

- **任务包**：V1.5.1 · A 线 · INT-04 双应用真实接入与独立恢复（第 1 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.1/A_AI与问答/INT-04_双应用真实接入与独立恢复.md`
- **worktree**：`.worktrees/v15-a`（分支 `feat/v15-int04`）
- **基线 HEAD**：`c3acbdc1`（`origin/main`）
- **迁移头**：`0225`（唯一 head；本包**零迁移**，未占 0226/0227）
- **关键现状**：#270（P1-08 AI 应用）已合并 `081c25c8`（迁移 `0222` `ai_applications`）；
  #285（INT-02 草稿，含 0226）/#288（INT-01）**尚未合入 main**，本包未依赖其分支代码。
- **开关默认**：`ENABLE_AI_APPLICATIONS` 默认 `False`；`ENABLE_SEMANTIC_QUERY` 默认 `False`（未改动）。

## 1. T01 路径盘点与复用结论

| 路径 | 文件 / 符号 | 既有证据 | 本包结论 |
|---|---|---|---|
| 应用清单/版本/授权/状态机 | `backend/app/services/ai_application_service.py`、`ai_application_transition_service.py`、`ai_application_manifest.py` | `test_v14_p108_management.py`（7 例：C01–C04/C12/T03） | **复用**；清单校验新增 `query.requireRefresh`、`query.metricVersion` 两项可选约束 |
| 统一解析/会话/运行/证据/缓存 | `ai_application_runtime.py`、`ai_application_resolution.py` | `test_v14_p108_runtime.py`（9 例：C05–C11/T07） | **复用**；新增追问筛选收敛、答案生成接入、数据集缓存失效 |
| 只读查询引擎 | `ai_application_query.py` | `test_v14_p108_runtime.py::test_c05/c07`、`unit/test_v14_p108_manifest.py` | **复用**；新增数据集来源溯源、`requireRefresh` 静态行拒绝、RATIO 指标编码/版本输出 |
| 数据集读取 | `ai_application_dataset_row`（0222 既有表） | 按组织读取已有 | **沿用表结构（零迁移）**；新增源表刷新服务 `ai_application_dataset_refresh.py` |
| 采购旧配置迁移 | `ai_application_procurement_migration.py` | `test_v14_p108_procurement_migration.py`（3 例） | **复用**；新增重复导入无重复激活断言 |
| 知识证据 | `ai_knowledge_snapshot` + `loadSnapshotCitations` | C05/C10 证据回查 | **复用**；新增按问题相关度的检索排序并进入模型提示词 |
| 模型网关 / 计量 | `infrastructure/llm/factory.createClient`、`TokenUsageService` | chat/orchestration 既有路径 | **复用**；新增 `ai_application_answer.py`，每次成功调用写 `session_token_usage`（purpose=`ai_application_query`） |
| 审计 | `audit_outbox`（既有表） | 应用管理事件 | **复用**；数据集刷新记录写入同一 outbox（`entity_type=ai_application_dataset`，零迁移） |
| 开放/对话消费 | `test_v14_p108_*` 契约样例 | P1-08 交接样例 | **复用**；本包交付 D 线 handoff（应用/版本/授权样本/审计字段） |

## 2. 本包新增/修改文件

- 新增 `backend/app/services/ai_application_dataset_refresh.py`（受控 SELECT 源表刷新 + 刷新记录 + 校验）
- 新增 `backend/app/services/ai_application_answer.py`（版本化证据检索 + 模型网关 + Token 计量 + 不可用登记）
- 修改 `backend/app/services/ai_application_query.py`（数据集溯源 / `requireRefresh` / RATIO 指标版本）
- 修改 `backend/app/services/ai_application_manifest.py`（`requireRefresh` / `metricVersion` 校验）
- 修改 `backend/app/services/ai_application_runtime.py`（追问筛选收敛 / 答案与检索结果 / 数据集缓存失效）
- 修改 `backend/app/api/v1/ai_applications.py`（数据集刷新/刷新记录端点）
- 修改 `backend/app/domain/ai_application_schemas.py`（刷新请求/记录 DTO）
- 修改 `backend/app/services/chat_constants.py`（`USAGE_PURPOSE_AI_APPLICATION`）
- 新增 `backend/app/tests/unit/test_v15_int_04_contract.py`
- 新增 `backend/app/tests/integration/test_v15_int_04_apps.py`（**新增 integration 文件 ⇒ 需重算 CI 基线**，见 summary）

## 3. 前置冻结与真实依赖缺口

- 业务口径（采购 D1–D7、生产 73.33%/零总计划）仍为演练/隔离夹具口径，业务负责人确认**待签**。
- 真实外部业务源（Oracle THBI / MES）不可从开发环境访问 ⇒ 隔离源表（`v15_int04_src.*`，仅测试库）验证刷新链路；
  生产源表映射/连接由生产负责人与 DBA 提供（**unknown**）。
- P1-09 正式批准题=0 ⇒ 评测报告沿用 P1-08 `RECORDED/approvedCount=0`，未代签 G3；未宣布 G4 通过。
