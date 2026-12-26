# INT-04 基线（baseline）与 T01 差异表 · V1.5.2 第 1 批

- **任务包**：A1 · INT-04 双应用真实数据与统一响应（P0，第 1 批）
- **任务书**：`docs/1220/QA_Harness_V1.5.2_18/A_AI与问答/A1_INT-04_双应用真实数据与统一响应.md`
- **worktree / 分支**：`.worktrees/v152-a1` · `feat/v152-a1`
- **基线 HEAD**：`31f910ee31f3b4b8bee16a38ecb1cb3edaddb023`（`origin/main`）
- **同主题沿用归档**：`Harness/changes/2026-12-22-v15-int04/`（PR #291 / `1e234e1c`）；本增量另建
  `Harness/changes/2026-12-27-v152-int-04/`
- **迁移头**：`0232 (head)` 唯一（`alembic heads` 实测）；本包**零迁移**
- **开关**：未新增。默认值（`backend/app/config.py`）：
  `ENABLE_AI_APPLICATIONS=False`、`ENABLE_SEMANTIC_QUERY=False`、
  `ENABLE_CHAT_ANALYSIS=False`、`ENABLE_OPEN_API_DOMAIN_PORT=False`、
  `ENABLE_OPS_METRICS=False`；测试/探针仅显式置 `ENABLE_AI_APPLICATIONS=true`
  （隔离测试库）
- **隔离环境**：真实 PostgreSQL `localhost:5434` 库 `qa_metadata_test_v152_a1`
  （独立可销毁；**不碰 5433 `qa_metadata` 生产库**）；`TEST_NEO4J_URI=bolt://localhost:7688`；
  `MILVUS_TEST_DB_NAME=qa_v152_a1`；Python 3.12.16（`backend/.venv`）
- **角色 / 身份（隔离夹具）**：`p108-admin`（DB admin）、`p108-proc`（ROLE `P108_PROC_VIEWER`，
  组织 A）、`p108-proc-ab`（同角色，组织 A+B）、`p108-prod`（`P108_PROD_VIEWER`，组织 PLANT）、
  `p108-dual`（双角色，A+PLANT）、`p108-none`（viewer，无组织）

## 1. 复用依据与主线复核（本轮以合并后的实际契约为准）

| 项 | 主线现状（31f910ee 实测） | 来源 / 责任人 |
|---|---|---|
| 双应用（采购/生产）清单、版本、授权、灰度、回退、停用、审计 | 已在主线（PR #291 `1e234e1c` 后续无改写） | `ai_application_service.py` / `transition_service.py` / `resolution.py` / `runtime.py`；A1 复用 |
| 源刷新（受控 SELECT + 刷新记录 + `requireRefresh` 静态行 409） | 已在主线（`ai_application_dataset_refresh.py`、`ai_application_query.py`） | 复用；本包不改刷新语义 |
| 采购/生产只读查询引擎（`OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE`） | 已在主线；复用 `procurement_caliber`（净收货/冲销/关闭/单位） | 复用；本包不改业务口径 |
| 运行问答（证据检索 + 模型网关 + Token 计量 + 不可用结构化） | 已在主线（`ai_application_answer.py`） | 复用 |
| **统一响应契约 / 显式降级 / 历史未知** | **主线缺失**：`run.result` 无对象码、指标键、业务时点、行键摘要、语义发布号、授权范围摘要、降级标记；D3 仍按 `semantic_release_id IS NULL` 代理推断降级 | **本包最小新增** `ai_application_result_adapter.py` + `runtime.py` 挂载 |
| B1 统一查询（`unified_semantic_query.py`） | 文件已在主线（PR #288），`UNIFIED_QUERY_ENTRIES` 含 `ai_application` 入口 id，但 `ai_application_*` 中**零调用**；`resolveSource` 仅支持采购待到货绑定，无生产比率/`ai_application_dataset_row` 路径 | **缺口登记**：上游 B（INT-01 V1.5.2 未交付 `query-contract.json`）；本包只交消费端契约测试 + 复现，**另写一套统计口径/重写统一查询被禁止** |
| D1 受限测试身份 / D2 开放调用回执 / D3 降级统计消费 | 本次使用 P1-08 隔离夹具身份；D1 V1.5.2 身份与 D2 三端回执未交付；D3 降级消费尚未接本包显式字段 | 下游 A2/A3/D2/D3；本包交 `run-contract.json`、`source-map.csv` |
| 真实采购 Oracle THBI / MES 生产源、真实时区配置 | 开发环境不可达；源表映射/连接/时区 **unknown** | 采购/生产负责人 + DBA；隔离源表 `v15_int04_src.*` 仅验证链路 |

## 2. 验收矩阵 C01–C09 差异表（T01）

| 编号 | 处置 | 现状判定 | 来源 / 责任人 | 本包动作 |
|---|---|---|---|---|
| INT-04.C01 | 复 | 已满足（隔离）：重复导入幂等、旧会话不自动绑定 | 既有 `test_c01_duplicateImport_noDuplicateActivation`、`test_v14_p108_runtime::test_c08`；A1 仅回归 | 新 SHA 回归 |
| INT-04.C02 | 联 | 已满足（隔离）：60→30、写工具调用 0 | 既有 `test_c02_...` + 本包契约/降级断言；A1 | 新 SHA 回归 + 真实模型探针 |
| INT-04.C03 | 联 | 部分：73.33%/零分母/无应用分支已满足；**与 B1 统一查询回执联调待验**（B1 未交） | 既有 `test_c03_...` / `test_v14_p108_runtime::test_c07` / `unit/test_v14_p108_manifest.py`；A1 + B1 | 补契约字段断言并登记 B1 缺口 |
| INT-04.C04 | 联 | 已满足（隔离）：句柄互换双向拒绝、双授权切应用不串缓存/工具 | `test_c04_...`、`test_v14_p108_runtime::test_c09`；A1 | 新 SHA 回归 |
| INT-04.C05 | 复 | 已满足（隔离）：撤灰恢复 v1、生产不变、撤权不恢复 | `test_c05_...` + 探针 `recovery-reconciliation.json`；A1 | 新 SHA 回归 + 新证据 |
| INT-04.C06 | 复 | 已满足（隔离）：停用候选模型阻断发布、稳定版可用、旧审批不沿用 | `test_t07_...`、`test_v14_p108_management::test_c01`；A1 | 新 SHA 回归 |
| INT-04.C07 | 复 | 已满足（隔离）：401/403/409/结构化 LLM 不可用；真实依赖不可用待验 | `test_c04_...`、`test_t03_...`、`test_c09_...` `/failure-samples.json`；A1 | 新 SHA 回归 + 失败样例 |
| INT-04.C08 | 联 | 已满足（隔离）：撤灰/恢复指针/失效缓存/资源失效保持停用/审计与撤权 | `test_c05_...`、`test_v14_p108_runtime::test_t07_*`；A1 | 新 SHA 回归 + 探针 |
| INT-04.C09 | 联 | 已满足（隔离）：源更新一行+刷新仅影响目标应用；静态行 409；等量调整行集变化 | `test_c09_...`、本包新增等量调整用例；A1 | 新 SHA 回归 + 探针源追踪 |

**缺口 / 阻塞（不降级验收标准）**：真实外部业务源（Oracle/MES）与时区配置、B1 V1.5.2
统一查询 `ai_application` 入口与 `query-contract.json`、D1 真实受限身份与 D2 三端回执、
采购/生产负责人业务口径签署、生产部署/灰度 —— 均保留待验/阻塞，不代签 G4。
