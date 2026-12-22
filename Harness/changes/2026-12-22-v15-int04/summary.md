# 变更：2026-12-22-v15-int04（V1.5.1 A 线 · INT-04 双应用真实接入与独立恢复）

- **日期**：2026-12-22
- **执行**：Claude（V1.5.1 A 线 · INT-04 首轮）
- **worktree / 分支**：`.worktrees/v15-a` · `feat/v15-int04`（基线 `origin/main` `c3acbdc1`）
- **状态**：本地提交，**未 push / 未开 PR / 未合并 / 未部署**；未触碰生产
- **迁移**：**零迁移**（迁移头保持 `0225` 唯一；未占 0226/0227）
- **开关**：未新增；`ENABLE_AI_APPLICATIONS` 默认 `False`
- **关联**：#270（P1-08，已合并 `081c25c8`，迁移 0222）；#285（INT-02 含 0226）/ #288（INT-01）未合入，本包未依赖

## 1. 需求与结论

| 维度 | 结论 |
|---|---|
| **可交接** | 是：六件套 + 两份脱敏清单 + 两份来源与刷新记录 + 灰度命中 + 真实问答预跑 + 恢复前后对账 + D 线 handoff 齐备 |
| **可验收** | **部分（仅隔离）**：C01–C09 全部绑定真实 PG + 完整 API 链路测试节点并通过；业务口径（采购 D1–D7 / 生产 73.33%）**待业务负责人确认**；G1–G5 **未签署**；**不宣布 G4 通过** |
| **可启用** | 否：`ENABLE_AI_APPLICATIONS` 默认关；未部署、未放行流量；真实外部业务源/真实受限身份未接入 |

## 2. 复用 / 新增 / 实际修改 / 仍阻塞

### 2.1 复用（P1-08 已有，未重写）
- 应用头/版本/授权/状态机/灰度/回退/停用/审计（`ai_application_service.py`、
  `ai_application_transition_service.py`、`ai_application_resolution.py`、`ai_application_runtime.py`）；
- 通用只读查询引擎 `OVERDUE_OPEN_LINES` / `RATIO_AGGREGATE` 与按组织读取 `ai_application_dataset_row`；
- 知识快照证据回查、评测报告摘要失效、采购旧配置导出/预览/幂等导入、只读工具守卫；
- 模型网关 `createClient` 与 `TokenUsageService`；审计 `audit_outbox`。

### 2.2 实际修改（后端）
- **新增 `backend/app/services/ai_application_dataset_refresh.py`**：
  受控 SELECT 源表全量刷新目标 `dataset_key`（只影响该数据集）；刷新记录写既有 `audit_outbox`
  （`entity_type=ai_application_dataset`，零迁移）；源表标识符严格校验；刷新后按 dataset 失效缓存。
- **新增 `backend/app/services/ai_application_answer.py`**：
  版本化知识快照证据检索排序 + 清单固定模型网关调用 + `TokenUsageService` 计量
  （`purpose=ai_application_query`、`cost_source=measured/estimated`）+ 不可用结构化状态
  （`LLM_UNAVAILABLE` / `LLM_CALL_FAILED` / `MODEL_NOT_FOUND` / `SKIPPED`，不编造答案、不抛 5xx）。
- **修改 `ai_application_query.py`**：`datasetProvenance` 溯源；`query.requireRefresh=true` 且无刷新记录
  ⇒ 409 `DATASET_NOT_REFRESHED`（静态行不得冒充真实接入）；RATIO 输出 `metricCode/metricVersion`。
- **修改 `ai_application_manifest.py`**：可选 `query.requireRefresh`（布尔）、`query.metricVersion`
  （与 `metrics.items` 版本一致，否则 `METRIC_VERSION_MISMATCH`）。
- **修改 `ai_application_runtime.py`**：同会话追问筛选收敛（按数据集真实维度值，如供应商「甲」；
  不扩权）；查询结果附 `answer` / `toolCalls=[]` / `writeToolCalls=0`；`invalidateDatasetCache`。
- **修改 `api/v1/ai_applications.py`、`domain/ai_application_schemas.py`**：
  `POST /datasets/{datasetKey}/refresh`、`GET /datasets/{datasetKey}/refreshes`（DB admin）。
- **修改 `chat_constants.py`**：新增 `USAGE_PURPOSE_AI_APPLICATION`。

### 2.3 新增测试
- `backend/app/tests/unit/test_v15_int_04_contract.py`（5 例）
- `backend/app/tests/integration/test_v15_int_04_apps.py`（8 例，**新增 integration 文件 ⇒ 需重算 CI 基线**）

### 2.4 仍阻塞（不清零、不代签）

| 阻塞项 | 责任方 | 复跑条件 |
|---|---|---|
| 采购 D1–D7 / 生产 73.33% 与零总计划业务口径确认 | 采购/生产负责人 | 取得正式签署记录；真实生产源表映射与连接（DBA/生产负责人，目前 unknown） |
| 真实受限测试身份、外部 REST/MCP 回执与凭据撤销 | D（INT-05） | D 提供受限身份并接 handoff；三端同快照对账 |
| 统一语义查询/指标版本与 C4 快照 | B（INT-01） | #288 合入后切换消费统一查询接口（当前消费清单驱动引擎） |
| 语义发布/文档版本契约（含 0226） | C（INT-02/#285） | #285 合入并给出版本契约后接真实文档版本 |
| 真实模型正式验收 | A（INT-03）/ 模型管理员 | 本次仅本地 oMLX 预跑（隔离库）；G2 需批准题≥40 与业务签核 |
| G1–G5 签署、生产部署/灰度 | 发布负责人 / D | 满足各关口条件后另开批次；不代签 |

## 3. 测试摘要

- 任务书套件 + 本包新增（真实 PG + 完整 HTTP 链路）：**45 passed in 49.52s，退出码 0**
  （0 failed / 0 skipped；含 p106 13 + p108 19 + 本包 5 unit + 8 integration）。
- 守卫/装配回归：**37 passed / 1 failed**（唯一失败为 HEAD 既有的
  `chat_usage.py::purpose="nl2sql"` 裸字面量守卫，非本包引入）。
- 真实模型预跑（隔离测试库 + 本地 oMLX `Inkling-2-Mini-oQ4e-mtp`）：采购 HTTP 200 / 2 行 60 件 /
  answerStatus OK / usage measured 1493 tokens；生产 HTTP 200 / 73.33% / usage measured 1002 tokens。
- 静态：`ruff check` 通过；`git diff --check` 退出码 0。
- 详见 `verification.md`。

## 4. 交付物（`Harness/changes/2026-12-22-v15-int04/`）

- 六件套：`baseline.md` / `design.md` / `tasks.md` / `verification.md` / `rollback.md` / `summary.md`
- `deliverables/procurement-source-refresh.manifest.json`、`production-source-refresh.manifest.json`
  （两份脱敏清单，含 `requireRefresh=true` 与生产 `metricVersion=v1.0`）
- `deliverables/manifest-digests.json`
- `deliverables/source-refresh-records.json`（两份来源与刷新记录：dataset_key / 源表 / 组织 /
  源版本 / 运行号 / 实际刷新时间 / 摘要）
- `deliverables/gray-hit-records.json`（灰度命中：principal/route/version/实际时间）
- `deliverables/real-model-qa-evidence.json`（真实模型预跑问答与 Token 用量）
- `deliverables/recovery-reconciliation.json`（恢复前后版本/权限/业务结果对账）
- `deliverables/application-handoff-to-D.json`（D/INT-05：客户端可见应用、版本、授权样本、
  审计字段、拒绝语义与端点）

## 5. CI 基线（⚠️ 需重算）

新增 **1 个 integration 测试文件** ⇒ **需重算 CI 基线**（integration 分片按排序后下标 mod 4 轮转）：
1. `backend/app/tests/integration/test_v15_int_04_apps.py`

`_v14_p108_support.py` 未修改（非 `test_*.py` 不参与分片）；新增 `unit/test_v15_int_04_contract.py`
走路径 sha256 分片不需重算。未修改 `baseline.csv` / 分片清单 / `.github` 工作流。
本包未新增迁移（迁移头 `0225` 唯一）与开关（默认关）。

## 6. 提交与安全要点

- 提交：见 `git log`（本分支，未 push）：后端实现 + 归档文档。
- 安全要点：
  - 刷新端点仅 DB 级 admin；源表名严格标识符校验，拒绝系统 schema，只执行受控 SELECT；
  - `requireRefresh` 清单缺刷新记录 fail-closed（409），静态行不能冒充真实接入；
  - 运行期身份/角色/组织每次从 DB 读取；跨应用/跨用户运行、会话、证据与引用句柄统一拒绝
    （403/404 不泄露存在性/数值/标题）；
  - 追问筛选只从上一轮已授权范围继承与收窄，组织范围不扩权；
  - 写工具继续执行前 403 拒绝，查询不调用任何工具（`toolCalls=[]`、`writeToolCalls=0`）；
  - 模型调用复用统一网关与 `TokenUsageService`，密钥不落日志/交付物；无可用模型结构化登记，
    不编造答案；未含真实敏感正文；
  - 日志/交付物脱敏；未触碰生产、未 push/合并/部署、未代签 G1–G5。
