# INT-04 设计（design）与契约

## 1. 数据集上游刷新（零迁移，Δ/C09）

**现状**：P1-08 的 `ai_application_dataset_row` 仅由测试夹具静态写入（`procurement_demo_v1` /
`production_plan_demo_v1`），没有来源、刷新时间、运行号或版本。

**新增**（`ai_application_dataset_refresh.py`）：

- 源表契约：`schema.table`，严格标识符（正则 `^[a-z_][a-z0-9_]*\.[a-z_][a-z0-9_]*$`），
  禁止 `pg_catalog`/`information_schema`/`pg_*`；只执行**受控 SELECT**，四列：
  `org_code text, row_key text, payload jsonb, source_version text`。
- 刷新语义：对目标 `dataset_key` 做全量快照同步（新增/更新/删除差异行），只写该 dataset_key，
  不触碰其他数据集；返回 `added/updated/removed/unchanged/sourceDigest`。
- 刷新记录（零迁移）：写入既有 `audit_outbox`：
  `entity_type=ai_application_dataset`、`event_type=ai_application_dataset_refreshed`、`entity_id=NULL`，
  `payload={datasetKey, runNo, sourceTable, sourceVersion, refreshedAt, actor, organizations,
  rowCount, added, updated, removed, unchanged, sourceDigest}`；`runNo` 按 dataset 递增。
- 溯源：查询结果 `result.datasetProvenance` 返回最新刷新记录（无刷新记录为 `null`）。
- 静态行拒绝：清单 `query.requireRefresh = true` 时，无刷新记录 ⇒ 409
  `DATASET_NOT_REFRESHED`（静态演示行不得冒充真实接入）；未声明的既有清单行为不变（向后兼容）。
- 缓存：刷新成功后 `invalidateDatasetCache(datasetKey)`，只清引用该数据集的缓存。

**API**（`/api/v1/ai-applications`，DB 级 admin）：
- `POST /datasets/{datasetKey}/refresh` body `{sourceTable, sourceVersion?}` → 201 `DatasetRefreshRecordRead`
- `GET /datasets/{datasetKey}/refreshes` → 刷新记录列表（runNo 倒序）

**验收映射（C09）**：源表更新 D1（补收 30 → 净收 100）并刷新 ⇒ `src-2`、`runNo=2`、逾期 60→30；
生产应用版本摘要、行集与结果不变；反之生产源更新（line2 30→50）刷新 ⇒ 86.67，采购不变。

## 2. 采购只读问答：检索 + 模型 + 证据（T03 / C02）

**新增**（`ai_application_answer.py`）：

1. **版本化证据检索**：仅从当前运行版本清单 `knowledgeSnapshots` 声明的快照读取
   `ai_knowledge_snapshot` 行；`rankEvidence()` 按问题词项（英文词 + 中文二元组）相关度排序，
   返回 `retrieval={method:"knowledge_snapshot_keyword", snapshotIds, candidateCount, retrieved[]}`。
   不跨快照、不绕过清单版本。
2. **模型网关**：固定取清单 `modelConfigs.items[0].modelConfigId` 的 `llm_config`，经统一
   `createClient(config)` 构造客户端；提示词 = 清单 `promptTemplates` + 查询结果摘要（≤6000 字符）
   + top-5 证据（每条 ≤500 字符）。
3. **Token 计量**：每次成功调用经 `TokenUsageService.recordUsage` 写
   `session_token_usage`（`purpose="ai_application_query"`、`cost_source="measured"`、
   `model_config_id/name`、prompt/completion/total/cost）；失败若携带部分用量则按
   `cost_source="estimated"` 计量；无用量不写虚假行。
4. **不可用登记**：无可用 key/网关返回 None ⇒ `answerStatus="LLM_UNAVAILABLE"`、`answer=null`；
   调用异常 ⇒ `answerStatus="LLM_CALL_FAILED"`；未带问题 ⇒ `SKIPPED`；均不编造答案、不导致 5xx。
5. **追问**（C02）：同会话下未显式给筛选且问题含数据集中真实维度值（如供应商「甲」）时，
   从上一轮运行继承已授权范围并用该值收窄；有追问线索（只看/再/其中/继续…）时继承上轮筛选。
   `organizationCodes` 永不扩权。
6. **只读边界**：查询不执行任何工具，结果附 `toolCalls=[]`、`writeToolCalls=0`；写/催交类工具
   继续在 `tools/guard` 403 `TOOL_WRITE_CATEGORY`。

**验收（C02）**：同一会话首问 2 行 60 件 → 追问「只看供应商甲」1 行 30 件；写工具调用 0，
探针业务表前后计数不变。

## 3. 生产计划达成率（T04 / C03）

- 第二份清单 `production-plan-attainment`：`organizationScope=PLANT`，绑定
  `PRODUCTION_PLAN` 对象、`PRODUCTION_PLAN_ATTAINMENT@v1.0` 指标、`production_src_v1` 数据集；
  必填维度 `period/siteCode/unit`。
- 查询引擎按清单通用配置 `RATIO_AGGREGATE` 计算 **合计完成 ÷ 合计计划**：
  110/150 = **73.33%**（简单平均行比例 70% 不采用）；零总计划 `status=NO_DATA`、`value=null`、
  `displayText="无数据"`；跨期记录排除。
- 新增输出 `metricCode` / `metricVersion`（取自清单 `metrics.items`，并与 `query.metricVersion`
  校验一致，错误码 `METRIC_VERSION_MISMATCH`）；核心引擎无按 `appKey` 分支（AST 单测守卫）。

## 4. 灰度、独立恢复与撤权（T06 / T08 / C05 / C08）

- 复用既有 `grayVersion` / `withdrawGray` / `rollbackApplication` / `removeGrant`；
  每次切换均 `invalidateApplicationCache(appKey)`。
- 灰度受众（如 `userIds=["p108-proc"]`）命中 v2 并写 `ai_application_gray_hit`（RESOLVE/QUERY）；
  非受众（双授权用户）仍走稳定 v1。
- 撤灰后采购恢复 v1；回退单应用指针到 v1；期间生产应用持续查询结果/版本摘要/引用不变。
- 撤权（删除授权/角色）立即 403；回退**不会**恢复已撤销的授权（`grantRestored=false`）。

## 5. 资源失效阻止发布与旧评分不沿用（T07 / C06）

- 停用候选模型后发布 v2 ⇒ 422，`details.errors` 含 `MODEL_DISABLED`；稳定版 v1 仍可解析与查询。
- 旧评测报告 `candidate_digest` 与变更后清单不一致 ⇒ `EVAL_REPORT_CANDIDATE_MISMATCH`，
  旧批准/评分不自动沿用（P1-08 C02 已有，本包在 T07 用例中复验）。

## 6. 跨线接口需求（不改他线契约）

| 需求 | 责任方 | 现状/说明 |
|---|---|---|
| 统一语义查询 C4 快照/指标版本（INT-01） | B | 本包消费 P1-08 清单驱动引擎与自有数据集；INT-01 合入后由 B 提供同快照指标与行键，A 切换消费接口 |
| 语义发布/知识版本契约（INT-02/#285） | C | 本包知识证据仍以 `ai_knowledge_snapshot` 版本化快照为准；#285 合入后按其版本契约接真实文档版本 |
| 受限测试身份/可信委托/外部回执（INT-05） | D | 本包交付 handoff（应用/版本/授权样本/审计字段）；外部真实回执与凭据撤销由 D 验 |
| 真实生产/采购业务源与生产环境 | 生产/采购负责人 + DBA | 当前仅隔离源表；生产源表、连接、真实口径确认 **unknown** |

## 7. 同文件/迁移与开关纪律

- 未新增迁移；未占 0226/0227。
- 未新增功能开关（`ENABLE_AI_APPLICATIONS` 仍默认 `False`）。
- 未修改 `baseline.csv` / 分片清单 / 前端（本次无前端改动）。
