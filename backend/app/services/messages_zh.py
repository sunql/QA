"""中文用户面向文案集中模块。

将原本散落在 ``app/services/`` 与 ``app/infrastructure/`` 各处的
user-facing 中文字面量集中。本模块**仅含字面量**，不引入 i18n 框架；
调用方按需 import 常量或用 ``str.format(**kwargs)`` 注入变量。

未来若需多语言，把本模块替换为 ``messages.get(lang, key)`` 调用即可，
无需改动业务代码。

包含：
- 通用错误（兜底、限流）
- 领域命令文案（DEFINE / MAP / METRIC）
- 本体/数据源/模型配置错误文案
- SQL 安全校验文案
- 路由/闲聊文案

不在本模块：
- LLM prompt 模板（属于模型指令，归模块常量如 ``_CLARIFY_SYSTEM_PROMPT``）
- ``logger.*`` 中的运维文案（面向运维排障）
- docstring 中的中文（文档）

导入：
- ``from types import MappingProxyType`` —— 只读映射常量的唯一来源
- ``from typing import Mapping`` —— 常量的类型标注

- 正则表达式 pattern 内的字符（逻辑而非文案）
"""

from collections.abc import Mapping
from types import MappingProxyType

# =============================================================================
# 通用
# =============================================================================

MSG_INTERNAL_ERROR = "服务内部错误，请稍后重试"
# 解析出的模型配置无法构造 LLM 客户端（无 API key，含各 provider 的 env 回退）
# 时抛 LLMUnavailableError（503）的文案，与 doc_qa/wiki_qa 同口径。
MSG_LLM_UNAVAILABLE = "未配置可用的 LLM，无法回答该问题"

# P2-1 review M1：SSE error 事件脱敏文案（前端只看到这些，原始 provider 文案进日志）
# PROVIDER_TRANSIENT 5xx/timeout/429
MSG_LLM_PROVIDER_TRANSIENT = "AI 服务暂时繁忙，请稍后重试"
# PROVIDER_PROTOCOL 4xx 永久错误 / JSON parse failure
MSG_LLM_PROVIDER_PROTOCOL = "AI 服务返回异常，请稍后重试或换个问题提问"
# LLM 通用兜底（分类器命中 LLM 但细分类型未覆盖到时）
MSG_LLM_GENERIC = "AI 服务异常，请稍后重试"
# DB_CONNECTIVITY 数据源连接失败
MSG_DATASOURCE_CONNECTIVITY = "数据源连接失败，请稍后重试或联系管理员"
# QUERY_TIMEOUT 数据源查询超时
MSG_QUERY_TIMEOUT = "查询超时，请简化您的问题或稍后重试"

# 多步查询降级收尾（无汇总步骤）：有数据步骤成功 / 全部失败。`{done}`/`{total}`
# 为本轮完成的数据步骤数与总步骤数，用 str.format 注入。
MSG_MULTI_STEP_DEGRADE_PARTIAL = (
    "多步查询已完成 {done}/{total} 个数据步骤，但汇总分析失败，请重试或简化您的问题。"
)
MSG_MULTI_STEP_DEGRADE_FAILED = "多步查询执行过程中出现异常，请重试或简化您的问题。"

# 拆步结果超出数据步上限：执行缝拒收（不是执行失败）。`{steps}` 是模型要求的
# **真实**步数、`{limit}` 是上限。刻意报出真实步数——只说「问题太复杂」用户无从
# 判断该缩到什么程度，给出步数才知道要砍掉几项。
MSG_PLAN_TOO_MANY_STEPS = (
    "该问题需要拆解为 {steps} 步，超出 {limit} 步上限，"
    "请聚焦单一维度提问（如先分析客户层面原因）。"
)
# MSG_RATE_LIMITED 在 app/domain/error_messages.py（基础设施层）

# 消息角色 → 中文说话人标签（MessageList 渲染使用）
MSG_SPEAKER_USER = "用户"
MSG_SPEAKER_ASSISTANT = "助手"


# =============================================================================
# 服务状态监控
# =============================================================================

# 单项依赖服务探测超时的提示
MSG_SERVICE_CHECK_TIMEOUT = "探测超时"
# 探测失败但错误详情不宜直出（可能含用户名/内网主机等敏感信息），完整异常只写服务端日志
MSG_SERVICE_CHECK_FAILED = "探测失败（详见服务端日志）"
# Embedding 服务未配置任何端点（无 EMBEDDING_API_BASE，也无激活的 provider）
MSG_EMBEDDING_NOT_CONFIGURED = "未配置 Embedding 端点（EMBEDDING_API_BASE 或激活的 provider）"


# =============================================================================
# 闲聊（CHITCHAT）
# =============================================================================

# 当意图判定为闲聊时的固定欢迎语；不调用 LLM，直接返回给前端
MSG_CHITCHAT_GREETING = (
    "你好！我是智能问答助手，可以基于本体元数据把自然语言问题转换为 SQL 查询，"
    "并用图表展示结果。你可以试试：\"各供应商的收货数量汇总\"。"
)


# =============================================================================
# 领域命令：DEFINE / MAP / METRIC
# =============================================================================

# 领域命令写入口的权限提示（/metric、/define、/map 会写本体/指标等治理数据）
MSG_DOMAIN_WRITE_ADMIN_REQUIRED = (
    "该操作会修改本体类/属性/指标等治理数据，仅管理员可执行。"
    "如需调整请联系系统管理员，或改用查询方式提问。"
)

# 引导用户正确使用「定义指标」自然语言命令
MSG_DEFINE_METRIC_GUIDE_PREFIX = "请使用格式：定义指标 指标名 = 公式。例如："
MSG_DEFINE_METRIC_GUIDE_EXAMPLE = "定义指标 销售额 = SUM(order.amount)"

# 指标已创建的回复模板，{name} 指标名 {formula} 公式
MSG_METRIC_DEFINED = "指标「{name}」已定义：{formula}"

# B5：/metric 成功后自动挂靠的 DRAFT KPI 户头尾注，{code} 户头编码
MSG_METRIC_DRAFT_KPI_SUFFIX = "（已创建草稿 KPI 户头 {code}，补全治理字段并发布后生效）"

# 引导用户使用 /define 斜杠指令创建类
MSG_DEFINE_CLASS_GUIDE_PREFIX = "请使用格式：/define 类名 [alias=别名] [desc=描述]。例如："
MSG_DEFINE_CLASS_GUIDE_EXAMPLE = "/define 产品 alias=Product desc=公司销售商品"

# 类已创建的回复模板，{name} 类名 {alias} 别名（可选）
MSG_CLASS_CREATED = "类「{name}」已创建"
MSG_CLASS_ALIAS_SUFFIX = "（别名 {alias}）"

# 当前没有指标 / 列出指标
MSG_NO_METRICS_DEFINED = (
    "当前没有定义任何指标。你可以使用「定义指标 指标名 = 公式」来创建。"
)
MSG_METRIC_LIST_HEADER = "系统已定义以下指标：\n"

# 引导用户使用「把 X 映射到 Y」自然语言命令
MSG_MAP_PROPERTY_GUIDE = (
    "请使用格式：把 属性名 映射到 目标类。例如：把 customer_name 映射到 Customer"
)
MSG_MAP_PROPERTY_NOT_FOUND = (
    "未找到属性「{source}」或目标类「{target}」，无法建立映射。"
)
MSG_MAP_PROPERTY_RETRY_HINT = "请确认属性名与类名后重试。"
MSG_MAP_PROPERTY_OK = "属性「{property}」已映射到类「{className}」"


# =============================================================================
# 数据质量规则（data_quality_rule）
# =============================================================================

MSG_DQ_RULE_NOT_FOUND = "数据质量规则 id={id} 不存在"
MSG_DQ_RULE_CODE_EXISTS = "数据质量规则编码「{code}」已存在"

# dq-rule-auto-generation Task 6: LLM advisory
MSG_DQ_GEN_LLM_UNAVAILABLE = "AI 辅助不可用，请稍后重试或手动填写约束"
MSG_DQ_GEN_LLM_PARSE_ERROR = "AI 返回格式无法解析，请稍后重试"
MSG_DQ_GEN_BAD_VALUE = "不允许包含单引号字符"
MSG_DQ_GEN_PROPERTY_NOT_FOUND = "本体属性 id={id} 不存在"

# Phase 1.2 evaluator
MSG_DQ_EVAL_INVALID_IDENTIFIER = (
    "数据质量评估 SQL 标识符不合法（仅允许字母/数字/下划线，且不以数字开头）: {value}"
)
MSG_DQ_EVAL_INVALID_EXPRESSION = (
    "数据质量评估表达式不合法（仅允许标识符 + 比较 + 算术 + 括号）: {value}"
)
MSG_DQ_EVAL_INVALID_REF_FORMAT = (
    "REFERENTIAL 规则的 rule_expression 必须为 `REF <ref_table>.<ref_column>` 格式，收到: {value}"
)
MSG_DQ_EVAL_RULE_EXPRESSION_REQUIRED = (
    "规则类型 {ruleType} 必须填写 rule_expression"
)
MSG_DQ_EVAL_TARGET_COLUMN_REQUIRED = (
    "规则类型 {ruleType} 必须填写 target_column"
)
MSG_DQ_EVAL_DATASOURCE_NOT_FOUND = "评估 DQ 规则 {ruleId} 找不到关联业务数据源"
MSG_DQ_EVAL_RULE_TYPE_UNSUPPORTED = "不支持的数据质量规则类型: {ruleType}"
# feat-eval-fail-reason (2026-09-15)：FAIL 时填 message，让前端能看到「为什么没通过」。
# 模板：实际通过率 < 阈值；总 N 条 / 通过 M 条
MSG_DQ_EVAL_FAIL_REASON = (
    "未通过：实际通过率 {passRate}% < 阈值 {threshold}%"
    "（总 {total} 条，通过 {passed} 条）"
)


# =============================================================================
# 数据血缘（data_lineage，Phase 2.1）
# =============================================================================

MSG_LINEAGE_EDGE_NOT_FOUND = "数据血缘边 id={id} 不存在"
MSG_LINEAGE_EDGE_EXISTS = (
    "已存在相同上下游的血缘边: {src} -> {tgt}（source_field / target_field 需同时区分）"
)
MSG_LINEAGE_SELF_LOOP = (
    "血缘边禁止自指（source 与 target 同层同对象），收到: {src} -> {tgt}"
)


# =============================================================================
# 跨系统编码映射（entity_mapping，Phase 3.1）
# =============================================================================

MSG_ENTITY_MAPPING_NOT_FOUND = "编码映射 id={id} 不存在"
MSG_ENTITY_MAPPING_EXISTS = (
    "已存在同实体类型 + 企业代理键 + 源系统的映射: "
    "{entityType} enterprise_key={enterpriseKey} source_system={sourceSystem}"
)
MSG_ENTITY_MAPPING_DATE_RANGE = "生效日期不得晚于失效日期: {effectiveDate} > {expiryDate}"
MSG_ENTITY_MAPPING_BULK_TOO_LARGE = "批量导入单次最多 {maxRows} 行，实际 {actualRows} 行"
MSG_ENTITY_MAPPING_BULK_EMPTY = "批量导入请求体为空"


# =============================================================================
# 供应商 360° ADS 视图（Phase 5.3）
# =============================================================================

# enterprise_key 在 entity_mapping 中找不到 → 提示该 supplier 尚未建档
MSG_SUPPLIER_360_NOT_FOUND = (
    "供应商 enterprise_key={key} 不存在或尚未在 entity_mapping 建档"
)

# Risk Agent 同样依赖 entity_mapping，复用 Supplier360 的 NotFound 通用消息
# （与 Phase 4.5 ACL 原则一致：避免「不存在 vs 无权限」侧信道）。
MSG_SUPPLIER_RISK_NOT_FOUND = MSG_SUPPLIER_360_NOT_FOUND

# 风险等级 → 建议动作（按等级静态生成，Phase 5.4 Round 1 不调 LLM）
MSG_RISK_ACTIONS_HIGH: tuple[str, ...] = (
    "暂停新增采购订单",
    "启动二方现场审核",
    "收紧付款账期至 30 天内",
    "通知质量与采购负责人介入",
)
MSG_RISK_ACTIONS_MEDIUM: tuple[str, ...] = (
    "加强来料抽检比例（建议 ≥ 30%）",
    "缩短付款账期至 45 天内",
    "下季度安排一次现场评审",
)
MSG_RISK_ACTIONS_LOW: tuple[str, ...] = (
    "维持当前合作模式",
    "下季度例行复核即可",
)
MSG_RISK_ACTIONS_UNKNOWN: tuple[str, ...] = (
    "暂无可用风险数据，请先在数据治理页触发 feature_value 计算",
)

# LLM 不可用时按违规 feature 拼装的降级模板（fallback_template）
MSG_RISK_POINTS_TEMPLATE = "该供应商存在以下风险点：{reasons}"


# =============================================================================
# 模型路由
# =============================================================================

MSG_NO_MODEL_AVAILABLE = "没有可用的模型配置"
MSG_NO_ENABLED_MODEL = "没有启用的模型配置"

# =============================================================================
# 模型网关（P1-07：能力契约 / 敏感数据路由 / Embedding 身份）
# =============================================================================

#: 候选池里没有满足能力契约的模型（跨能力不降级 ⇒ 快速失败，不静默降级）。
MSG_NO_MODEL_FOR_CAPABILITY = "没有可用于{capability}的模型，请联系管理员配置"
#: 用户显式选中的模型能力不符（选了向量/重排模型来提问）。
MSG_MODEL_CAPABILITY_MISMATCH = (
    "所选模型 {model} 不是{capability}模型（能力类型：{actual}），不能用于本请求"
)
#: 受控数据不得路由到未授权的外部模型（P1-07 T03）。
MSG_CONTROLLED_DATA_MODEL_DENIED = (
    "当前数据源为受控数据，所选模型 {model} 未获授权处理受控数据；"
    "请改用已授权模型或联系管理员授权"
)
#: 受控数据授权名单为空 ⇒ 没有任何外部模型可用于受控数据。
MSG_CONTROLLED_DATA_NO_AUTHORIZED_MODEL = (
    "当前数据源为受控数据，但没有已授权处理受控数据的模型；"
    "请联系管理员授权模型或改用非受控数据源"
)


# =============================================================================
# 模型配置 CRUD
# =============================================================================

MSG_MODEL_CONFIG_NAME_EXISTS = "模型名 {name} 已存在"
MSG_MODEL_CONFIG_NOT_FOUND = "模型配置 {id} 不存在"
# ChatService 中指定的 modelId 无效或已禁用
MSG_MODEL_CONFIG_UNAVAILABLE = "指定的模型配置 {id} 不存在或已禁用"


# =============================================================================
# Embedding 服务注册表
# =============================================================================

MSG_EMBEDDING_PROVIDER_NAME_EXISTS = "embedding 服务名 {name} 已存在"
MSG_EMBEDDING_PROVIDER_NOT_FOUND = "embedding 服务 {id} 不存在"
# 并发激活冲突（DB 层部分唯一索引兜底）：两个请求同时把不同服务置为激活
MSG_EMBEDDING_PROVIDER_ACTIVE_CONFLICT = "同时存在多个待激活的 embedding 服务，操作冲突，请重试"
# 运行时维度守卫：激活的 embedding 服务输出维度必须与 Milvus 集合一致，否则语义检索
# 插入/查询会静默错乱。提示走重建 + 回填流程（scripts/backfill_milvus_embeddings.py）。
MSG_EMBEDDING_PROVIDER_DIMENSION_MISMATCH = (
    "embedding 服务 {name}（来源 {source}）输出维度 {dimension} 与 Milvus 集合维度 {milvusDimension} 不一致；"
    "请重建集合为 {dimension} 维并回填（scripts/backfill_milvus_embeddings.py）"
)
# provider_type 守卫（H7）：该列此前是死元数据（工厂从不读，任何值都按 OpenAI 兼容
# 处理）。已知集合 = KNOWN_PROVIDER_TYPES，与前端 types/embeddingProvider.ts 一致。
MSG_EMBEDDING_PROVIDER_TYPE_UNKNOWN = (
    "embedding 服务 {name}（id={id}）的 provider_type={providerType} 不在已知集合内"
    "（已知：{known}）；未知类型不再静默按 OpenAI 兼容处理，请改为已知值"
    "（前端下拉与后端 KNOWN_PROVIDER_TYPES 需同步扩展）"
)


# =============================================================================
# 本体（Ontology）
# =============================================================================

# Class 错误
MSG_CLASS_NAME_EXISTS = "类名 {name} 已存在"
# fix-import-tombstone-name-guard：类名被**软删除墓碑**占用时的专用文案。
# 只说「已存在」会让用户两头找不着：本体管理页默认过滤 valid_to（看不见墓碑），
# 导入期又反复报已存在 ⇒ 死结。故此处点名墓碑 id + 删除时间 + 处置路径。
# ⚠️ 处置路径写全：恢复只是把墓碑复活成**活类**，类名**照样被占**
# ⇒ 真正释放类名还要「恢复后改名」⇒ 只写「恢复」会把用户送进第二个死胡同。
# ⚠️ **改名需本体管理员权限**（PUT /ontology/classes/{id} 是 admin-only），
# 而「恢复」对 owner 部门成员开放 ⇒ 非 admin 用户照做会被 403 挡在第二步
# ⇒ 用户从「看不见的死结」变成「看得见且改不掉的活类」⇒ 文案要点明权限要求。
# 两步权限**不同** ⇒ 都要写明：恢复 = owner 部门成员或管理员；改名 = 仅管理员。
MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE = (
    "类名 {name} 已被一个已删除的类占用（id={id}，删除于 {when}）："
    "请到「本体管理」页开启「显示已删除」，恢复该类（需 owner 部门成员或管理员）"
    "后将其改名以释放该类名（改名需本体管理员权限）；或改用其他类名"
)
# 改名路径专用：用户正在把类改成 {name}，而 {name} 被墓碑占着 ⇒ 处置动作是
# 「恢复**那个**类并给它改名」，而不是「把它（用户正在改名的类）改名」——
# 后者读起来像绕圈（用户以为自己已经在改名了）。
MSG_CLASS_NAME_OCCUPIED_BY_TOMBSTONE_RENAME = (
    "目标类名 {name} 已被一个已删除的类占用（id={id}，删除于 {when}）："
    "请到「本体管理」页开启「显示已删除」，恢复该类（需 owner 部门成员或管理员）"
    "并将它改名以释放类名 {name}（改名需本体管理员权限）；或改用其他类名"
)
MSG_PARENT_CLASS_NOT_FOUND = "父类 id={id} 不存在"
# D03 · V1.4：父类**存在但已失效**（软删除墓碑）⇒ 不能作为继承父类。
# 父类墓碑在「本体管理」页默认不可见（valid_to 过滤）⇒ 只说「不存在」会让用户
# 既查不到父类、也建不出子类 ⇒ 死结；必须点名父类 id 与失效时间 + 处置路径。
MSG_PARENT_CLASS_EXPIRED = (
    "父类 id={id} 已失效（valid_to={valid_to}），不能作为继承父类："
    "请先在「本体管理」页开启「显示已删除」恢复该父类，或改选其他父类"
)
MSG_ONTOLOGY_CLASS_NOT_FOUND = "OntologyClass id={id} 不存在"
MSG_ONTOLOGY_CLASS_EXPIRED = (
    "OntologyClass id={id} 已失效（valid_to={valid_to}），请基于当前版本更新"
)
MSG_CLASS_INHERIT_SELF = "类不能继承自身"
MSG_CLASS_INHERIT_CYCLE = "父类 id={id} 是当前类的后代，设置继承会形成环"
MSG_INHERIT_CHECK_UNAVAILABLE = "继承环检测不可用，已拒绝更新"
MSG_CLASS_ALREADY_EXPIRED = "OntologyClass id={id} 已是历史版本，无需重复删除"
MSG_CLASS_NOT_EXPIRED = "OntologyClass id={id} 未软删除，无需恢复"

# Property / Metric 错误
MSG_ONTOLOGY_PROPERTY_NOT_FOUND = "OntologyProperty id={id} 不存在"
MSG_ONTOLOGY_METRIC_NOT_FOUND = "OntologyMetric id={id} 不存在"

# Join 目录错误
MSG_ONTOLOGY_JOIN_NOT_FOUND = "OntologyJoin id={id} 不存在"
MSG_ONTOLOGY_JOIN_COLUMN_COUNT_MISMATCH = (
    "源列与目标列数量必须一致（source_columns 与 target_columns 逐列配对）"
)
MSG_ONTOLOGY_JOIN_DUP = "该关联关系已存在（相同源类/源列 → 目标类/目标列）"

# 语义关系（ontology_relation）错误
MSG_ONTOLOGY_RELATION_NOT_FOUND = "OntologyRelation id={id} 不存在"
MSG_ONTOLOGY_RELATION_DUP = "该语义关系已存在（相同源类 → 目标类 → 关系类型）"
MSG_ONTOLOGY_RELATION_SELF = "源类与目标类不能相同（语义关系必须是两个不同类之间）"
MSG_ONTOLOGY_RELATION_INVALID_TYPE = "不支持的关系类型: {relationType}"

# 向量检索 / 同步（Milvus）
MSG_VECTOR_SEARCH_FAILED = "向量检索失败"

# ── Schema 自动发现（schema_introspection_service）────────
MSG_DATASOURCE_USERNAME_INVALID_ORACLE_OWNER = "数据源用户名不能作为 Oracle schema owner"
MSG_DATASOURCE_TYPE_NOT_SUPPORTED = "不支持的数据源类型: {dsType}"
MSG_DATASOURCE_SCHEMA_READ_FAILED = "数据源 {datasourceId} schema 读取失败"
MSG_DATASOURCE_SCHEMA_READ_FAILED_DETAIL = "业务数据库读取失败，请检查数据源连接配置，详见服务端日志"
MSG_DATASOURCE_SCHEMA_TABLE_LIMIT_EXCEEDED = "数据源 {datasourceId} schema 表数量 {tableCount} 超过上限 {maxTables}"
MSG_DATASOURCE_SCHEMA_TABLE_LIMIT_DETAIL = "请检查 schema owner 范围，或调整上限配置"
MSG_VECTOR_SYNC_FAILED = "向量同步失败: {exc}"


# =============================================================================
# 数据源（Datasource）
# =============================================================================

MSG_DATASOURCE_NOT_FOUND = "数据源 {id} 不存在"
MSG_DATASOURCE_INACTIVE = "数据源 {id} 已停用，不可用于查询；请在数据源管理页启用后再试。"
# L0 数据源可见性（2026-12-09 批 P0，设计 §8.2/§15）：不可见 ⇒ 403。
# 刻意**不回显** visible_roles 等内部状态（防枚举侧信道，与 acl_service 同口径）。
MSG_DATASOURCE_ACCESS_DENIED = "无权访问该数据源：当前账号的角色不在该数据源的可见角色范围内。"
# 表级数据权限（2026-12-09 批 P2，设计 §7/§15）：执行层守卫文案。
MSG_TABLE_ACCESS_DENIED = (
    "无权访问数据源 {datasourceId} 中的表：{tables}。"
    "请联系管理员授予对应表的访问权限。"
)
MSG_TABLE_ACL_UNAVAILABLE = (
    "表级权限判定不可用（{reason}），已拒绝执行（fail-closed）。"
)
MSG_TABLE_ACL_SCOPE_MISSING = (
    "当前执行缺少数据访问身份（RequestScope），已拒绝执行（fail-closed）。"
)
# 表级数据权限管理面（2026-12-09 批 P5，设计 §7/§15）：授权写接口文案。
# 表名非法 / 不存在 ⇒ 400（fail-closed：宁可不授权，也不要授一张不存在的表）。
MSG_DATA_PERM_INVALID_TABLE = "表名非法：{table}"
MSG_DATA_PERM_TABLE_NOT_FOUND = (
    "表 {table} 不在数据源 {datasourceId} 的 schema 缓存中，无法授权。"
)
MSG_DATA_PERM_SCHEMA_CACHE_EMPTY = (
    "数据源 {datasourceId} 尚无 schema 缓存，表名无法校验，已拒绝授权（fail-closed）。"
)
MSG_DATA_PERM_SUBJECT_NOT_FOUND = "{subjectType} 主体不存在：id={subjectId}"
MSG_DATA_PERM_GRANT_NOT_FOUND = "数据表授权记录不存在：id={id}"
MSG_DATASOURCE_TYPE_UNKNOWN = (
    "数据源「{name}」的类型「{type}」无法识别，已拒绝生成 SQL。"
    "请编辑该数据源重新保存（支持：mysql / postgresql / oracle），或联系管理员修正。"
)
MSG_DATASOURCE_CONNECT_FAILED = "连接失败: {message}"
MSG_DATASOURCE_HOST_NOT_ALLOWED = "主机 {host} 不在允许列表内"
MSG_DATASOURCE_HOST_ALLOWLIST_DETAIL = "允许的主机: {hosts}"
MSG_DATASOURCE_NAME_EXISTS = "数据源名称 {name} 已存在"
# 研究域建会话时的数据源解析失败（Task 13e）：无**启用**数据源 ⇒ 执行业务 SQL 无处可去。
# 刻意显式报错而非回落应用元数据库会话 —— 那正是「研究侧查不到业务表」的历史根因。
MSG_DATASOURCE_NONE_AVAILABLE = "未配置可用的业务数据源，无法开始研究：请先新建并启用一个数据源"
# MSG_DATASOURCE_CONNECT_OK 在 app/domain/error_messages.py（基础设施层）


# =============================================================================
# NL2SQL 引擎错误（用于 raise + StreamEvent error 字段）
# =============================================================================

MSG_NL2SQL_PLAN_INVALID = (
    "无法生成有效的查询计划，请换一种问法或补充本体元数据"
)
MSG_NL2SQL_PLAN_VALIDATION_FAILED = (
    "无法生成通过校验的查询计划，请换一种问法或补充本体元数据"
)
MSG_NL2SQL_SQL_INVALID = (
    "无法生成有效的查询 SQL，请换一种问法或补充本体元数据"
)
MSG_NL2SQL_SQL_FAILED = "无法生成 SQL"

# Top-N 占比分母守卫（feat-nl2sql-share-denominator-guard，2026-10-02）：
# 真机回归——同一问题两次生成，一次用独立 CTE 分母（对）、一次在 Top-N 过滤后的
# 行集上用窗口函数算分母（恒 100%，错）。prompt 负向约束是概率性的，形态级拦截
# 才是确定性的，故三层：L1 生成时拦截（本反馈）+ L3 结果不变量 + L2 歧义示警。
MSG_NL2SQL_SHARE_DENOMINATOR_FEEDBACK = (
    "占比类指标的分母不得在 Top-N 过滤后的行集上用窗口函数计算（分母会只剩 Top-N 行，"
    "占比恒等于 100%）；请用独立 CTE 从过滤前明细计算每组总量（如 sup_total），"
    "再用 JOIN 关联回主查询"
)
MSG_NL2SQL_SHARE_INVARIANT_FAILED = (
    "占比校验未通过：Top-N 占比之和超过 100%，结果不可信"
    "（分母可能受 Top-N 过滤影响），请换一种问法或补充约束"
)
MSG_NL2SQL_SHARE_AMBIGUOUS_WARNING = (
    "⚠️ 各组占比均为 100%：若各组涉及的明细种类多于 Top-N 的 N，"
    "此结果可能存在分母错误，建议核对。"
)
MSG_NL2SQL_DENOMINATOR_CONTRACT_WARNING = (
    "⚠️ KPI 口径提示：治理契约声明的分母列 {declared} 未全部出现在"
    "生成 SQL 的分母表达式中（缺少 {missing}），结果口径可能与"
    "治理声明不一致，建议核对。"
)


# =============================================================================
# NL2SQL 术语字典
# =============================================================================

MSG_TERM_DICT_TERM_EXISTS = "术语「{term}」已存在"
MSG_TERM_DICT_NOT_FOUND = "术语 id={id} 不存在"
# 写入口引用完整性（fix-governance-write-gate）：类/属性必须是存活本体。
MSG_TERM_DICT_CLASS_NOT_FOUND = "术语映射的本体类不存在：{className}"
MSG_TERM_DICT_CLASS_EXPIRED = "术语映射的本体类已下线：{className}（请改用当前存活的类名）"
MSG_TERM_DICT_PROPERTY_NOT_FOUND = (
    "术语映射的属性「{propertyName}」不属于本体类 {className}（按属性名或物理列名匹配）"
)
MSG_TERM_DICT_PROPERTY_REQUIRES_CLASS = "映射属性时必须同时指定映射类（mappedClassName）"

# ---- 术语候选 / 待审状态机（V1.4 缺口修复线 2 · 迁移 0224）----
MSG_TERM_REVIEW_DISABLED = (
    "术语评审未启用（ENABLE_TERM_DICTIONARY_REVIEW 未开启）"
    "：确认 / 拒绝 / 回滚入口默认关闭"
)
MSG_TERM_REVIEW_NOT_PENDING = (
    "术语 id={id} 当前状态为 {status}，只有待审候选可以确认 / 拒绝"
)
MSG_TERM_REVIEW_EVAL_REF_REQUIRED = "确认发布必须绑定评测编号（evaluationRef）"
MSG_TERM_REVIEW_PENDING_EXISTS = "术语「{term}」已有待审候选，请先处理该候选"
MSG_TERM_REVIEW_NO_HISTORY = "术语「{term}」没有可回滚的历史版本"
MSG_TERM_REVIEW_HISTORY_NOT_PUBLISHED = (
    "术语「{term}」的上一版本状态为 {status}，未发布过，不能回滚"
)

# ---- Wiki 知识管理（feat-wiki-knowledge）----
MSG_WIKI_PAGE_NOT_FOUND = "知识条目「{pageId}」不存在"
MSG_WIKI_PAGE_DUPLICATE = "知识条目 ID「{pageId}」已存在"
MSG_WIKI_PAGE_DUPLICATE_SKIPPED = "知识条目 ID「{pageId}」已存在且正文一致，本次导入跳过"
MSG_WIKI_PAGE_DIMENSION_INVALID = "知识维度「{dimension}」不合法"
MSG_WIKI_PAGE_STAGE_INVALID = "知识结构阶段「{stage}」不合法"
MSG_WIKI_PAGE_STATUS_INVALID = "知识条目状态「{status}」不合法"
MSG_WIKI_PAGE_ID_INVALID = "知识条目 ID 不能为空，且仅允许字母、数字、连字符与下划线"
MSG_WIKI_IMPORT_TASK_TYPE_INVALID = "导入任务类型「{taskType}」不合法"
MSG_WIKI_IMPORT_SOURCE_TYPE_INVALID = "导入来源类型「{sourceType}」不合法"

# --- M8：Agent 工具（wiki_search / wiki_read / rule_evaluate / coverage_status）---
MSG_WIKI_AGENT_PAGE_REF_NOT_FOUND = "没有找到与「{ref}」匹配的知识条目"
MSG_WIKI_AGENT_PAGE_REF_AMBIGUOUS = "「{ref}」匹配到 {count} 条知识，请指明具体条目"
MSG_WIKI_AGENT_RULE_NO_EXAMPLES = (
    "知识条目「{pageId}」的规则没有存 dry-run 样例，无法试跑 —— "
    "请先在条目上补充样例（input + expectedOutput.matched）"
)

# --- M2：导入任务 + LLM 调用层 ---
MSG_WIKI_LLM_MODEL_UNUSABLE = "模型「{modelName}」无可用凭据，无法调用"
MSG_WIKI_LLM_EMPTY_RESPONSE = "AI 返回内容为空，请稍后重试"
MSG_WIKI_LLM_PARSE_ERROR = "AI 返回格式无法解析，请稍后重试"
MSG_WIKI_IMPORT_NO_DRAFTS = "未解析出任何可导入的知识条目，请检查内容中的标题层级"
MSG_WIKI_IMPORT_MODEL_REQUIRED = "开启自动分类时必须指定处理模型（modelId）"
MSG_WIKI_IMPORT_ALL_FAILED = "全部条目导入失败，请检查草稿内容或 pageId 是否重复"
MSG_WIKI_IMPORT_ABORTED = "导入过程中发生未预期错误，任务已中止，请查看服务端日志"
MSG_WIKI_IMPORT_CLASSIFY_INCOMPLETE = (
    "{count} 条知识未能完成自动分类（已按未分类入库），可稍后批量重分类补做"
)

# 上传解析（M2 补充）：两条消息刻意分开，因为处置动作不同 ——
# 「格式不支持」换格式即可，「文件读不出内容」要换文件。合并成一句会让
# 用户拿着一个损坏的 PDF 反复换扩展名。
MSG_WIKI_IMPORT_FILE_TYPE_UNSUPPORTED = (
    "不支持的文件类型「{filename}」，请上传 PDF / Word(.docx) / PPT(.pptx) / "
    "Excel(.xlsx/.xls) / Markdown / 纯文本。"
    "老式 .doc / .ppt 请先另存为 .docx / .pptx。"
)
MSG_WIKI_IMPORT_FILE_PARSE_FAILED = (
    "文件解析失败，可能是文件已损坏或内容加密。请确认后重试（服务端日志有详细原因）"
)
MSG_WIKI_IMPORT_FILE_TOO_LARGE = (
    "文件过大（{size} MB），单次上传上限 {max} MB"
)
MSG_WIKI_IMPORT_SOURCE_STORE_FAILED = (
    "源文件留存失败，请稍后重试；若持续失败请联系管理员。"
)

# --- M3：学习闭环反馈 ---
MSG_WIKI_FEEDBACK_ACTION_INVALID = "反馈动作「{action}」不合法"
MSG_WIKI_FEEDBACK_ENTITY_TYPE_INVALID = "反馈目标类型「{entityType}」不合法"
MSG_WIKI_FEEDBACK_MECHANISM_INVALID = "反馈机制「{mechanism}」不合法"
MSG_WIKI_FEEDBACK_MODIFICATION_REQUIRED = "反馈动作 MODIFY 必须携带 userModification"
MSG_WIKI_FEEDBACK_MODIFICATION_UNEXPECTED = (
    "反馈动作 {action} 不应携带 userModification"
)

# --- M4：关系发现 ---
MSG_WIKI_RELATION_NOT_FOUND = "知识关系 id={relationId} 不存在"
MSG_WIKI_RELATION_REVIEW_ACTION_INVALID = "关系审核动作「{action}」不合法"
MSG_WIKI_RELATION_ALREADY_REVIEWED = (
    "知识关系 id={relationId} 已是「{action}」状态，无需重复审核"
)

# --- M5：冲突检测（机制 3）---
MSG_WIKI_CONFLICT_NOT_FOUND = "知识冲突 id={conflictId} 不存在"
MSG_WIKI_CONFLICT_ACTION_INVALID = "冲突处置动作「{action}」不合法"
MSG_WIKI_CONFLICT_ALREADY_RESOLVED = (
    "知识冲突 id={conflictId} 已处置（{action}），无需重复处置"
)

# --- M5：结构化建议（机制 4）---
MSG_WIKI_SUGGESTION_NOT_FOUND = "结构化建议 id={suggestionId} 不存在"
MSG_WIKI_SUGGESTION_ALREADY_RESOLVED = (
    "结构化建议 id={suggestionId} 已处置（{status}），无需重复处置"
)

# --- M6：可执行规则与渐进结构（机制 5）---
MSG_WIKI_RULE_NOT_FOUND = "知识条目「{pageId}」还没有可执行规则"
MSG_WIKI_WORKFLOW_NOT_FOUND = "知识条目「{pageId}」还没有结构化流程"
MSG_WIKI_RULE_CONDITIONS_REQUIRED = (
    "规则至少要有一个条件：无条件规则会命中全部记录，不能物化也不能求值"
)
MSG_WIKI_RULE_OPERATOR_UNSUPPORTED = (
    "规则算子「{operator}」系统不认识，无法判定（可用：>= <= > < = != IN、NOT IN）"
)
MSG_WIKI_RULE_VALUE_SHAPE_INVALID = (
    "算子 {operator} 的取值必须是非空数组：写成单值这条规则永远判不了，却看不出坏"
)
MSG_WIKI_RULE_EXAMPLE_INVALID = (
    "dry-run 样例 #{index} 形状不合法：需要 input（对象）与 expectedOutput.matched（布尔）"
)


# --- M7：覆盖度自感知（机制 6）---
MSG_WIKI_COVERAGE_DOMAIN_EMPTY = "业务域不能为空（空串会让这一格无从归类）"
MSG_WIKI_COVERAGE_DOMAIN_TOO_LONG = (
    "业务域「{domain}」超过 {maxLength} 字符，超出列宽会被数据库拒绝"
)
MSG_WIKI_COVERAGE_CLASS_NOT_FOUND = "本体类 id={classId} 不存在或已下线"
MSG_WIKI_COVERAGE_MAPPING_NOT_FOUND = (
    "本体类 id={classId} 没有标注业务域「{domain}」"
)
MSG_WIKI_COVERAGE_STATUS_INVALID = "覆盖度状态「{status}」不合法"

# --- 事实原子编辑（Task 10）---
MSG_WIKI_CLAIM_NOT_FOUND = "事实原子不存在：{claimId}"
MSG_WIKI_COMPILE_TASK_NOT_FOUND = "编译作业不存在：{taskId}"
MSG_WIKI_COMPILE_SCOPE_INVALID = "不支持的编译范围：{scope}"
MSG_WIKI_AUTHORITY_LEVEL_INVALID = "权威度等级非法，合法值：{levels}"
# v3.1 §4.13 治理：归属部门枚举（11 值，含 INDUSTRY_STANDARD/CROSS_DOMAIN 占位）
MSG_WIKI_AUTHORITY_DEPARTMENT_INVALID = "权威归属部门非法，合法值：{departments}"

# =============================================================================
# 图表（Chart）
# =============================================================================

# 兜底规则生成的 ECharts 默认标题（chart_service.py 规则分支）
MSG_CHART_TITLE_PIE = "数据分布"
MSG_CHART_TITLE_RESULT = "查询结果"


# =============================================================================
# KPI Catalog（Phase 4.1）
# =============================================================================

MSG_KPI_CATALOG_NOT_FOUND = "KPI Catalog id={id} 不存在"
MSG_KPI_CATALOG_CODE_NOT_FOUND = "KPI 编码「{code}」不存在"
MSG_KPI_CATALOG_DUPLICATE_CODE = "KPI 编码「{code}」已存在"
MSG_KPI_CATALOG_STATUS_NULL = "KPI status 不允许为 null（NOT NULL 约束）"
MSG_KPI_METRIC_STATUS_NULL = (
    "指标 status 不允许为 null（NOT NULL 列）；不修改状态请省略 status 字段"
)

# P5 状态流转矩阵：非法流转 409（detail=INVALID_STATUS_TRANSITION，details 带结构）
MSG_KPI_STATUS_TRANSITION_INVALID = (
    "KPI 状态不允许从 {src} 流转到 {dst}（当前状态允许的目标：{allowed}）"
)
MSG_METRIC_STATUS_TRANSITION_INVALID = (
    "指标状态不允许从 {src} 流转到 {dst}（当前状态允许的目标：{allowed}）"
)

# P5 工作流状态流转矩阵：非法流转 409（detail=INVALID_STATUS_TRANSITION）
# kind ∈ instance / step / command / approval
MSG_WORKFLOW_STATUS_TRANSITION_INVALID = (
    "{kind} 状态不允许从 {src} 流转到 {dst}（当前状态允许的目标：{allowed}）"
)

# P5 审批面提示
# ⚠️ **没有「你不是审批人」这条文案**：越权一律按「对你不可见」处理（404，
#    与「任务不存在」逐字相同 ⇒ 无存在性预言机）⇒ 对外不区分「不存在」与
#    「不是你的」。只有**自审批**（你确实是审批人，但不能批自己发起的）才
#    对外可见地报错 ⇒ 那不是存在性泄露（你本来就有权看到这条任务）。
MSG_WORKFLOW_APPROVAL_SELF_FORBIDDEN = "不能审批自己发起的审批（四眼原则），请由他人审批"
MSG_WORKFLOW_APPROVAL_ALREADY_DECIDED = "该审批任务已被决策过，不能重复审批"
MSG_WORKFLOW_APPROVAL_TIMEOUT = "该审批任务已超时，不能再审批"
MSG_WORKFLOW_APPROVAL_MATRIX_NOT_MATCHED = (
    "审批矩阵未覆盖该组合（主体类型 / 能力编码 / 风险等级），无法发起审批"
)
MSG_WORKFLOW_APPROVAL_MATRIX_UNAVAILABLE = (
    "审批矩阵条目 {matrixCode} 已不可用（定义体中查不到），无法决策"
)
MSG_WORKFLOW_APPROVAL_ROUND_EXISTS = "该实例已有审批轮次，不能叠加发起新的审批"
MSG_WORKFLOW_APPROVAL_RISK_LEVEL_NOT_DEFINED = (
    "工作流定义未声明风险级别（definition_json.riskLevel），无法发起审批"
)
MSG_WORKFLOW_APPROVAL_APPROVER_UNKNOWN = (
    "审批矩阵条目 {matrixCode} 的审批人 {approver} 在库中不存在（{kind}），"
    "无法发起审批（否则该任务谁也批不了）"
)
# P5 审批待办：要求**已校验**身份（stub 头可冒充任意 DB 账号 ⇒ 跨用户读必须验签）
MSG_WORKFLOW_APPROVAL_REAL_AUTH_REQUIRED = (
    "审批决策与待办列表要求真实登录身份"
    "（stub 身份可被任意客户端伪造，不可用于审批）"
)
MSG_WORKFLOW_DEFINITION_NOT_FOUND = (
    "工作流定义不存在（domain_code={domain_code}、capability_code={capability_code}、version={version}）"
)
MSG_WORKFLOW_DEFINITION_NOT_PUBLISHED = "工作流定义「{version}」尚未发布，不能提交实例"
# 版本不匹配：客户端指定了**非生效版本**（生效版本由服务端按域能力唯一确定）。
MSG_WORKFLOW_DEFINITION_VERSION_MISMATCH = (
    "工作流定义「{requestedVersion}」不是当前生效版本"
    "（当前生效版本：{publishedVersion}），不能提交实例"
)
# 多个生效版本 ⇒ 数据坏了 ⇒ 失败关闭（不猜）。
MSG_WORKFLOW_DEFINITION_AMBIGUOUS = (
    "工作流定义「{domainCode}/{capabilityCode}」存在多个生效版本（{versions}），"
    "无法判定（请修数据）"
)

# P5 取消：权限与终态
MSG_WORKFLOW_CANCEL_NOT_AUTHORIZED = "只有提交人或管理员可以取消该工作流实例"
# P5 取消：要求**已校验**身份（stub 头可冒充任意 DB 账号 ⇒ 治理写面必须验签）
MSG_WORKFLOW_CANCEL_REAL_AUTH_REQUIRED = (
    "取消工作流实例要求已校验的登录身份"
    "（请求头身份可被任意客户端伪造，不可用于治理写操作）"
)
MSG_WORKFLOW_CANCEL_NOT_ALLOWED = (
    "工作流实例已处于终态（{status}），不能再取消"
)
MSG_WORKFLOW_CANCEL_BUSY = (
    "工作流实例有命令正在执行（{commandIds}），外部写可能已经发生，"
    "此时取消会与在飞的写冲突，请等命令结束后再取消"
)

# P5 审批后推进失败：决策保留（事实），实例失败关闭（需人工介入）
MSG_WORKFLOW_DRIVE_FAILED = (
    "审批已生效，但工作流推进失败，实例已失败关闭（需人工介入重试）"
)

# KPI Catalog datasource 绑定（F2 写入流收尾 — 2026-10-18 spec §4.4）
# Reserved for 未来 Pydantic custom error 覆盖（当前 DTO 层 `Field(..., ge=1)` 直接抛 Pydantic 默认英文错误，service 层无引用）
MSG_KPI_DATASOURCE_REQUIRED = "KPI 必须绑定一个数据源（datasource_id 必填）"
MSG_KPI_DATASOURCE_NOT_FOUND = "KPI 绑定的数据源 id={id} 不存在"
MSG_KPI_DATASOURCE_INACTIVE = "KPI 绑定的数据源 id={id}（{name}）已停用"
MSG_DATASOURCE_HAS_KPI_BINDINGS = "数据源 id={id} 被 {count} 个 KPI 引用，无法删除"
MSG_KPI_BULK_BIND_TOO_MANY = "批量绑定最多 {limit} 行（实际 {actual} 行）"
MSG_KPI_BULK_BIND_ADMIN_REQUIRED = "批量绑定 KPI 数据源需要 admin 角色"
MSG_KPI_BULK_BIND_ALREADY_BOUND = (
    "KPI「{code}」已绑定数据源 id={id}，force=false 不覆盖"
)


# =============================================================================
# AI Feature Layer（Phase 4.3）
# =============================================================================

MSG_FEATURE_NOT_FOUND = "Feature id={id} 不存在"
MSG_FEATURE_DUPLICATE_NAME = "Feature 名称「{name}」已存在"
MSG_FEATURE_DATASOURCE_NOT_FOUND = "数据源 id={id} 不存在"
MSG_FEATURE_VALUE_EMPTY = "特征值 value 与 value_text 不能同时为空"
MSG_FEATURE_VALUE_NO_ENTITY_KEY = "特征值缺少 entity_key 列（calculation_logic 必须返回 entity_key 与 value/value_text）"
MSG_FEATURE_TOO_MANY_ROWS = "特征计算返回 {count} 行，超过上限 {limit}（请收紧 calculation_logic 过滤条件）"
MSG_FEATURE_VALUE_TEXT_TOO_LONG = "value_text 长度 {length} 超过上限 500"
MSG_FEATURE_ENTITY_KEY_TOO_LONG = "entity_key 长度 {length} 超过上限 100"
MSG_FEATURE_EXECUTE_FAILED = "特征计算执行失败（数据源 id={id}）：{detail}"

# Feature 在线查询（Phase 4.4）
MSG_FEATURE_NOT_FOUND_BY_NAME = "Feature「{name}」不存在"
MSG_FEATURE_NAME_INVALID = "Feature 名「{name}」不合法（须大写字母开头 + 大写/数字/下划线）"
MSG_FEATURE_ENTITY_KEYS_TOO_MANY = "entity_keys 数量超上限 {limit}"

# Chat 特征回流（Phase 4.4）
MSG_CHAT_FEATURE_ANSWER_LINE = "{entity_key} 的 {feature_name}（{alias}）为 {value}{unit}"
MSG_CHAT_FEATURE_ANSWER_FOOTER = "（特征值有效期 {valid_at}，计算时间 {computed_at}；来源：预计算特征）"
MSG_CHAT_FEATURE_EMPTY = "特征 {feature_name} 当前没有已计算的特征值，请先触发计算"


# =============================================================================
# Governance Hardening（Phase 4.5，遗留 #68）
# =============================================================================

MSG_GOVERNANCE_PERMISSION_DENIED = (
    "无权修改 KPI「{kpi_code}」（owner={owner}，当前用户部门={user_departments}）；"
    "仅 owner 部门或 admin 角色可改"
)
MSG_GOVERNANCE_KPI_NOT_FOUND = "KPI Catalog id={id} 不存在"

# =============================================================================
# Document Catalog（Phase 5.1）
# =============================================================================

MSG_DOCUMENT_NOT_FOUND = "文档 id={id} 不存在"
MSG_DOCUMENT_DUPLICATE = "文档编号「{document_id}」已存在"
# content_hash 唯一索引（uq_document_catalog_content_hash）冲突：同一份文件已入库。
# 与 MSG_DOCUMENT_DUPLICATE 刻意分开 —— 后者是「编号重复」，前者是「内容重复」，
# 处置动作不同（前者换编号，后者换文件 / 别再传同一份）。
MSG_DOCUMENT_CONTENT_DUPLICATE = (
    "文档内容重复：content_hash 命中唯一索引 uq_document_catalog_content_hash，"
    "同一文件已入库，请勿重复上传"
)
MSG_DOCUMENT_CONTENT_EXISTS = (
    "文档内容重复：该文件已作为文档「{document_id}」入库"
    "（唯一索引 uq_document_catalog_content_hash），请勿重复上传同一文件"
)
MSG_DOCUMENT_REL_NOT_FOUND = "文档关联 id={id} 不存在"
MSG_DOCUMENT_REL_EXISTS = (
    "文档「{documentId}」与实体 {entityType}/{entityKey} 的关联已存在"
)
# 关联有效期窗口（0225 写入口）：终点必须**晚于**起点（与 DB CHECK
# ck_doc_rel_valid_range 同口径）⇒ 应用层先拦 ⇒ 422 而不是 500。
MSG_DOCUMENT_REL_VALID_RANGE = "关联有效期窗口不合法：终点必须晚于起点"
MSG_DOCUMENT_SOURCE_STORE_FAILED = (
    "源文件留存失败，请稍后重试；若持续失败请联系管理员。"
)

# =============================================================================
# Phase 6.3 feat-graph-traversal-api：知识图谱多跳推理
# =============================================================================

MSG_GRAPH_TRAVERSAL_UNAVAILABLE = (
    "知识图谱服务暂时不可用，无法执行多跳推理。请稍后重试，"
    "或改用数据查询问法（如「供应商 X 的订单数」）。"
)

# =============================================================================
# Phase 4.4 feat-business-object-registry：业务对象注册表
# =============================================================================

MSG_BUSINESS_OBJECT_NOT_FOUND = "业务对象「{code}」不存在"
MSG_BUSINESS_OBJECT_CODE_EXISTS = "业务对象代码「{code}」已存在"
# 规则②（迁移 0133）：一个本体类只能挂一个业务对象 ⇒ 撞 uq_business_object_header_class。
# ⚠️ 该冲突此前被 IntegrityError 的统一 catch 报成「代码已存在」⇒ 用户新建**任意**代码
# 都被告知「已存在」（本次线上反馈）。此处给出真实原因。
MSG_BUSINESS_OBJECT_HEADER_CLASS_OCCUPIED = (
    "本体类 id={header_class_id} 已被业务对象「{owner_code}」占用"
    "（一个本体类只能挂一个业务对象；请换一个本体类，或不填头表类）"
)
MSG_BUSINESS_OBJECT_DOMAIN_NOT_FOUND = "主数据域「{domain}」不存在"
MSG_BUSINESS_OBJECT_HEADER_CLASS_NOT_FOUND = "本体类 id={header_class_id} 不存在"
MSG_BUSINESS_OBJECT_GRAPH_LABEL_MISMATCH = (
    "业务对象「{code}」的 graph_label 与本体类 class_name 不一致"
)
MSG_BUSINESS_OBJECT_IN_USE = "业务对象「{code}」正被以下表引用，无法删除：{tables}"
MSG_BUSINESS_OBJECT_ACCESS_DENIED = "无权访问该业务对象"
# D02 · V1.4（维护侧）：写入口的拒绝文案。
# 刻意**不**带对象 code / 名称 / 域 ⇒ 403 响应不回传受限元数据（防枚举侧信道），
# 与读侧 MSG_BUSINESS_OBJECT_ACCESS_DENIED 同口径。
MSG_BUSINESS_OBJECT_MAINTAIN_DENIED = "无权维护该业务对象"

# =============================================================================
# feat-data-domain-layer（方案 1）：数据域基础数据 + 业务对象域绑定
# =============================================================================

MSG_DATA_DOMAIN_NOT_FOUND = "数据域「{code}」不存在"
MSG_DATA_DOMAIN_CODE_EXISTS = "数据域代码「{code}」已存在"
MSG_DATA_DOMAIN_IN_USE = "数据域「{code}」正被以下位置引用，无法删除：{refs}"
MSG_DATA_DOMAIN_ORG_NOT_FOUND = "管理组织 id={org_id} 不存在"
MSG_BUSINESS_OBJECT_DOMAIN_CONFLICT = (
    "业务对象「{code}」的附域「{domain}」与主域重复，附域不能等于主域"
)

# =============================================================================
# feat-semantic-release P1b：语义发布 Registry
# =============================================================================

MSG_SEMANTIC_RELEASE_NOT_FOUND = "语义发布 {releaseId} 不存在"
MSG_SEMANTIC_RELEASE_ID_INVALID = "语义发布 id 必须为 1~{max} 的整数（收到 {releaseId}）"
MSG_SEMANTIC_RELEASE_LIMIT_RANGE = "分页参数 limit 必须在 {min}~{max} 之间（收到 {value}）"
MSG_SEMANTIC_RELEASE_OFFSET_RANGE = "分页参数 offset 必须在 {min}~{max} 之间（收到 {value}）"
MSG_SEMANTIC_RELEASE_DOMAIN_INVALID = "数据域编码「{code}」非法（须为 1~{max} 个字符的字符串）"
MSG_SEMANTIC_RELEASE_STATUS_INVALID = "发布状态「{status}」非法，可选值：{allowed}"
MSG_SEMANTIC_RELEASE_SCOPE_CONFLICT = "globalOnly=true 与 domainCode 不能同时指定"

# feat-semantic-release P1b / D10：写路径（状态机 + 发布闸门）
MSG_SEMANTIC_RELEASE_VERSION_INVALID = (
    "发布版本号必须为 1~{max} 个字符的非空字符串（收到 {version!r}）"
)
MSG_SEMANTIC_RELEASE_VERSION_CONFLICT = "发布版本号「{version}」已存在（同一作用域内版本号唯一）"
MSG_SEMANTIC_RELEASE_DOMAIN_NOT_FOUND = "数据域「{code}」不存在，不能按该域发布"
MSG_SEMANTIC_RELEASE_MANIFEST_TOO_LARGE = (
    "语义快照体量 {size} 字节超过上限 {max} 字节，拒绝落库"
)
MSG_SEMANTIC_RELEASE_TRANSITION_INVALID = (
    "语义发布 {releaseId} 当前状态为 {current}，不允许转换为 {target}"
)
MSG_SEMANTIC_RELEASE_GATE_BLOCKED = "语义发布 {releaseId} 未通过发布闸门（{count} 项阻断）：{detail}"
MSG_SEMANTIC_RELEASE_ACTIVE_CONFLICT = (
    "同一作用域已存在激活发布（并发激活冲突），请重试（releaseId={releaseId}）"
)
MSG_SEMANTIC_RELEASE_GATE_NO_SOURCE = "指标 {metric} 没有任何源类引用（sources 为空）"
MSG_SEMANTIC_RELEASE_GATE_NO_LANDING = "指标 {metric} 的{part}度量没有落点类（className 为空）"
MSG_SEMANTIC_RELEASE_ACTOR_INVALID = "操作人标识必须为 1~{max} 个字符的非空字符串"
MSG_SEMANTIC_RELEASE_DEPARTMENTS_TOO_LONG = "操作人部门信息超过 {max} 个字符，拒绝写入审计"
MSG_SEMANTIC_RELEASE_CHECKS_TRUNCATED = (
    "发布校验项共 {total} 条，超过上限 {max} 条 ⇒ 结论被截断（报告不完整，不得据此放行）"
)
MSG_SEMANTIC_RELEASE_CHECK_CONSTRAINT = (
    "发布校验结论表写入被约束拒绝（{constraint}）"
)
# M1-1.3 批次 B / D-11：回滚（副本式）
MSG_SEMANTIC_RELEASE_ROLLBACK_SOURCE_INVALID = (
    "语义发布 {releaseId} 当前状态为 {current}，不能作为回滚来源（草稿尚未发布过）"
)
MSG_SEMANTIC_RELEASE_ROLLBACK_SCHEMA_MISMATCH = (
    "语义发布 {releaseId} 的 manifest 版本为 {source}，当前为 {current}"
    " ⇒ 跨版本回滚会让读路径拿到旧契约的快照，拒绝"
)
MSG_SEMANTIC_RELEASE_ROLLBACK_NOT_SLICE = (
    "语义发布 {releaseId} 的正文不是该域的有效切片（重切结果与已存正文不一致）"
    " ⇒ 回滚源不合法，拒绝"
)
MSG_SEMANTIC_RELEASE_NOTE_TOO_LONG = "发布备注超过 {max} 个字符，拒绝写入"

# =============================================================================
# 数据质量规则自动生成（dq-rule-auto-generation Task 4）
# =============================================================================

MSG_DQ_GEN_CLASS_NOT_FOUND = "本体类 id={id} 不存在"
MSG_DQ_GEN_DATASOURCE_NOT_FOUND = "数据源 id={id} 不存在"
MSG_DQ_GEN_RULE_CREATED = "数据质量规则「{rule_code}」已自动生成"
MSG_DQ_GEN_RULE_SKIPPED_DUPLICATE = "规则「{rule_code}」已存在，已跳过"

# =============================================================================
# 文档问答（Phase 5.6）
# =============================================================================

MSG_SESSION_NOT_OWNED = "会话不存在或不属于当前用户"

# P0-09 T03：公共示例副本只读。写入/删除/续问必须先复制为个人副本
# （POST /api/v1/sessions/{sessionId}/fork）—— 否则任何登录用户都能往公共
# 材料里写内容、甚至删掉它。
MSG_PUBLIC_EXAMPLE_READ_ONLY = "公共示例为只读副本，请先复制为个人会话再继续"

# 无主会话：管理员可读的唯一依据是「写入访问审计」。审计不可用时 fail-closed。
MSG_SESSION_AUDIT_UNAVAILABLE = "会话访问审计暂不可用，请稍后重试"

# 复制会话：源会话没有任何消息（不存在 / 已删除 / 只有台账行）⇒ 无可复制内容。
MSG_SESSION_FORK_SOURCE_EMPTY = "会话不存在或没有可复制的内容"

# D06（V1.3）：管理员的治理通道**只读**。往他人 / 无主会话写内容会让归属变成
# 「混合所有者」⇒ 冲突态下原属主自己也读不到自己的会话（被治理操作锁死），
# 无主会话还会永久失去回填 / 认领路径 ⇒ 写入一律拒绝（读取仍放行 + 审计留痕）。
MSG_SESSION_ADMIN_WRITE_FORBIDDEN = "治理访问仅限只读，管理员不得向他人或无主会话写入内容"

# v3.1 R2（security H2）：/evidences 归属守卫。detail 不回显归属者（403 侧信道）。
MSG_EVIDENCE_SESSION_NOT_OWNED = "无权访问该会话的证据记录"

# 注：`MSG_HYPOTHESIS_SESSION_NOT_OWNED`（"无权访问该会话的分析假设"）已删除 ——
# 守卫从 chat.py 的私有副本提升为 api/v1/session_guard.py 后服务 6 个端点，
# 该文案在一半端点上描述错对象；现统一用上面的 MSG_SESSION_NOT_OWNED
# （见 changes/2026-09-30-chat-session-restore/summary.md §4）。

# =============================================================================
# 数据质量评估报告（feat-dq-evaluation-report）
# =============================================================================

MSG_DQ_EVAL_REPORT_NOT_FOUND = "评估报告 id={id} 不存在"
MSG_DQ_EVAL_REPORT_NAME_EXISTS = "评估报告名称「{name}」已存在"
MSG_DQ_EVAL_REPORT_CLASS_NOT_FOUND = "本体类 id={id} 不存在"
MSG_DQ_EVAL_REPORT_RULE_NOT_FOUND = "数据质量规则 id={id} 不存在"
MSG_DQ_EVAL_REPORT_NAME_TOO_LONG = "评估报告名称长度不能超过 {max} 字符"

# =============================================================================
# 流式断连兜底（H4）
# =============================================================================

# 断连时一个字都还没下发给用户：落库的 assistant 行内容用显式占位，不用空串
# （空内容行在历史面板上无从解释，也让「为什么这轮没有回答」无处可查）
MSG_STREAM_INTERRUPTED_EMPTY = "（本轮回答被中断，未产出回答文本）"

# =============================================================================
# M4 Report 模板（A8）
# =============================================================================

MSG_REPORT_TEMPLATE_NOT_FOUND = "报告模板不存在: {code}"
MSG_REPORT_NOT_FOUND = "报告不存在"
MSG_REPORT_PARAMS_INVALID = "报告参数校验失败: {detail}"
MSG_REPORT_STRUCTURE_INVALID = "报告模板结构非法: {detail}"
MSG_REPORT_PLACEHOLDER_INVALID = (
    "非法占位符（仅支持整串 {{params.xxx}} 且键必须在参数 schema 内）: {detail}"
)
MSG_REPORT_SECTION_LIMIT = "报告数据绑定数超过上限 {limit}"
MSG_REPORT_STATUS_INVALID = "非法报告状态过滤值: {value}"
MSG_REPORT_ALREADY_REVIEWED = "报告已审批，不能重复审批"


# =============================================================================
# Chat 模块用户可见文案
# =============================================================================

# 计划 target=无法回答（问题超出本体可回答范围）时的固定友好回答前缀。
# 不调用回答 LLM：模型已判定无数据可查，避免空计划诱导编造 SQL 并掩盖真实原因。
MSG_CHAT_UNANSWERABLE_NO_DATA = (
    "抱歉，当前系统中没有与您的问题相关的业务数据，无法回答该问题。"
)
# 向量召回降级时：Milvus 无命中 / 检索异常，指向量同步缺失。
MSG_CHAT_UNANSWERABLE_MISSING_VECTOR = (
    "抱歉，向量检索未返回相关本体类，可能尚未同步向量数据。"
    "请在「本体管理→向量同步」中同步向量数据后再试。"
)
# 锚定救援降级时（mode=rescue）：向量命中的类本地不可用，改由关键词锚定
# 选表，但仍未生成出可执行 SQL ⇒ 如实说明「已按关键词锚定选表但查询未成功」，
# 不复用 MISSING_VECTOR 文案（那是「向量无命中」，与本场景根因不同）。
MSG_CHAT_UNANSWERABLE_ANCHOR_RESCUE = (
    "抱歉，本次按关键词锚定选取了数据表，但未能生成可执行的查询。"
    "可能是相关数据表尚未同步向量数据或本体定义不完整，请稍后重试。"
)

# 多步失败隔离（C3）：步骤级错误文案前缀。两类分开，便于日志与前端区分
# 「根本没生成出 SQL」与「生成了但执行失败（含回灌重试）」。
MSG_CHAT_STEP_GEN_FAILED_PREFIX = "该步骤查询生成失败："
MSG_CHAT_STEP_EXEC_FAILED_PREFIX = "该步骤执行失败："
# 软失败（LLM 判定无有效查询计划）：非硬异常，纯步骤级隔离
MSG_CHAT_STEP_UNANSWERABLE = "无法回答（LLM 判定无有效查询计划）"
# 汇总步骤被跳过（前置数据步骤全失败）：非失败、非成功，如实说「未执行」
MSG_CHAT_STEP_AGGREGATION_SKIPPED = "未执行（前置数据步骤全部失败）"


# ── KPI 指标技术形态对账（P1）────────────────────────────────────────
# 对账 entity_type：与 kpi_metric_audit.RECONCILE_ENTITY_TYPE 一致。
MSG_KPI_RECONCILE_ENTITY_TYPE = "kpi_metric_reconcile"
# 对账结果一行摘要（前端「技术形态挂靠」列显示）
MSG_KPI_RECONCILE_VERDICT = "对账结果：{verdict}"
# 单条 finding 的可读文本
MSG_KPI_RECONCILE_FINDING = "[{layer}] {detail}"
# finding 无 detail 时的兜底（不臆测成因）
MSG_KPI_RECONCILE_FINDING_NO_DETAIL = "未记录具体对账明细"
# 对账层英文常量 → 中文层名（英文常量同时用于审计落库，此处只做展示映射；
# 未收录的层值原样展示，不静默丢层次信息）
# 用 MappingProxyType 封成只读映射：这是模块级共享常量，可变 dict 会被外部就地改写
# （违反「不可变数据」约束），且改写后 409 正文会静默变成错层名。
MSG_KPI_RECONCILE_LAYER_NAMES: Mapping[str, str] = MappingProxyType(
    {
        "technique_internal": "技术层",
        "governance": "治理层",
        "executable": "可执行层",
    }
)

# ── KPI 发布闸门（P1）────────────────────────────────────────────────
MSG_KPI_GATE_MISSING_METRIC = "未挂靠本体指标（metric_id 为空）"
MSG_KPI_GATE_METRIC_NOT_FOUND = "挂靠的本体指标不存在（metric_id 悬空）"
MSG_KPI_GATE_METRIC_NOT_PUBLISHED = "本体指标未发布（status != PUBLISHED）"
MSG_KPI_GATE_NO_EXECUTION_SOURCE = "本体指标无可执行口径（execution_source 为空或 NONE）"
MSG_KPI_GATE_RECONCILE_PASS = "口径对账通过"
MSG_KPI_GATE_RECONCILE_MISMATCH = "口径对账不通过（mismatch）：{detail}"
MSG_KPI_GATE_RECONCILE_UNKNOWN = "口径对账未完成（unknown）：{detail}"
MSG_KPI_GATE_NO_DATASOURCE = "未绑定业务数据源（datasource_id 为空）"
MSG_KPI_GATE_METRIC_NO_NUMERATOR = "未配置分子度量（numerator_measure 为空）"
MSG_KPI_GATE_METRIC_NO_DENOMINATOR = "指标未配置分母度量（denominator_measure 为空）"
MSG_KPI_GATE_METRIC_NO_AGGREGATION_ORDER = "比率型指标未配置合法聚合阶（aggregation_order）"
MSG_KPI_GATE_BLOCKED = "发布闸门未通过：{items}"
# 本体指标方向（结构化齐全 / 技术形态未降级 / 关联 KPI 无 mismatch）
MSG_KPI_GATE_METRIC_NO_TYPE = "本体指标未配置指标类型（metric_type 为空）"
MSG_KPI_GATE_METRIC_NO_GRAIN = "本体指标未配置结构化粒度键（grain_keys 为空）"
MSG_KPI_GATE_METRIC_DEGRADED = "本体指标技术形态降级（结构化口径与可执行 SQL 列引用不一致）"
MSG_KPI_GATE_METRIC_LINKED_MISMATCH = "关联 KPI 口径对账不通过：{items}"

# --- 字段治理提示（2026-11-01，chat 输出中文化） -------------------------------
#: 治理提示的**章节标题**（2026-12-10 用户需求）：以 markdown 三级标题渲染，
#: 对话端成节、PDF 导出走 H3、研究报告存档同构 —— 不再是裸文本行。
MSG_FIELD_HINT_TITLE = "治理优化"
MSG_FIELD_HINT_HEADING = "### 治理优化"
MSG_FIELD_HINT_MISSING_LABEL = "以下字段缺少中文含义，请在「本体 → 属性管理」补充别名：{fields}"
MSG_FIELD_HINT_MISSING_UNIT = "以下数值字段未定义单位，请在本体属性中补充「单位」：{fields}"
MSG_FIELD_HINT_TRUNCATED = " 等 {count} 个"
# --- P4a 时间参数化：治理校验（占位符 ⇔ time_column） ------------------------
MSG_METRIC_TIME_SCOPE_PLACEHOLDER_REQUIRES_COLUMN = (
    "指标 formula 声明了时间占位符（time_scope）时必须同时配置 time_column（时间列）"
)

# --- I3-a 采购 Copilot 统一对话入口（设计稿 §8.4） ---------------------------
MSG_COPILOT_NOT_PROCUREMENT_AGENT = (
    "Copilot 只接受采购域 Agent（`PROCUREMENT_` 前缀），收到 {code}"
)
MSG_COPILOT_STREAM_TIMEOUT = (
    "本次流式转发的等待时间已到；运行仍在后台继续，可用轨迹地址继续跟进"
)
# --- I3 多轮 Copilot 会话 -----------------------------------------------------
MSG_COPILOT_CONVERSATION_NOT_FOUND = "会话不存在或无权访问"
MSG_COPILOT_CONVERSATION_AGENT_MISMATCH = (
    "会话绑定的场景 Agent 是 {current}，与本次请求的 {requested} 不一致；"
    "换场景请开新会话"
)
MSG_COPILOT_CONVERSATION_TOO_MANY_TURNS = (
    "本会话已达到 {limit} 轮上限，请开一个新会话继续"
)

# --- 文档源文件（原文阅览）——三档错误语义，处置动作不同 -----------------------
MSG_DOCUMENT_SOURCE_NOT_FOUND = "文档 {id} 没有可阅览的源文件（未上传或已被清理）"
MSG_DOCUMENT_SOURCE_UNAVAILABLE = "源文件存储暂时不可用，请稍后重试"
#: 按 ``versionId`` 取源件时的 404：**不区分**「版本不存在」与「版本属于他人」
#: （跨文档 versionId 一律查不到）⇒ 文案不得泄露他人版本的存在性。
MSG_DOCUMENT_SOURCE_VERSION_NOT_FOUND = (
    "文档 {id} 没有该版本的源文件（版本不存在、不属于该文档或已被清理）"
)

# --- 文档向量化（把已入库文档灌进 document_embeddings）------------------------
MSG_DOCUMENT_VECTORIZE_FORBIDDEN = (
    "只有文档归属部门的成员或管理员可以执行向量化（该操作会消耗模型额度）"
)
#: 文档删除授权（B6 / V37）：删除会不可逆清理元数据、向量、图谱与解析产物 ⇒
#: 路由层 requireAdmin + 服务层兜底（直调 service 无身份/非 admin 同样拒绝）。
MSG_DOCUMENT_DELETE_FORBIDDEN = (
    "只有管理员可以删除文档（该操作会清理元数据、向量与图谱索引）"
)
MSG_DOCUMENT_VECTORIZE_NO_SOURCE = "该文档没有源文件，无法向量化（请重新上传）"

# --- 文档关联（0164：目标可以是业务对象或知识对象）----------------------------
MSG_DOCUMENT_REL_INVALID_TARGET = (
    "关联目标不合法：实体类型必须是业务对象码，或本体类/指标/属性"
    "（ONTOLOGY_CLASS / ONTOLOGY_METRIC / ONTOLOGY_PROPERTY）"
)


# ONT-02 业务能力：指标挂载（显式关联到业务对象）
MSG_OBJECT_WORKBENCH_KPI_NOT_FOUND = "业务指标不存在（id={ids}）"
MSG_OBJECT_WORKBENCH_KPI_NOT_LINKED = "业务指标 id={kpiId} 未关联到业务对象「{code}」"

# --- ONT-03 本体治理与发布影响（V1.4 T04/T05）--------------------------------
# 基线漂移：候选绑定的审批基线已不是当前生效发布 ⇒ 原批准不再适用。
MSG_SEMANTIC_RELEASE_BASELINE_DRIFTED = (
    "语义发布 {releaseId} 的审批基线已漂移（批准基线={expected}，当前生效={current}）"
    "⇒ 原批准不再适用，须重新评审后再发布"
)
# 影响面未知 / 不完整 / 被截断 ⇒ 服务端拒绝激活（fail-closed）。
MSG_SEMANTIC_RELEASE_IMPACT_BLOCKED = (
    "语义发布 {releaseId} 的影响面核验未通过（状态={state}）：{detail}"
    "⇒ 影响未知或不完整时不得激活"
)


# --- V1.5 INT-02 草稿隔离 / 关系有效期区间 / 发布恢复 -------------------------
# 草稿已存在 ⇒ 旧写入口不得绕行（直写生效数据）。
MSG_DRAFT_BLOCKS_DIRECT_WRITE = (
    "目标 {kind} #{targetId} 存在未发布的草稿（draftKey={draftKey}）"
    "⇒ 旧写入口不得绕行，请先发布该草稿或驳回它"
)
# 草稿项审批后被改动 ⇒ 旧批准失效（候选摘要不再匹配）。
MSG_DRAFT_APPROVAL_STALE = (
    "草稿 {draftKey} 的第 {itemOrder} 项在批准后被改动"
    "⇒ 旧批准已失效，须重新确认后再发布"
)
# 生效行在草稿打开后被改动 ⇒ 草稿陈旧（并发控制）。
MSG_DRAFT_BASE_STALE = (
    "草稿 {draftKey} 的第 {itemOrder} 项对应的生效数据已被改动"
    "⇒ 草稿已陈旧，请重新基于当前生效版本编辑"
)
# 草稿发布基线漂移。
MSG_DRAFT_BASELINE_DRIFTED = (
    "草稿 {draftKey} 指向的发布基线已漂移（基线={expected}，当前生效={current}）"
    "⇒ 旧批准不再适用，须重新评审后再发布"
)
# 草稿状态机不允许当前动作。
MSG_DRAFT_STATUS_INVALID = "草稿 {draftKey} 当前状态 {status}，不允许 {action}"
# 草稿发布被并发占用。
MSG_DRAFT_PUBLISH_BUSY = "草稿 {draftKey} 正在发布中，请稍后重试"
# 已发布的草稿批次不得撤销（禁止删除历史版本）。
MSG_DRAFT_ALREADY_PUBLISHED = (
    "草稿 {draftKey} 已发布（release={releaseId}）⇒ 禁止撤销或删除历史版本；"
    "如需回到旧内容请走发布回退"
)
# 草稿批次已被撤销（旧写入口/审批/发布不得复用）。
MSG_DRAFT_REVOKED = (
    "草稿 {draftKey} 已撤销（REVOKED）⇒ 不可 {action}，请重新建立草稿"
)
# 关联有效期区间冲突（同一关系的区间不得重叠）。
MSG_DOCUMENT_REL_VALIDITY_OVERLAP = (
    "关联 {documentId}/{entityType}/{entityKey} 的有效期区间与既有区间"
    "（{existingFrom} ~ {existingTo}）冲突（新增 {newFrom} ~ {newTo}）"
    "⇒ 同一关系的冲突区间拒绝"
)
