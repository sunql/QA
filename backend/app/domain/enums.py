"""领域枚举。

所有枚举值与外部契约（DB 列、JSON、配置）保持一致。
"""

from __future__ import annotations

from enum import Enum, StrEnum
from typing import Literal


class ProviderType(str, Enum):
    """LLM 提供商类型。"""

    OPENAI = "openai"
    AZURE_OPENAI = "azure_openai"
    MOONSHOT = "moonshot"
    OPENAI_COMPATIBLE_PROXY = "openai_compatible_proxy"
    OLLAMA = "ollama"


class ModelCapability(str, Enum):
    """模型能力类型（``llm_config.capability_type``，P1-07 模型网关）。

    路由契约（P1-07.T02）：**跨能力不得降级** —— Chat 请求失败不得落到
    Embedding 模型，Embedding 失败不得落到 Chat 模型。能力维度是这条契约的
    唯一判据，必须落在**数据**（配置行）上，而不是运行时猜测。

    - ``chat``：文本对话模型（默认；存量 ``llm_config`` 行全部落此值）。
    - ``embedding``：向量模型（专供 embedding_provider / 向量写入路径）。
    - ``rerank``：重排模型（当前**无独立调用入口**，见 baseline.md 缺口登记）。
    - ``vision``：视觉模型（当前**无独立调用入口**；图片走 OCR sidecar）。

    ⚠️ ``vision`` 目前**不**是 Chat 候选池的排除项：视觉模型说 chat 协议，
    是 chat 能力的超集。是否放行由 ``CAPABILITY_CHAT_POOL`` 单点定义。
    """

    CHAT = "chat"
    EMBEDDING = "embedding"
    RERANK = "rerank"
    VISION = "vision"


class ModelStatus(int, Enum):
    """模型配置状态。与设计稿 status TINYINT 对齐。"""

    ACTIVE = 1
    DISABLED = 0


class DataSourceType(str, Enum):
    """业务数据源类型。"""

    MYSQL = "mysql"
    POSTGRESQL = "postgresql"
    ORACLE = "oracle"


class ChartType(str, Enum):
    """图表类型（决策引擎的输出 + 线上契约 chartType 的值域）。

    2026-09-30 图表决策引擎扩容：原 5 类只够表达「列形状」，新增的 6 类用于表达
    分析语义（占比/TOP N/多维/单值/同比/瀑布）。

    ⚠️ 新增值**必须同步前端** `frontend/src/api/chat.ts` 的 `VALID_CHART_TYPES`：
    那里会把未知类型静默降级为 null，漏同步的表现是「图不见了但没有任何报错」。
    """

    TABLE = "table"
    BAR = "bar"
    # 横向柱状：TOP N / 占比行数多 / 类目名长时比竖版可读
    HBAR = "hbar"
    PIE = "pie"
    # 环形：占比且行数少（饼图的同心留白版）
    DONUT = "donut"
    LINE = "line"
    SCATTER = "scatter"
    # 热力图：两个维度 + 一个指标，且交叉矩阵足够稠密
    HEATMAP = "heatmap"
    # 指标卡：单行单值（含 L1 KPI 直答），非 ECharts 渲染
    KPI = "kpi"
    # 柱线组合：时间维 + 两个指标（同比/环比的目标形态）
    COMBO = "combo"
    # 瀑布：构成拆解
    WATERFALL = "waterfall"


class DataType(str, Enum):
    """本体属性数据类型。"""

    STRING = "STRING"
    INT = "INT"
    DECIMAL = "DECIMAL"
    DATETIME = "DATETIME"
    BOOLEAN = "BOOLEAN"


class AggFunction(str, Enum):
    """指标聚合函数。"""

    SUM = "SUM"
    AVG = "AVG"
    COUNT = "COUNT"
    MAX = "MAX"
    MIN = "MIN"


class RuleType(str, Enum):
    """数据质量规则类型。

    COMPLETENESS / VALIDITY / UNIQUENESS / CONSISTENCY / REFERENTIAL：
    Phase 1.1 已实现。TIMELINESS 留 Phase 2 血缘模块再实现。
    """

    COMPLETENESS = "COMPLETENESS"
    VALIDITY = "VALIDITY"
    UNIQUENESS = "UNIQUENESS"
    CONSISTENCY = "CONSISTENCY"
    REFERENTIAL = "REFERENTIAL"
    TIMELINESS = "TIMELINESS"


class Severity(str, Enum):
    """数据质量规则严重级别。"""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"
    INFO = "INFO"


class DerivationType(str, Enum):
    """数据质量规则来源类型（feat-dq-rule-auto-generation spec §4）。"""

    PK_DERIVED = "PK_DERIVED"
    FK_DERIVED = "FK_DERIVED"
    DICT_REF = "DICT_REF"
    ALLOWED_VALUES = "ALLOWED_VALUES"
    NOT_NULL = "NOT_NULL"
    JOIN_CONSISTENCY = "JOIN_CONSISTENCY"
    LLM_DERIVED = "LLM_DERIVED"
    MANUAL = "MANUAL"


class RuleOperator(str, Enum):
    """Feature Rule 阈值运算符（spec §5.2）。

    LT / LTE / GT / GTE：用于 RISK_SCORE（数值越高越差，如 IQR 异常分）。
    LT_INVERSE：用于 RISK_SCORE 0-1 区间（越低越差，如质量分）。
    """

    LT = "lt"
    LTE = "lte"
    GT = "gt"
    GTE = "gte"
    LT_INVERSE = "lt_inverse"  # 0-1 区间 RISK_SCORE（越低越差）


class ScoreType(str, Enum):
    """数据质量评分聚合粒度（Phase 1.3）。

    TABLE：按 target_table 聚合每张表的 6 维评分。
    GLOBAL：跨所有 enabled rule 聚合的整体评分（target_table='*'）。
    DATASET：本期不实现，留 Phase 3+ 决定。
    """

    TABLE = "TABLE"
    GLOBAL = "GLOBAL"


class ObjectType(str, Enum):
    """本体类业务对象类型（Phase 3.4，采购域 Sheet 03 业务对象目录）。

    Master：主数据（物料/供应商/地点等稳定参照实体）。
    Transaction：交易单据（订单/收货/发票/付款/报价等业务单据）。
    Reference：参考/配置/关联（价格配置、请购订单关联等辅助表）。
    Event：事件（本期未使用，预留）。
    """

    MASTER = "Master"
    TRANSACTION = "Transaction"
    REFERENCE = "Reference"
    EVENT = "Event"


class IntentType(str, Enum):
    """用户意图类型（13 类，全量接入流水线，2026-09-27 文档与代码对齐）。

    NL2SQL 主路径（5 类）：
    - QUERY / NEW_QUERY：全新查询（NEW_QUERY 表示有历史状态时开启的新一轮）。
    - REFINE / FOLLOW_UP：多轮意图，需存在会话查询状态（见 intent_service）。

    不进 NL2SQL（1 类）：
    - CLARIFY：询问概念含义。

    本体治理指令（3 类，已接入，`chat_service._handleDefineClass / _handleDefineMetric /
      _handleShowMetric / _handleMapProperty`，详见 chat_service.py:2551-2568）：
    - DEFINE / MAP / METRIC：指标/类/属性创建与查询。

    领域拦截路径（4 类，跳过 NL2SQL 走专项服务）：
    - CHITCHAT：闲聊，直接对话模板回复。
    - SUPPLIER_360：供应商 360° 视图（Phase 5.3，Supplier360Service）。
    - SUPPLIER_RISK：供应商风险 Agent（Phase 5.4，SupplierRiskService）。
    - GRAPH_REASONING：知识图谱多跳推理（Phase 6.3，GraphTraversalService）。
    - AGENT_RUN：Agent 运行时（Phase 6.4，AgentRuntimeService.run_agent_loop）。
    """

    QUERY = "query"
    NEW_QUERY = "new_query"
    REFINE = "refine"
    FOLLOW_UP = "follow_up"
    CLARIFY = "clarify"
    DEFINE = "define"
    MAP = "map"
    METRIC = "metric"
    CHITCHAT = "chitchat"
    # Phase 5.3: 供应商 360° 视图（chat 拦截路径，跳过 NL2SQL 走 Supplier360Service）
    SUPPLIER_360 = "supplier_360"
    # Phase 5.4: 供应商风险 Agent（chat 拦截路径，跳过 NL2SQL 走 SupplierRiskService）
    SUPPLIER_RISK = "supplier_risk"
    # Phase 6.3: 知识图谱多跳推理（chat 拦截路径，跳过 NL2SQL 走 GraphTraversalService）
    GRAPH_REASONING = "graph_reasoning"
    # Phase 6.4: Agent 运行时（用户显式指名 agent_code，走 AgentRuntimeService 调度 Tool）
    AGENT_RUN = "agent_run"


class LineageLayer(str, Enum):
    """数据血缘层级（Phase 2.1）。

    7 层模型覆盖从源端到 AI 应用的完整数据链路：
    - SOURCE_SYSTEM：业务源系统（ERP / SRM / WMS 等）
    - ODS：贴源层（Operational Data Store，原样接入 + 标准化）
    - DWD：明细层（Data Warehouse Detail，融合 + 清洗）
    - DWS：汇总层（Data Warehouse Summary，主题聚合）
    - ADS：应用层（Application Data Store，面向场景的宽表）
    - KPI：指标层（Catalog 度量）
    - AI：AI 推理产物（Feature / Embedding 等）
    """

    SOURCE_SYSTEM = "SOURCE_SYSTEM"
    ODS = "ODS"
    DWD = "DWD"
    DWS = "DWS"
    ADS = "ADS"
    KPI = "KPI"
    AI = "AI"


class RefreshFrequency(str, Enum):
    """血缘边刷新频率（Phase 2.1）。"""

    REALTIME = "REALTIME"
    HOURLY = "HOURLY"
    DAILY = "DAILY"
    WEEKLY = "WEEKLY"


BusinessObjectCode = Literal[
    "SUPPLIER", "MATERIAL", "PO", "GR", "IQC", "NCR"
]
"""业务对象代码字面量类型（Phase 4.4 业务对象注册表 SSOT）。

与 business_object.code 列对齐；DB FK 是权威，本类型仅供 Pydantic 校验。
新增业务对象需要：1) INSERT 一行 business_object；2) 在此 Literal 追加值。

取代原 EntityType 枚举（Phase 3.1），后者的硬编码枚举值已由 business_object
表接管为单点事实。

DEPRECATED: Use BusinessObjectCodeType (Pydantic BeforeValidator) for runtime
validation against the business_object table. The Literal is kept for static
type-checker backward compatibility only — it will not reject new codes.
"""


class SourceSystem(str, Enum):
    """源业务系统（Phase 3.1）。

    覆盖采购域涉及的系统：ERP（Sage X3）/ SRM / QMS / MDM / PLM。
    """

    ERP = "ERP"
    SRM = "SRM"
    QMS = "QMS"
    MDM = "MDM"
    PLM = "PLM"


class MatchRule(str, Enum):
    """编码匹配规则（Phase 3.1）。

    - MDM_MASTER：以 MDM 主数据记录为准（source_key 即 MDM 主键）
    - BUSINESS_KEY：按业务键规则匹配（如 PO 号 + 行号）
    - MAPPING：人工/规则映射表
    """

    MDM_MASTER = "MDM_MASTER"
    BUSINESS_KEY = "BUSINESS_KEY"
    MAPPING = "MAPPING"


class KpiStatus(str, Enum):
    """KPI Catalog 治理状态（Phase 4.1）。

    - DRAFT：草稿中，可任意编辑
    - PUBLISHED：已发布，进入企业级指标目录；PUT 仅修订（revision_count+1）
    - DEPRECATED：已停用（被新版替代或下线），列表保留供历史溯源
    """

    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    DEPRECATED = "DEPRECATED"


class FeatureStatus(str, Enum):
    """AI 特征定义状态（Phase 4.3）。

    - DRAFT：草稿，可任意编辑，不参与计算
    - ACTIVE：已启用，参与 compute-batch 批量计算
    - DEPRECATED：已停用，保留供历史溯源，不参与计算
    """

    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    DEPRECATED = "DEPRECATED"


class FeatureRefreshFrequency(str, Enum):
    """AI 特征刷新频率（Phase 4.3）。

    与血缘边 RefreshFrequency（REALTIME/HOURLY/DAILY/WEEKLY）语义不同：
    特征是「预计算快照」，按日/周/月刷新，无实时/小时级。
    """

    DAILY = "DAILY"
    WEEKLY = "WEEKLY"
    MONTHLY = "MONTHLY"


class DocumentType(str, Enum):
    """文档类型（Phase 5.1）—— **已知类型白名单**，不是运行时全集。

    ⚠️ 2026-12-02 起：运行时可选取值的 SSOT 是**字典表**
    `system_dictionary_item`（`dict_type='DOCUMENT_TYPE'`）—— 前端下拉与
    后端写入校验都查它；字典可运行时增删，故**写入不再用本枚举做硬门**
    （也不加 DB CHECK，否则字典新增的类型写不进数据）。
    本枚举的用途：① 开发期已知类型白名单；② 回归测试清单；
    ③ 不在枚举但在字典内的 code 允许写入（仅 warning 日志）。
    新增运行时类型**无需改本枚举**。
    """

    CONTRACT = "CONTRACT"
    REPORT_8D = "8D_REPORT"
    AUDIT_REPORT = "AUDIT_REPORT"
    SPEC = "SPEC"
    SOP = "SOP"
    QUALITY_AGREEMENT = "QUALITY_AGREEMENT"
    INSPECTION_SPEC = "INSPECTION_SPEC"
    REMEDIATION_REPORT = "REMEDIATION_REPORT"
    PURCHASE_SPEC = "PURCHASE_SPEC"
    MEETING_MINUTES = "MEETING_MINUTES"
    SAFETY_SHEET = "SAFETY_SHEET"
    # 非字典成员：DB 零使用、前端从未出现（2026-12-02 核对），仅作白名单存档。
    QUALITY = "QUALITY"
    OTHER = "OTHER"


class DocumentStatus(str, Enum):
    """文档状态（Phase 5.1）。"""

    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    ARCHIVED = "ARCHIVED"


class DocumentSecurityLevel(str, Enum):
    """文档安全等级（Phase 5.1）。L1=公开，L2=内部，L3=机密。"""

    L1 = "L1"
    L2 = "L2"
    L3 = "L3"


class DocEntityRelationType(str, Enum):
    """文档-实体关联类型（Phase 5.1）。

    与 frontend/src/types/document.ts DOC_RELATION_TYPE_OPTIONS 保持一致。
    """

    CONTRACT = "CONTRACT"
    REPORT_8D = "8D_REPORT"
    AUDIT_REPORT = "AUDIT_REPORT"
    SPEC = "SPEC"
    SOP = "SOP"
    QUALITY_AGREEMENT = "QUALITY_AGREEMENT"
    INSPECTION_SPEC = "INSPECTION_SPEC"
    REMEDIATION_REPORT = "REMEDIATION_REPORT"
    OTHER = "OTHER"


class RiskLevel(str, Enum):
    """供应商风险等级（Phase 5.4 Supplier Risk Agent）。

    - HIGH：建议立即介入（暂停新订单 / 启动二方审核）
    - MEDIUM：建议加强监控（提高抽检比例 / 缩短付款周期）
    - LOW：维持当前合作模式
    - UNKNOWN：所有 4 个 feature 均无最新值，无法判定
    """

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    UNKNOWN = "unknown"


class AgentTriggerType(str, Enum):
    """Agent 触发类型（Phase 6.1 Agent Registry）。

    - USER_QUESTION：用户聊天提问触发（最常见）
    - SCHEDULED：定时调度触发（Phase 7+ 调度器引入后使用）
    - EVENT：事件触发（如新订单创建 → 触发风险评估）
    """

    USER_QUESTION = "user_question"
    SCHEDULED = "scheduled"
    EVENT = "event"


class AgentResponseLatency(str, Enum):
    """Agent 响应延迟分类（Phase 6.1）。"""

    REALTIME = "realtime"
    BATCH = "batch"


class AgentStatus(str, Enum):
    """Agent 治理状态（Phase 6.1）。

    - ACTIVE：已启用，可被运行时调度
    - DRAFT：草稿中，未对运行时开放
    - DEPRECATED：已停用，保留供历史溯源
    """

    ACTIVE = "active"
    DRAFT = "draft"
    DEPRECATED = "deprecated"


class AgentPermission(str, Enum):
    """Agent 对数据对象的访问权限（Phase 6.1）。

    - READ：可读全部字段
    - MASKED_READ：可读但敏感字段需脱敏（PII / 商业机密）
    - FORBIDDEN：禁止任何访问
    - FORBIDDEN_WRITE：禁止写入（含审计日志的「仅写不可读」特殊场景）
    """

    READ = "read"
    MASKED_READ = "masked_read"
    FORBIDDEN = "forbidden"
    FORBIDDEN_WRITE = "forbidden_write"


class AgentToolHandlerKind(str, Enum):
    """agent_tool_config.handler_kind 枚举（feat-agent-tool-config-db, 2026-09-03）。

    - BUILTIN: 代码内置 handler（supplier_360 / supplier_risk / graph_traverse）。
    - NL2SQL:  自然语言查询 → NL2SqlService.translate（_assert_read_only SQL 网关）。
    """

    BUILTIN = "BUILTIN"
    NL2SQL = "NL2SQL"


class GrantSubjectType(str, Enum):
    """permission_grant.subject_type 多态主体类型（feat-rbac-identity, 2026-09-07）。

    - USER：直接授予单个用户（用户维度授权）
    - ROLE：授予角色（该角色所有成员继承）
    - ORGANIZATION：授予组织（该组织所有成员继承）
    三者对同一资源取合集即为用户的有效权限。
    """

    USER = "USER"
    ROLE = "ROLE"
    ORGANIZATION = "ORGANIZATION"


class PermissionResourceType(str, Enum):
    """权限资源类型（feat-rbac-identity，数据权限扩展预留）。

    当前仅 MENU 落地；ONTOLOGY_* / KPI / FEATURE 为后续按本体「类/属性/指标」
    控制数据权限时的预留枚举值（届时扩展 permission_service 解析逻辑即可，
    permission_grant.subject 模型与合集语义完全复用）。
    """

    MENU = "MENU"
    # ---- 以下为数据权限预留值（未落地，仅占位） ----
    ONTOLOGY_CLASS = "ONTOLOGY_CLASS"
    ONTOLOGY_PROPERTY = "ONTOLOGY_PROPERTY"
    METRIC = "METRIC"


class ClassRelationType(str, Enum):
    """本体「类 × 类」语义关系类型（Phase 5.6 关系重构，人工声明）。

    两个本体类之间由用户在语义关系页显式建立的方向性关系，PG ontology_relation
    为 SSOT、Neo4j (:Class)-[:{TYPE}]->(:Class) 为镜像。初值 6 个，词表可扩展：
    新增值会被 neo4j_client.CLASS_RELATION_TYPES / service._CLASS_RELATION_VALUES
    自动继承（两者都由此枚举派生），只需再同步前端
    SEMANTIC_RELATION_TYPE_OPTIONS + i18n（enums.semanticRelationType.*）。
    """

    SUPPLIES = "SUPPLIES"
    CONTAINS = "CONTAINS"
    GENERATES = "GENERATES"
    INSPECTED_BY = "INSPECTED_BY"
    GENERATED = "GENERATED"
    RELATED_TO = "RELATED_TO"


class ReportStatus(str, Enum):
    """评估报告状态（feat-dq-evaluation-report；progress 2026-09-15）。

    DRAFT: 草稿态，不出现在列表（除非查询时显式带 status 过滤）；可继续编辑。
    PUBLISHED: 已发布，对所有登录用户可见，可被分享/定时生成。
    PENDING: 已创建但评估任务尚未开始（后台调度中）。
    RUNNING: 评估进行中；前端轮询 GET /reports/{id}/progress 拿当前进度。
    COMPLETED: 评估成功完成，snapshot 字段已写完。
    FAILED: 评估异常，snapshot 内含错误信息，前端 progress.message 展示。
    """

    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"


class ReportTimeWindowType(str, Enum):
    """定时报告的时间窗口类型（feat-dq-evaluation-report）。

    LAST_7D: 取最近 7 天数据；LAST_30D: 最近 30 天；LAST_RUN: 上次 evaluate 之后
    的新数据（首次运行 = 全表扫描，后续增量）。本枚举仅用于定时 schedule，
    单次报告直接传 time_window_start/end 即可。
    """

    LAST_7D = "LAST_7D"
    LAST_30D = "LAST_30D"
    LAST_RUN = "LAST_RUN"


class ExportFormat(str, Enum):
    """评估报告导出格式（feat-dq-evaluation-report）。"""

    PDF = "pdf"
    EXCEL = "excel"


class MetricType(str, Enum):
    """本体指标类型（P1 指标技术形态治理）。

    MEASURE：单一度量（加总/平均/计数），无分母。
    RATIO：比率型，必须配 denominator_measure + aggregation_order（辛普森开关）。
    DIFFERENCE：差值型（分子 - 分母），分母语义是减数。
    DERIVED：派生型（由其他指标再加工），P1 只登记，不参与编译。
    """

    MEASURE = "MEASURE"
    RATIO = "RATIO"
    DIFFERENCE = "DIFFERENCE"
    DERIVED = "DERIVED"


class MetricAggregationOrder(str, Enum):
    """比率型指标的聚合阶 —— 辛普森悖论开关，两者绝不可混用。

    WEIGHTED_RATIO：SUM(分子)/SUM(分母)（先聚合后相除，加权口径）。
    AVG_OF_RATIOS：AVG(分子/分母)（先相除后平均，简单平均口径）。
    NONE：非比率型指标。
    """

    WEIGHTED_RATIO = "WEIGHTED_RATIO"
    AVG_OF_RATIOS = "AVG_OF_RATIOS"
    NONE = "NONE"


class MetricExecutionSource(str, Enum):
    """指标可执行口径的来源 —— 显式枚举，禁止自动嗅探 formula 是不是 SQL。

    COMPILED：由结构化列编译出可执行 SQL（P3 编译器落地后才可用）。
    ESCAPE_HATCH：ontology_metric.formula 原文就是可执行 SQL（P1/P2 使用）。
    NONE：无任何可执行路径 ⇒ 不允许 Tier A 直通（可发布，只能走 Tier B）。
    """

    COMPILED = "COMPILED"
    ESCAPE_HATCH = "ESCAPE_HATCH"
    NONE = "NONE"


class MetricStatus(str, Enum):
    """本体指标（技术形态）自身的成熟度。与 KpiStatus（治理状态）不同级。"""

    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"


class MetricSourceRole(str, Enum):
    """本体指标源类在本口径中扮演的角色。

    「这个类在口径里扮演什么角色」正是当前完全缺失的信息。
    """

    NUMERATOR = "NUMERATOR"
    DENOMINATOR = "DENOMINATOR"
    FILTER = "FILTER"
    BASE = "BASE"


class SemanticReleaseStatus(str, Enum):
    """语义发布状态机（P1b / D10 守卫按此判定合法转换）。

    DRAFT → VALIDATED → ACTIVE → ARCHIVED
    - DRAFT：编译产物已落库，可反复修改；
    - VALIDATED：Schema 与哈希校验通过，可被激活；
    - ACTIVE：当前生效快照（同域最多一条，由唯一索引兜底）；
    - ARCHIVED：被新发布取代或人工下线，只读。
    """

    DRAFT = "DRAFT"
    VALIDATED = "VALIDATED"
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class TimeGrain(StrEnum):
    """KPI 时间粒度（P3 D1 / 0143）。

    治理侧显式声明口径的时间粒度，并解析到源类的日期列（`time_column`）。
    值小写，与 SQL / JSON 契约一致。

    ⚠️ DB 列 `kpi_catalog.time_grain` / `ontology_metric.time_grain` 是
    VARCHAR(20) 而非 PG ENUM —— 值域由本枚举与 `TIME_GRAIN_VALUES` 守卫；
    新增值须同步迁移列宽与前端契约。
    """

    DAY = "day"
    WEEK = "week"
    MONTH = "month"
    QUARTER = "quarter"
    YEAR = "year"


# 字面量而非 `frozenset(g.value for g in TimeGrain)`：本文件在收集前 import 链
# （conftest 传递闭包）上，顶层带本地名的调用被 import 期钩子守卫 fail-closed
# （test_ci_conftest_chain 实证）。枚举↔集合一致性由 test_kpi_time_grain_model 钉死。
TIME_GRAIN_VALUES: frozenset[str] = frozenset({"day", "week", "month", "quarter", "year"})
