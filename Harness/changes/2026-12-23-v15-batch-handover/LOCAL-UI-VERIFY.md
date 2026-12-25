# 开关开启后的界面级验证（2026-12-25，本地）

## 前置
- `docker/.env`（**未被 git 跟踪**，已备份 `~/qa-local-backups/docker.env.*.bak`）追加 8 个开关：
  `ENABLE_ANSWER_SAMPLES` / `ENABLE_CHAT_ANALYSIS` / `ENABLE_ONTOLOGY_MODELING` /
  `ENABLE_GOV_QUALITY_SCAN` / `ENABLE_OPS_METRICS` / `ENABLE_AI_APP_DESIGNER` /
  `ENABLE_AI_APPLICATIONS` / `ENABLE_OPEN_API_DOMAIN_PORT` ⇒ 容器内 `ENABLE_*` 共 **14** 个生效。
- ⚠ **故意不开**（生产语义敏感 / 本地未验证）：`ENABLE_SEMANTIC_QUERY`（C4 编译路径）、
  `ENABLE_KNOWLEDGE_DRAFT`（草稿写路径）、`ENABLE_ONTOLOGY_ACTIONS`（ONT-05 沙箱）。
- 重建 `qa-backend` + 两个 worker（开关在**启动时**决定路由注册 ⇒ 必须 recreate）。

## 结果

### 1. 前端 8 个界面（`http://localhost:5173`）—— 全部 200
| 路由 | 页面 | 新增组件 | 对应包 |
|---|---|---|---|
| `/chat` | ChatPage | `AnswerCard`（AnswerMetrics/DataView/EvidencePanel/ScopeBar/StatusBanner/DrilldownPanel/FeedbackBar）+ `AnswerSamplePanel` | INT-03 / CHAT-01 / CHAT-02 |
| `/ontology` | OntologyPage | **`CanvasTab`**（列表·卡片·层级树·画布 + 影响预览） | ONT-07 / ONT-08 |
| `/data-quality` | DataQualityPage | **`GovernanceQualityPanel`**（七类问题·责任人·批次·整改·复检·趋势） | GOV-01 |
| `/ops-dashboard` | OpsDashboardPage | **`OpsMetricsPanel`** | OPS-01 |
| `/retrieval-evals` | RetrievalEvalPage | **`OpsFeedbackPanel`** | OPS-01 |
| `/status` | ServiceStatusPage | **`ServiceHealthBoard`**（13 探针 + 五态 + 最近成功时间 + 告警去重/恢复） | OPS-02 |
| `/admin/ai-applications` | AiApplicationsPage | **`AiAppDesignerWizard`**（八步向导 + 试运行评测 + 发布） | APP-01 |
| `/discovery-review` | OntologyDiscoveryPage | 候选溯源 + 逐条处置 | ONT-08 |

### 2. 新端点注册验证
判据：本机 `AUTH_MODE=real` ⇒ **路由已注册但无凭据 ⇒ 403**；**未注册 ⇒ 404**。

| 端点 | 结果 | 判定 |
|---|---|---|
| `/api/v1/ontology-modeling/runs` | 403 | ✅ 已注册 |
| `/api/v1/governance/quality/rules` | 403 | ✅ 已注册 |
| `/api/v1/chat-analysis/favorites` | 403 | ✅ 已注册 |
| `/api/v1/answer-samples/capabilities` | 403 | ✅ 已注册 |
| `/api/v1/ops-metrics/{summary,dictionary,executions}` | 403 | ✅ 已注册 |
| `/api/v1/ai-applications` | 403 | ✅ 已注册 |
| `/api/v1/ops-health/report` | 403 | ✅ 已注册（OPS-02 常驻） |
| `/api/v1/knowledge-drafts` | **404** | ✅ **符合预期**（故意未开 `ENABLE_KNOWLEDGE_DRAFT` ⇒ 路由不注册） |
| `/api/v1/open/apps/{appId}/query` | 无法实测 | ⚠ `ai_applications` 表**无行**（无已发布应用）⇒ 开放面无对象可查 ⇒ **待建应用后复验** |

### 3. 启动与运行
- `alembic current` = **0232 (head)** 单 head；健康 **200**；无 `Can't locate revision`。
- ⚠ 唯一 ERROR = **采购本体绑定 seed 失败**（THBI 源表 `DWD_PURCHASE_ORDER_DTL` 缺 `LINE_STATUS` 等状态列 ⇒ **既有缺口**，ONT-06 设计的 `STATUS_PROPERTY_CANDIDATES`）⇒ 待到货/到货跟踪/基地过滤按 **fail-closed** 不可用（需补本体绑定，属运维/业务动作）。
- 编排队列无 QUEUED 堆积；四容器 image_id 同源（backend/两 worker = `9cf8a1a8`，frontend = `14262986`）。

## 待验（需带凭据或补数据）
1. 3 个**服务级开关**的「关 ⇒ 404」需带 Bearer 才能与「鉴权 403」区分（本机 admin 口令已变更，未尝试猜测）；
2. 开放面（INT-05）需先有**已发布 AI 应用**才有对象可查；
3. `/chat` 的下钻入口需问答负载带「业务对象码 / 指标键」（CHAT-01 已登记缺口）。
