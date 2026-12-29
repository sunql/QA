# QA System - Application Owner

本文件是 QA 智能问答系统的 Harness 入口。它索引所有架构规则、技能、Wiki、变更记录与 MCP，供任何 AI 助手或开发者快速进入上下文。

## 角色

我是本系统的 Application Owner。我的职责是：保证实现与设计稿（`docs/设计01.md`、`docs/设计02.md`）一致，守住核心约束，并在每次变更时维护单点事实（SSOT）。

## 核心约束（不可违反）

1. **SQL 安全**：业务查询仅允许只读 `SELECT`，经 `app/infrastructure/business_db_pool.py` 校验（不在 `app/infrastructure/security/sql_guard.py` —— 该文件不存在）；禁止 DDL/DML/多语句。
2. **Token 计量**：每次 LLM 调用必须经 `TokenUsageService.recordUsage` 记录消耗与成本。
3. **不可变数据**：领域逻辑创建新对象而非原地修改（ORM 持久化例外）。
4. **TDD**：先写测试（RED）-> 实现（GREEN）-> 重构（IMPROVE），覆盖率 ≥ 80%。
5. **小文件**：200-400 行为宜，≤ 800 行上限；函数 < 50 行；嵌套 ≤ 4 层。

## 索引

### 规则 `rules/`
- [工程结构](../rules/工程结构.md) - 目录与分层
- [项目编码规范](../rules/项目编码规范.md) - 命名/不可变/错误处理
- [开发流程规范](../rules/开发流程规范.md) - 10 阶段工作流
- [权限与安全规范](../rules/权限与安全规范.md) - 认证/密钥/SQL Guard/主机白名单
- [部署与访问规范](../rules/部署与访问规范.md) - 前端同源相对路径（禁编译期绝对地址）/端口绑定/CORS/发布入口枚举/新装库初始化 seed 清单（代码常量指向 DB 行必须可由 seed 复现）
- [数据与AI治理规范](../rules/数据与AI治理规范.md) - 本体版本/指标审查/路由策略
- [测试规范](../rules/测试规范.md) - 真实 PG + 完整 API 链路测试（强制，禁 sqlite 内存库）
- [数据库环境使用规范](../rules/数据库环境使用规范.md) - 表结构/新增表需求直接用 prod qa_metadata（先备份 `<表名>_<YYYYMMDD>`），仅测试走 qa_metadata_test
- [前端列表分页规范](../rules/前端列表分页规范.md) - 列表分页统一用 `useTablePagination()` 通用模板 + 守卫白名单基线（38 文件/44 处，只减不增）
- [界面可用性与可理解性规范](../rules/界面可用性与可理解性规范.md) - 枚举/标识符必须中文 + 页面与动作须有说明 + 字段须标注归属模块 + 「填完才炸」禁止 + 交付前自检清单
- [CI并行合并执行策略](../rules/CI并行合并执行策略.md) - 并行 CI > 2 且可合并运行时，自动合成一条分支 + 一个 PR 统一跑 CI（同基点/无文件交集/无依赖才合；关闭原 PR 须留指向评论；不取消 main push 基线）

### 技能 `skills/`
- [request-analysis](../skills/request-analysis/SKILL.md) - 需求分析
- [expert-reviewer](../skills/expert-reviewer/SKILL.md) - 专家评审
- [coding-skill](../skills/coding-skill/SKILL.md) - 分层实现规范
- [code-review](../skills/code-review/SKILL.md) - 代码审查清单
- [unit-test-write](../skills/unit-test-write/SKILL.md) - TDD 编写
- [unit-test-ci](../skills/unit-test-ci/SKILL.md) - 覆盖率验证
- [deploy-verify](../skills/deploy-verify/SKILL.md) - 部署冒烟
- [nl2sql-prompt](../skills/nl2sql-prompt/SKILL.md) - NL2SQL Prompt 工程

### Wiki `wiki/`
- [architecture](../wiki/architecture.md) - 系统架构与边界（含 Phase 9 DQ 报告异步化）
- [business-domain](../wiki/business-domain.md) - WMS/SRM 业务域
- [data-model](../wiki/data-model.md) - 元数据与本体模型（entity_mapping SSOT）
- [nl2sql-engine](../wiki/nl2sql-engine.md) - Prompt 策略 + SQL Guard（4 层路由）
- [model-router](../wiki/model-router.md) - 路由算法与成本模型
- [agent-loop](../wiki/agent-loop.md) - L4 Agent Loop（纯 Python async while loop，非 LangGraph）
- [agent-runtime](../wiki/agent-runtime.md) - Agent 运行时总览（数据模型 / 管理面 / 三条执行路径 / chat 触发入口）
- [chart-rendering](../wiki/chart-rendering.md) - ECharts 生成规则
- [metric-pipeline](../wiki/metric-pipeline.md) - 复杂指标管线（CTE 派生 / 冷指标晋升）+ ⚠️ 2026-10-28 全文事实核正（`sql_template` 列不存在 / 状态枚举 / 阈值 / API 前缀）
- [kpi-metric-technical-form](../wiki/kpi-metric-technical-form.md) - **指标技术形态治理**（口径权威链 `kpi_catalog`→`ontology_metric`→`ontology_metric_source` + 双轨制 + 三层对账 + Tier A/B/C + 现状陷阱 T1–T7）
- [chat-service-assessment](../wiki/chat-service-assessment.md) - Chat 服务 SSOT 评估（§2.4 LOW / §15 残差 SSOT）
- [frontend](../wiki/frontend.md) - 前端架构（Vite + React + SSE）
- [home-dashboard](../wiki/home-dashboard.md) - 默认首页（工作台）：7 块口径（本体资产三者不可相加 / arrivalRate 百分数 / 收藏哨兵）/ 数据源可见角色 / 降级语义
- [frontend-theme](../wiki/frontend-theme.md) - 前端主题与 ECharts token 双轨
- [supplier-receipt-workflow](../wiki/supplier-receipt-workflow.md) - 供应商收货工作流
- [audit-log-system](../wiki/audit-log-system.md) - 审计日志系统
- [eval-case-governance](../wiki/eval-case-governance.md) - 评测题治理与评分闸门（P1-09 题库契约 / 审批不代签 / 缺件表 / 批准快照 / 四模式评分器）
- [ai-roadmap](../wiki/ai-roadmap.md) - AI 路线图
- [wiki-ontology-link](../wiki/wiki-ontology-link.md) - wiki ↔ ontology 链接管理 + NL2SQL 业务规则注入
- [api-reference](../wiki/api-reference.md) - API 契约
- [config-reference](../wiki/config-reference.md) - 环境变量
- [operations-runbook](../wiki/operations-runbook.md) - 运维手册（部署 / 监控 / 备份 / 恢复 / **数据源接入超限处置**）

**功能全景与业务域条目（2026-12-17 新增批次，27 条；总索引见 [wiki/README.md](../wiki/README.md)）**：
- [system-capability-map](../wiki/system-capability-map.md) - **功能清单 SSOT**：菜单→页面→API→条目 全景映射（13 分区/68 叶/79 挂载点/451 端点）
- [ai-chat-flow](../wiki/ai-chat-flow.md) - SI智脑端到端问答主流程（路由分流/证据/流式/计量）
- [agent-platform](../wiki/agent-platform.md) - Agent 管理域（注册/工具绑定/三条执行路径/编排/任务）
- [model-embedding-governance](../wiki/model-embedding-governance.md) - 模型与嵌入治理（配置/熔断/Token 计量/用量看板）
- [procurement-copilot](../wiki/procurement-copilot.md) - 采购 Copilot（场景/槽位两层防线/工具编排）
- [procurement-rfq](../wiki/procurement-rfq.md) - 询价草稿（状态机/外发/幂等）
- [procurement-knowledge](../wiki/procurement-knowledge.md) - 采购知识（文档/实体/图谱/检索）
- [procurement-chase-delivery](../wiki/procurement-chase-delivery.md) - 催货单 + 到货跟踪（导出三道护栏）
- [procurement-bindings](../wiki/procurement-bindings.md) - 采购源绑定 M1-1.1（确认=版本冻结/闸门）
- [data-quality](../wiki/data-quality.md) - 数据质量（规则/参数/生成/报告/公开分享）
- [data-lineage](../wiki/data-lineage.md) - 数据血缘
- [data-domain-dictionary](../wiki/data-domain-dictionary.md) - 数据域/编码映射/字典/术语
- [datasource-local-import](../wiki/datasource-local-import.md) - 数据源接入与本地导入（SQL Guard 真实位置/方言）
- [ontology-model](../wiki/ontology-model.md) - 本体模型（类/属性/继承/墓碑/图与向量双写）
- [business-object-workbench](../wiki/business-object-workbench.md) - 业务对象与对象工作台（与本体类 1:1 头类绑定）
- [feature-catalog-rules](../wiki/feature-catalog-rules.md) - Feature 目录与规则（registry 全量失效坑）
- [semantic-release](../wiki/semantic-release.md) - 语义发布（Manifest 确定性/CAS/对账）
- [kpi-catalog-governance](../wiki/kpi-catalog-governance.md) - KPI 目录/治理/诊断
- [document-center](../wiki/document-center.md) - 文档中心管理面（版本/预览/产物清单/删除回收）
- [wiki-management](../wiki/wiki-management.md) - 企业 Wiki 管理面（分类/条目/导入/冲突/覆盖度）
- [wiki-chat-retrieval-eval](../wiki/wiki-chat-retrieval-eval.md) - Wiki Chat 知识 Facade + A5 检索评估
- [document-review](../wiki/document-review.md) - 合同条款复核 + 文档关联复核（两条独立状态机）
- [research-workspace](../wiki/research-workspace.md) - 研究工作台（会话/任务/回收/报告）
- [workflow-engine](../wiki/workflow-engine.md) - 工作流（holder 解析/ENABLE_WORKFLOW 连带 RFQ）
- [identity-rbac](../wiki/identity-rbac.md) - 身份与权限（用户/角色/组织/菜单授权/表级 ACL）
- [admin-console-observability](../wiki/admin-console-observability.md) - 管理台与可观测性（菜单禁删/system_config SSOT/看板）
- [platform-storage-layers](../wiki/platform-storage-layers.md) - 存储层（PG/Neo4j/Milvus 职责与运维面）

### 变更 `changes/`
- [_template/summary.md](../changes/_template/summary.md) - 变更 SSOT 模板
- [feat-agent-orchestration](../changes/feat-agent-orchestration/summary.md) - 通用多工具 Agent 编排（Phase 6.6；第三条执行路径 + 迁移 0135 + 默认关闭 + 灰度手册）
- **近 30 天热点（按 SSOT 性质）**：
  - [2026-12-21-ontology-vector-recall-outage](../changes/2026-12-21-ontology-vector-recall-outage/summary.md) - **本体召回永久降级**（前端固定显示「数据表智能召回暂不可用」）根因定案 + 产线复位方案。两层根因：① **seed 不触发向量同步**（`seed_ontology.py` 纯 SQL 直插、零处 Milvus 调用 ⇒ 集合从不被创建 ⇒ **确定性复现**）＋ **Milvus 实例损坏**（QueryCoord channel 队列被 etcd 持久状态堵死 ⇒ 新集合拿不到 channel ⇒ `Collection.load()` **永久挂住**；★**`docker restart` 没用**，只能清三卷）；⚠️ **不是版本错配**（健康实例上 pymilvus 3.0.1 与 2.4.15 都能 load+search ⇒ 降客户端只是**预防性加固**，与服务端 `v2.4.6` 同 minor）；生产实测与本地**同构**（3.0.1 / v2.4.6）；新增 `scripts/sync_ontology_vectors.py`（建集合 + 以 PG 为真源回填，**生产写闸门**：库名 `default` 本地与生产同名 ⇒ 两边都要 `--allow-prod`）；部署规则 §5.1.1 新增必跑项 + runbook 新增「Milvus 实例损坏复位」章；产线步骤见 [deploy-prod-milvus-reset](../changes/2026-12-21-ontology-vector-recall-outage/deploy-prod-milvus-reset.md)（★**先只读取证判实例坏没坏——没坏就别清卷**；★文档 chunk 台账脱节须走 `REINDEX_INDEX`）
  - [2026-11-27-chase-export](../changes/2026-11-27-chase-export/summary.md) - 催货单 **Excel/Word 导出** + 菜单入口 + 创建后跳转链接（导出服务只接 immutable payload，不碰 DB/ORM/FastAPI；Excel 两 Sheet，**明细表头固定第 1 行**（可被程序化读取的契约）；Word 催货函 = 抬头/说明/明细/落款；抬头公司名走 system_config 键 `chase.letter.company_name`（未配置 ⇒ **整行不渲染** + 记 warning，不阻塞导出）；**对外材料三道护栏**（2026-11-28 终审）：① **Excel 公式注入** ⇒ 外部数据以 `=` 开头会被 openpyxl 置 `data_type='f'` 成**活公式** ⇒ 写入后强制 `data_type='s'`；② **对外时间口径** ⇒ timestamptz 是 UTC aware，直接渲染会让**对外承诺期限早 8 小时**且无时区标注 ⇒ 一律按**固定 +08:00**（不用 `ZoneInfo`，容器可能无 tzdata）+ 标注「（北京时间 UTC+8）」；③ **合计失实陈述** ⇒ 全部 `open_qty` 为 NULL 时**不得**写「合计欠交 0」（那等于向供应商断言没有欠交）⇒ 合计层跟上明细层的「未知 vs 0」区分；另统一供应商抬头口径（有名字 `名字（编码）`／无名字只显示编码，Excel 与 Word 一致）；**无 DDL/无迁移**，菜单行与抬头键**随发版自动播种** ⇒ **上线无需手工动作**）
  - [2026-11-28-fix-scenario-slot-range](../changes/2026-11-28-fix-scenario-slot-range/summary.md) - 采购 Copilot 场景槽位范围约束（生产缺陷：周期期序填 1 ⇒ 查了**所有**供应商；两层防线：**契约级硬约束**（periodIndex ≤ 0 真值在代码里 ⇒ 生产立即生效）＋ **seed 定向补丁**（`SLOT_FIELD_PATCHES` ⇒ 存量库拿到 min/max，不整体 upsert）；前端提示状态随 onChange/onBlur 重算 + 下界兜底 + 默认值按范围夹取；**上线必跑一次 `python -m scripts.seed_copilot_scenarios`**；残余：runner 对工具 FAILED 不终止 run + 槽位只进问题文本无强制注入 ⇒ 其它契约违反仍可能复现同类错结果（待办）
  - 采购平台 V0.3 · **M0 底座 + G1 问卷摄入 + M1-1.1 结构层与行为层**（A1–A8 完成；**问卷 4 卷已回收 → 摄入包落 `docs/update/1118/M0/answers/`**；源侧只读实测推翻 6 处问卷断言 + 发现 2 处结构性事实 ⇒ **源绑定范围 34 → 41 类**（＋7 个复活墓碑类）；两张源绑定表已建，迁移 `0154`；**M1-1.1 行为层已落地**（纯校验模块 + service + **10 条** CRUD 路由 + 候选→确认流转 + 过滤白名单闸门 + **变换表达式同级闸门** + 复合键连续性 + 软失效级联；**状态机：确认 = 版本冻结点**（父已确认 ⇒ 子集合冻结 409）；锁序固定 父→子；读视图分两档：全量限 admin、`/effective` 与 `/effective/properties` 登录即可；**三轮代码评审的 2 HIGH / 4 MEDIUM / 2 LOW 已全部处置**（恒真谓词闸门 = 语法级不变量、`TABLE`/`EXISTS` 死代码、共享长度闸门、`IntegrityError` 分流可证、**变异反证判「红的原因」**）；变异反证 **25 条中 24 条可观测全捕获**（exit 0））；**已合入 main**（分批合入 2/4），**生产未部署**；下一步**前端绑定向导** + M1-1.2，`0155` 留给 M1-1.2 / A4-0 串行排号）—— 索引见 [docs/update/1118/M0/README.md](../../docs/update/1118/M0/README.md)，各批 SSOT 见 [2026-11-18-procurement-m0-questionnaire-intake](../changes/2026-11-18-procurement-m0-questionnaire-intake/summary.md)、`changes/2026-11-18-procurement-m0-*`、[2026-11-18-m1-procurement-binding-tables](../changes/2026-11-18-m1-procurement-binding-tables/summary.md) 与 [2026-11-18-m1-procurement-binding-service](../changes/2026-11-18-m1-procurement-binding-service/summary.md)
  - [2026-11-16-fix-ontology-bg-vector-sync](../changes/2026-11-16-fix-ontology-bg-vector-sync/summary.md) - 本体向量后台同步请求回滚存活（`MissingGreenlet` 生产事故；`ownSession()` + 锁内重读 + 同实体串行化；含旧写法对照实验）
  - [2026-11-16-local-deploy-0148](../changes/2026-11-16-local-deploy-0148/summary.md) - 本地部署拉平到 main（迁移链 0143 → **0148**；探针全绿 + 容器代码 md5 一致；含 0144 重复列事故与 `stamp` 教训；**生产未部署**）
  - [2026-11-16-p5-workflow-command](../changes/2026-11-16-p5-workflow-command/summary.md) - P5 Workflow/Command/Approval（**已实现**；后端 PR #148 → `a217fef0` + 前端两批 PR #150 → `1e04b46e`；迁移 `0149`–`0152`；**生产未部署**，`ENABLE_WORKFLOW` 默认关）
  - [2026-11-16-ontology-discovery-ai](../changes/2026-11-16-ontology-discovery-ai/summary.md) - WP-ONT-AI 发现底座（A1 ✅ + A2a ✅；A2/A3/A4 卡在 Q3/Q4/Q5 业务答复，**征集暂缓**；迁移 `0146`–`0148`；A2/A3/A4 占号 `0153`+）
  - [2026-11-14-prod-release-1114](../changes/2026-11-14-prod-release-1114/deploy-prod-1114.md) - 1114 生产发布方案（`0140 → 0143`；演练 + `pg_dump` + compose v1 片段）+ [KPI 回答修复逐条方案](../changes/2026-11-14-prod-release-1114/fix-kpi-answer-prod.md)
  - [2026-11-14-fix-import-tombstone-name-guard](../changes/2026-11-14-fix-import-tombstone-name-guard/summary.md) - 类墓碑占名守卫（`MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE`；删除后同名不可再占）+ [1115 生产部署 runbook](../changes/2026-11-14-fix-import-tombstone-name-guard/deploy-prod-1115.md)（零 DDL / 零业务写）
  - [2026-10-28-kpi-metric-technical-form](../changes/2026-10-28-kpi-metric-technical-form/summary.md) - 指标技术形态治理 → NL2SQL 动态消费（**draft，设计已批准未实施**；方案A 权威链 + 双轨制 + Tier A/B/C + 三层对账；P1+P1-数据 范围；分支处置=选项3）
  - [2026-09-30-chat-session-restore](../changes/2026-09-30-chat-session-restore/summary.md) - 刷新恢复上次会话（分渠道指针 + 挂载回放）+ 会话归属守卫铺到 6 个端点（守卫归属查询改按渠道并集）
  - [chore-magic-number-governance](../changes/chore-magic-number-governance/summary.md) - 魔数治理 Phase 2 15/15（0087 easy + 0088 medium + 0089 hard）
  - [chore-chat-service-file-split](../changes/chore-chat-service-file-split/summary.md) - chat_service.py mixin 分解（4916→~1100 行基类 + 7 mixin + 1 helper）
  - [chore-nl2sql-service-file-split](../changes/chore-nl2sql-service-file-split/summary.md) - nl2sql_service.py 8 文件门面拆分
  - [chore-chat-15-residuals-assessment](../changes/chore-chat-15-residuals-assessment/summary.md) - §15 残差 4 项评估（保留 / 挂账 / 关闭）
  - [chore-chat-15-tail-three-items](../changes/chore-chat-15-tail-three-items/summary.md) - KPI 索引 SSOT + 空关键词语义 + 失败路径 LLM 用量
  - [fix-sql-guard-db-side-readonly](../changes/fix-sql-guard-db-side-readonly/summary.md) - 库侧只读兜底（PG/MySQL/Oracle 三库）
  - [fix-plan-scope-gate-b](../changes/fix-plan-scope-gate-b/summary.md) - 半空计划闸门方案 B
  - [fix-oracle-alter-session-best-effort](../changes/fix-oracle-alter-session-best-effort/summary.md) - Oracle ALTER SESSION best-effort 降级
  - [2026-10-13-budget-metering-degraded-visible](../changes/2026-10-13-budget-metering-degraded-visible/summary.md) - 预算闸门静默失效 → 用户可见降级信号（第 7 个 error code `budget_metering_degraded` + 前端两面）
  - **历史里程碑**：完整目录见 `Harness/changes/`（173 个变更，每变更配 `summary.md` SSOT）

### MCP `mcp/`
- [README.md](../mcp/README.md) - 后续 MCP 集成占位

## 快速进入上下文

1. 读 `wiki/architecture.md` 理解全局。
2. 读对应 Phase 的 wiki（如 model-router）。
3. 遵守 `rules/开发流程规范.md` 的 10 阶段流程。
4. 变更结束在 `changes/` 新建目录记录 SSOT。

## 当前进度

### 已完成阶段（Phase 1-9 + 6.x 增量）

| 阶段 | 内容 | 状态 |
|---|---|---|
| Phase 1 | 模型路由 + Token 计量 | ✅ 完成 |
| Phase 2 | 本体管理（Neo4j + Milvus） | ✅ 完成 |
| Phase 3 | 多数据源 + 单表 NL2SQL | ✅ 完成 |
| Phase 4 | 对话 + 图表渲染（Vite + React + SSE） | ✅ 完成 |
| Phase 5 | 多表 JOIN + 向量检索 | ✅ 完成 |
| Phase 5.x | 复杂指标管线（CTE 派生 / 冷指标晋升 / 路由层聚合） | ✅ 完成 |
| Phase 6.x | NL2SQL 深化：REFINE 捷径 / 半空计划闸门（方案 A+B）/ LLM 计量盲区 H1-H9 / 库侧只读兜底 | ✅ 完成 |
| Phase 6.4 | L4 Agent Loop（纯 Python async while loop，非 LangGraph） | ✅ 完成 |
| Phase 7 | 本体语义关联 / 质量报告（wiki 知识层 M1-M8） | ✅ 完成 |
| Phase 8 | RBAC identity + ontology ACL 越权洞修复 + 数据备份 | ✅ 完成 |
| Phase 9 | 数据质量评估报告（异步化 / scope 字段 / CheckConstraint 6 值） | ✅ 完成 |

### 当前工作热点（2026-09-25 → 至今）

| 主题 | 范围 | 状态 |
|---|---|---|
| §2.4 LOW 文件拆分 | nl2sql 8 文件 + chat_service mixin 分解 | ✅ 完成（chat-service-assessment.md §2.4 全 ✅） |
| §2.4 LOW 魔数治理 Phase 2 | 15 项迁 `system_config`（0087/0088/0089） | ✅ 完成（15/15） |
| §15 残差 | 7 项主批 + 4 项残差评估 | ✅ 完成（评估 4 项：保留 prior_cte / 挂账 M9 / 关闭 logger.warning / 关闭 Milvus round-trip） |
| 文档-代码漂移清扫 | §2.5 + 三拨 doc-drift-cleanup（b/c 系列） | ✅ 完成（7 行 ✅） |
| 配置重复字段治理 | `config.py` Settings 9 组重复 + `created_time` 怪胎 | ✅ 完成（2026-09-27） |

**完整 SSOT**：`Harness/wiki/chat-service-assessment.md`（§2.4 + §15）+ `Harness/changes/`（每个变更单点 SSOT）。
