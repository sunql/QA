"""应用配置 - 基于 Pydantic Settings 从环境变量加载。

遵循不可变原则：Settings 实例创建后不应被修改。所有配置为只读字段。
"""

from __future__ import annotations

import os
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.domain.error_messages import MSG_RATE_LIMIT_REQUESTS_INVALID


class ProductionConfigError(RuntimeError):
    """生产环境配置校验失败 — 启动必须终止。"""


def validateProduction() -> None:
    """生产环境启动门禁：校验关键安全配置，缺失或错误则 fail-fast。

    仅在 APP_ENV=production 时生效；development/test 环境直接返回。
    """
    env = os.getenv("APP_ENV", "development")
    if env != "production":
        return
    errors = []
    if os.getenv("AUTH_MODE") != "real":
        errors.append("AUTH_MODE must be 'real' in production")
    if os.getenv("AUTH_STUB_ENABLED", "false").lower() == "true":
        errors.append("AUTH_STUB_ENABLED must be false in production")
    jwt = os.getenv("JWT_SECRET", "")
    if jwt in ("", "dev-secret-change-me", "change-me-in-production"):
        errors.append("JWT_SECRET must be set to a non-default value")
    if not os.getenv("FERNET_KEY"):
        errors.append("FERNET_KEY must be set in production")
    if errors:
        raise ProductionConfigError("; ".join(errors))


class Settings(BaseSettings):
    """全局配置，从环境变量 / .env 加载。"""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ===== 运行环境 =====
    appEnv: str = Field(default="development", alias="APP_ENV")
    logLevel: str = Field(default="INFO", alias="LOG_LEVEL")

    # ===== PostgreSQL 元数据库 =====
    databaseUrl: str = Field(
        default="postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5432/qa_metadata",
        alias="DATABASE_URL",
    )

    # ===== Neo4j 本体图 =====
    neo4jUri: str = Field(default="bolt://localhost:7687", alias="NEO4J_URI")
    neo4jUser: str = Field(default="neo4j", alias="NEO4J_USER")
    neo4jPassword: str = Field(default="qa_neo4j_dev_2026", alias="NEO4J_PASSWORD")
    # 「按发布读图」开关（P3b D25）：设成某次语义发布的 id ⇒ 本体读路由到
    # 那一版的图谱镜像（Release* label）；不设（默认）/0 ⇒ 主图（与现状一致）。
    # 一键回退 = 拿掉这个环境变量。切换前置条件：先跑 verify_graph_mirror 且退出码 0。
    semanticGraphReleaseId: int | None = Field(
        default=None, alias="SEMANTIC_GRAPH_RELEASE_ID"
    )

    # ===== Milvus 向量库 =====
    milvusUri: str = Field(default="http://localhost:19530", alias="MILVUS_URI")
    milvusCollection: str = Field(default="ontology_embeddings", alias="MILVUS_COLLECTION")
    # Milvus database（逻辑库）名；空 = 默认库 "default"。
    # 用途：测试套件把它指向独立测试库（qa_test），让 drop/重建只作用于测试数据。
    # 此前 integration 的 milvusCleanClient 夹具 drop 的是**默认库里的生产本体集合**，
    # 一次裸 pytest 就把线上向量删空（2026-09-30 事故）。
    milvusDbName: str = Field(default="", alias="MILVUS_DB_NAME")
    # 批 3b 检索切换开关：文档语义检索的向量底座版本（用户裁决：开关直切）。
    # "v1"（默认）= 现状 document_embeddings 集合，检索行为逐字节不变（红线）；
    # "v2" = 版本化底座 document_embeddings_v2 + catalog.published_index_run_id
    #        批次过滤（命中后按指针过滤，指针 NULL ⇒ fail-closed 丢弃——存量
    #        目录在回填+发布链跑过之前 v2 检索不返回）。运维切换时机按
    #        「全量回填 + 发布链覆盖率」决定；一键回退 = 改回 "v1"。
    documentVectorCollection: str = Field(
        default="v1", alias="DOCUMENT_VECTOR_COLLECTION"
    )
    # wiki 知识条目向量同步总开关（feat-wiki-semantic-search）：关闭后写路径
    # 跳过向量 upsert/delete，语义检索仍可用（针对已回填的向量）。测试环境
    # 与无 embedding provider 的部署可设 false，避免每次 CRUD 等待超时。
    wikiVectorSyncEnabled: bool = Field(default=True, alias="WIKI_VECTOR_SYNC_ENABLED")
    # B03-MV：Wiki 批量删除合并 Milvus delete/flush（独立灰度开关，默认关闭）。
    # 总开关 wikiVectorSyncEnabled 优先：总开关关闭时零向量操作；子开关关闭时
    # deletePages 保持原逐页 delete+flush 路径不变。
    wikiBatchVectorDeleteEnabled: bool = Field(
        default=False, alias="WIKI_BATCH_VECTOR_DELETE_ENABLED"
    )

    # ===== 文档管线（批 0：上传异步化底座）=====
    # 文档上传异步处理总开关（默认关）：关闭时上传走既有同步解析入库链路；
    # 开启后上传仅落库并投递异步任务（意图幂等 + 租约）。灰度放量用。
    documentAsyncEnabled: bool = Field(default=False, alias="DOCUMENT_ASYNC_ENABLED")
    # 文档处理 Worker 空队列轮询间隔（秒）；有任务时连续处理、不等。
    documentWorkerPollSeconds: int = Field(
        default=5, alias="DOCUMENT_WORKER_POLL_SECONDS"
    )

    # ===== 文档管线（批 2b-i：PDF 引擎 sidecar）=====
    #
    # ⚠️ **生效范围 = 异步 Worker 管线**（`DOCUMENT_ASYNC_ENABLED=true`）。
    #    这几个键**只**被 `document_worker` 的逐页路由路径读取：
    #    `POST /upload` → `RagService.ingestDocument` → 现状同步 `parse_document`
    #    **完全不经过** sidecar（`rag_service` / `document_vectorize_service`
    #    两条摄入路径都直接调 `parse_document`，不读 `PARSE_ENGINE_*`）。
    #    ⇒ **只设 `PARSE_ENGINE_URL` 而不开 `DOCUMENT_ASYNC_ENABLED`，
    #      什么都不会变**（开关是空转的）。要真正路由到引擎，必须两个一起开：
    #      `DOCUMENT_ASYNC_ENABLED=true` **且** `PARSE_ENGINE_URL=<sidecar>`。
    #
    # sidecar HTTP 基地址（如 http://parse-engine:8100）。默认空 = 关闭逐页
    # 路由、行为与现状逐字节一致 ⇒ 部署即灰度：先传镜像，再改这两个开关。
    parseEngineUrl: str = Field(default="", alias="PARSE_ENGINE_URL")
    # 路由指向的候选引擎：docling | paddle。2026-11-30 对决（Task 5）胜者为
    # PaddleOCR（hit@3 持平、CER 更低）⇒ 默认指向胜者；**对决胜者待签核**
    # （终审 F5：结论为「pending sign-off」，五项前置条件未全部满足，
    #  见 Harness/wiki/document-pipeline.md 的「对决结果」小节）。
    # URL 默认空，故默认值不改变现状行为（灰度开关仍由 PARSE_ENGINE_URL 控制，
    # 且它只在异步 Worker 管线上生效 —— 见上）。
    parseEngineName: str = Field(default="paddle", alias="PARSE_ENGINE_NAME")
    # 预算三件套 + DPI：sidecar 与 worker 各执行一层（两层不合并）。
    # 单页 OCR 超时（秒）：该页标 failed，其余页照常。
    parsePageTimeoutS: int = Field(default=20, alias="PARSE_PAGE_TIMEOUT_S")
    # 整档总时长（秒）：已完成页照常返回，未完成页标 failed。
    parseDocTimeoutS: int = Field(default=600, alias="PARSE_DOC_TIMEOUT_S")
    # 页数上限：超限截断并明确标记（不冒充完整）。
    parseMaxPages: int = Field(default=400, alias="PARSE_MAX_PAGES")
    # 栅格化/引擎输入 DPI；对决时 150/200 两档各测。
    parseDpi: int = Field(default=150, alias="PARSE_DPI")
    # PDF 表格恢复（P0-03.T05 · V1.3 C01.02）：恢复行列边界 + 跨页续表。
    # 默认开（这是批 2 之后的新策略）；**回退演练** = 置 false ⇒ 退回逐页
    # markdown 渲染的旧行为（见 Harness/changes/2026-12-16-v13-c01-p0-03/rollback.md）。
    parseTableRecoveryEnabled: bool = Field(
        default=True, alias="PARSE_TABLE_RECOVERY_ENABLED"
    )
    # ===== Excel 作业指导书绘图媒体预算（批 2b-iii-a）=====
    # 四层预算中的三层由 worker 内绘图提取器执行；转换/渲染超时（第 4 层）
    # 由 sidecar 承担（PARSE_CONVERT_TIMEOUT_S 用于 XLS→XLSX 转换）。
    # 超限行为：媒体对象数截断（仅计媒体承载图形，形状/文字/连线不受限）/
    # 单媒体跳过 / 总量停止（均 warning，不抛）。
    parseMediaMaxObjects: int = Field(
        default=200, alias="PARSE_MEDIA_MAX_OBJECTS"
    )
    parseMediaTotalMaxBytes: int = Field(
        default=104857600, alias="PARSE_MEDIA_TOTAL_MAX_BYTES"
    )
    parseMediaSingleMaxBytes: int = Field(
        default=20971520, alias="PARSE_MEDIA_SINGLE_MAX_BYTES"
    )
    parseConvertTimeoutS: int = Field(
        default=300, alias="PARSE_CONVERT_TIMEOUT_S"
    )

    # ===== 安全与限流 =====
    secretKey: str = Field(default="development-insecure-key-change-me", alias="SECRET_KEY")
    # 会话累计成本预算：超过后强制降级到最便宜模型。
    # 默认 1.0（0-3）：旧值 0.1 过低，少量调用后即降级，导致对话质量骤降。
    sessionBudget: float = Field(default=1.0, alias="SESSION_BUDGET")
    datasourceHostAllowlist: str = Field(default="", alias="DATASOURCE_HOST_ALLOWLIST")
    # 业务数据库读取时的硬行数上限：<= 0 表示关闭上限（fetchmany 传 None 返回全部行）。
    # 仅作为安全网（避免误写 `SELECT *` 拖垮后端），默认关闭以满足"取消智能问答结果条数限制"诉求；
    # 真要约束单次返回行数，请在 NL2SQL 计划层通过 `QueryPlan.rowLimit` 控制，或设置具体正整数。
    queryRowLimit: int = Field(default=0, alias="QUERY_ROW_LIMIT")
    queryTimeoutSeconds: int = Field(default=30, alias="QUERY_TIMEOUT_SECONDS")
    # 问题未限定任何范围（无时间表达、计划无过滤条件）的明细查询兜底行数。
    # <= 0 表示关闭该策略（行数完全交回 LLM 判断）。
    # 默认 0：取消"列出所有..."型无范围明细查询的强制 LIMIT 100，由 LLM 自由判断。
    nl2sqlNoScopeRowLimit: int = Field(default=0, alias="NL2SQL_NO_SCOPE_ROW_LIMIT")

    # ===== 认证模式（feat-user-auth，2026-09-20）=====
    # ``stub``（默认）：保持原有 stub header 行为；``X-User-Id`` 头继续生效，便于
    # 本地/自动化测试。生产部署必须设 ``real``，并由反向代理（nginx）剥离客户端
    # 传来的 ``Authorization`` / ``X-User-*`` 头保证安全（详见 Harness/wiki/operations-runbook.md）。
    # ``real``：所有 API 强制 ``Authorization: Bearer <jwt>``；无 Bearer → 403。
    # 启动期会校验 APP_ENV=production 是否误配 stub，是则 ERROR 日志告警。
    authMode: str = Field(default="stub", alias="AUTH_MODE")
    # 是否仍允许 stub 头解析（与 authMode 解耦）：``real`` 模式下也允许 stub 头，
    # 方便过渡期两套并存；生产部署时由反向代理 + APP_ENV 双重保险。
    authStubEnabled: bool = Field(default=True, alias="AUTH_STUB_ENABLED")
    # 当 authMode=real 时，stub 头是否仍允许（默认 false；测试或过渡期可设 true）
    allowStubWhenReal: bool = Field(default=False, alias="ALLOW_STUB_WHEN_REAL")
    # ===== Schema 发现 =====
    # 单数据源允许发现的表数量上限：本地导入/元数据发现的硬保护，防止超大 schema
    # 撑爆 introspection 响应体与缓存。大型 ERP（如 Sage X3 生产库 1600+ 表）可按需调高。
    # 注意：NL2SQL 提示词使用本体 schema（导入后手工维护的类）而非该 introspection 缓存，
    # 调高不会撑爆 NL2SQL 提示词，只会让 introspection / 预览响应体变大。
    schemaMaxTables: int = Field(default=3000, alias="SCHEMA_MAX_TABLES")

    # ===== LLM 并发上限（feat-chat-concurrency）=====
    # 全局 ``asyncio.Semaphore`` 的 limit，控制同时 in-flight 的 LLM HTTP 调用数。
    # 运行时由 system_config 行 ``LLM_CONCURRENCY_LIMIT`` 覆盖（lifespan 启动期注入
    # + admin PUT 主动 reload）。env 可覆盖默认值，但 admin 在线调整无需重启。
    llmConcurrencyLimit: int = Field(default=20, alias="LLM_CONCURRENCY_LIMIT")

    # ===== LLM: OpenAI / Azure =====
    openaiApiKey: str = Field(default="", alias="OPENAI_API_KEY")
    openaiBaseUrl: str = Field(default="", alias="OPENAI_BASE_URL")
    azureOpenaiApiKey: str = Field(default="", alias="AZURE_OPENAI_API_KEY")
    azureOpenaiEndpoint: str = Field(default="", alias="AZURE_OPENAI_ENDPOINT")
    azureOpenaiApiVersion: str = Field(default="2024-08-01-preview", alias="AZURE_OPENAI_API_VERSION")

    # ===== LLM: 国内 OpenAI 兼容代理 =====
    deepseekApiKey: str = Field(default="", alias="DEEPSEEK_API_KEY")
    deepseekBaseUrl: str = Field(default="https://api.deepseek.com/v1", alias="DEEPSEEK_BASE_URL")
    qwenApiKey: str = Field(default="", alias="QWEN_API_KEY")
    qwenBaseUrl: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1", alias="QWEN_BASE_URL"
    )

    # ===== LLM: Ollama =====
    ollamaBaseUrl: str = Field(default="http://localhost:11434", alias="OLLAMA_BASE_URL")

    # ===== LLM: HTTP 客户端 =====
    # 默认 trust_env=False 绕过系统/环境代理（macOS 系统代理曾劫持 localhost 请求导致 502）。
    # 需经 HTTPS_PROXY 或 SSL_CERT_FILE 访问外部 LLM 的部署须显式设 LLM_TRUST_ENV=true。
    llmTrustEnv: bool = Field(default=False, alias="LLM_TRUST_ENV")

    # ===== LLM: 超时与重试预算（P1-07 · D04.03）=====
    # 单次 LLM HTTP 请求的**超时**（秒）。此前不传 ⇒ SDK 用自己的默认
    # read/write/pool=600s ⇒ 一个挂死的 provider 能占住连接 10 分钟。
    llmRequestTimeoutSeconds: float = Field(
        default=120.0, alias="LLM_REQUEST_TIMEOUT_SECONDS"
    )
    # SDK **内部**重试层（`max_retries`）。默认 0：SDK 内部重试与应用层重试
    # 会**叠乘**（SDK 3 次 × 应用 2 次 = 6 次真实 HTTP 调用）⇒ 真实调用次数
    # 不可控、成本不可预测。总预算的 SSOT 见
    # ``app/services/llm_retry_policy.py::TOTAL_ATTEMPT_BUDGET``。
    llmSdkMaxRetries: int = Field(default=0, alias="LLM_SDK_MAX_RETRIES")

    # ===== Embedding（Phase 5 相似问答检索）=====
    embeddingModel: str = Field(default="text-embedding-3-small", alias="EMBEDDING_MODEL")
    embeddingApiBase: str = Field(default="", alias="EMBEDDING_API_BASE")
    embeddingApiKey: str = Field(default="", alias="EMBEDDING_API_KEY")
    # Docker 容器内访问宿主机本地模型服务的主机覆盖（如 host.docker.internal）：
    # 设置后 EmbeddingClient 将 base_url 中的 localhost/127.0.0.1 改写为该值，registry
    # 激活 provider 与 env 回退两条路径一致生效。宿主机直接部署时留空。
    embeddingHostOverride: str = Field(default="", alias="EMBEDDING_HOST_OVERRIDE")
    # env 回退路径的输出维度**声明**（H7）：env 路径没有 registry 那样的 dimension
    # 元数据，只有模型名，而「模型名 → 维度」无可靠映射 ⇒ 不猜。声明后 resolver 才会
    # 与 Milvus 集合维度比对并 fail-fast；不声明则仅记 warning（不静默）。
    embeddingDimension: int | None = Field(default=None, alias="EMBEDDING_DIMENSION")

    # ===== 限流（Phase 5.5）=====
    rateLimitEnabled: bool = Field(default=True, alias="RATE_LIMIT_ENABLED")
    rateLimitRequests: int = Field(default=30, alias="RATE_LIMIT_REQUESTS")
    rateLimitWindow: str = Field(default="minute", alias="RATE_LIMIT_WINDOW")

    # ===== 多步持久化（Task 5）=====
    multiStepPersistEnabled: bool = Field(default=True, alias="MULTI_STEP_PERSIST_ENABLED")

    # ===== 语义发布（P1b）=====
    # 只读发布 API 的总开关；关闭时 /api/v1/semantic/releases 整组不注册（404）。
    # Registry 服务本身不受开关影响：运行期消费快照不依赖 HTTP 层。
    enableSemanticRelease: bool = Field(default=False, alias="ENABLE_SEMANTIC_RELEASE")
    # ===== 本体治理面板（ONT-03 · V1.4）=====
    # 对象工作台「治理」页签的**新入口**开关；关闭时整组不注册（404），
    # 工作台回落到原页面（任务书 T02「开关关闭可返回原工作台」/ C12）。
    #
    # ⚠️ **与 `ENABLE_SEMANTIC_RELEASE` 分开**：关掉治理页签**不得**连带
    # 关掉既有的发布管理页（「关新入口后原发布管理可用」）。
    # 本组端点**只读** ⇒ 开关打开也不新增治理写面。
    enableOntologyGovernance: bool = Field(
        default=False, alias="ENABLE_ONTOLOGY_GOVERNANCE"
    )
    # ===== 草稿隔离 / 成组发布（V1.5 INT-02 · C 线）=====
    # **草稿层**与**成组发布**的新入口开关；关闭时整组
    # /api/v1/knowledge-drafts 不注册（404）⇒ 既有直写路径行为**逐条不变**
    # （草稿层不改变既有接口语义，只在「目标已有未发布草稿」时拦直写）。
    #
    # ⚠️ **默认关**：本包不放行生产 ⇒ 开关默认关闭，由发布负责人按环境显式打开。
    enableKnowledgeDraft: bool = Field(
        default=False, alias="ENABLE_KNOWLEDGE_DRAFT"
    )
    # ===== AI 辅助本体建模（ONT-08 · V1.5.1）=====
    # 本体建模候选面（发现源 ⇒ 授权选表/选文档 ⇒ 模型提候选 ⇒ 人工审阅 ⇒
    # **只生成草稿**）。独立开关；关闭时整组 /api/v1/ontology-modeling
    # 不注册（404）⇒ 建模面整体不可见。
    # **默认关**：候选含未确认内容 ⇒ 未放行前不进生产。
    enableOntologyModeling: bool = Field(
        default=False, alias="ENABLE_ONTOLOGY_MODELING"
    )
    # ===== 对象实例 / 指标 / 知识与证据面板（ONT-04 · V1.4）=====
    # 工作台「实例与知识」页签的**新入口**开关；关闭时整组 /api/v1/object-knowledge
    # 不注册（404）⇒ 工作台回落到原页面、原采购只读入口照常可用（验收 C12）。
    # **默认关**：只读面板，但启用前需确认绑定已含组织键 / 状态键（缺则服务端
    # 返回 UNAVAILABLE，保持歧义数据不可操作）。
    enableObjectKnowledge: bool = Field(
        default=False, alias="ENABLE_OBJECT_KNOWLEDGE"
    )
    # ===== 本体动作沙箱（ONT-05 · V1.4）=====
    # 规则 / 只读函数 / 受控动作的配置与**隔离沙箱**试算、授权、模拟执行入口。
    # **默认关**：关闭时整组路由不注册（404）；即使误开，非沙箱环境
    # （APP_ENV != test 或数据库不是 qa_metadata_test*）也会在服务入口被拒绝。
    # 本开关不改变任何既有只读工具/工作台权限。
    enableOntologyActions: bool = Field(
        default=False, alias="ENABLE_ONTOLOGY_ACTIONS"
    )
    # ===== 语义注册表 NL2SQL 影子接入（P2 D15）=====
    # schema 文本渲染路径改读「已发布语义快照」的开关。**默认关**：
    # 关时逐字节等于今天的直读渲染（连库都不碰）⇒ 开关本身零风险。
    # 作用域只限 schema 文本（三个出口：计划阶段 / SQL 阶段 / 概念解释），
    # 其余 11 个 pc.classes 消费方仍读治理表（见 plan §3.2）。
    enableSemanticRegistryNl2sql: bool = Field(
        default=False, alias="ENABLE_SEMANTIC_REGISTRY_NL2SQL"
    )
    # ===== 语义注册表 RAG 过滤（P3a D19）=====
    # 向量召回走「带治理维度（域/实体/组织/有效期/release_id）的 v2 集合」的开关。
    # **默认关**：关时读路径逐字节等于今天（读 v1 集合、不带任何过滤、不碰 v2）。
    # 开启后：有过滤维度 ⇒ v2 不可用一律 fail-closed（空结果），绝不回落成
    # 「不过滤的 v1」（那等于把越权行放进来）；无过滤维度 ⇒ 可回落 v1（语义等价）。
    enableSemanticRegistryRag: bool = Field(
        default=False, alias="ENABLE_SEMANTIC_REGISTRY_RAG"
    )
    # ===== 知识服务 Facade（P4 D32）=====
    # `/api/v1/semantic/knowledge/query` 与采购薄别名的总开关；
    # 关闭时两组路由整组不注册（404）⇒ 未部署时对外**完全不存在**。
    # **默认关**：P4 是读侧编排面，开着也只是多一条查询入口；
    # 但默认关能保证「没开 = 没有这个面」，不给人「悄悄多了一个能查的接口」的错觉。
    enableKnowledgeFacade: bool = Field(default=False, alias="ENABLE_KNOWLEDGE_FACADE")
    # ===== C4 受控查询契约（P1-04 · V1.4）=====
    # `/api/v1/semantic/query/plan` 的开关；关闭时整组路由不注册（404）。
    # **默认关**：C4 是运行态语义编译入口，下游（ONT-04 / ONT-05 / P1-08 /
    # ONT-06）接入前默认不对外暴露；关掉即回退（无状态、只读编译）。
    enableSemanticQuery: bool = Field(default=False, alias="ENABLE_SEMANTIC_QUERY")
    # ===== 统一语义查询服务（V1.5 B 线 · INT-01 · C4 下游贯通）=====
    # **逐入口**开关（逗号分隔入口 id）：列出已切到统一语义查询服务的消费者入口；
    # 空（默认）⇒ 全部入口走旧路径（逐字段行为不变，回退粒度 = 入口）。
    # 入口 id 见 `app/services/unified_semantic_query.py::UNIFIED_QUERY_ENTRIES`。
    unifiedSemanticQueryEntries: str = Field(
        default="", alias="UNIFIED_SEMANTIC_QUERY_ENTRIES"
    )
    # ===== 术语字典候选评审（V1.4 缺口修复线 2 · ONT-06 缺口 C11）=====
    # 术语「确认 / 发布」动作的开关；关闭时确认 / 拒绝 / 回滚入口**拒绝**
    # （入口留好但默认不开放）⇒ 谁能确认由业务裁决，而不是被顺手放开。
    # **默认关**：候选提交与「待审可见」不受影响（候选本来就不进 prompt）。
    enableTermDictionaryReview: bool = Field(
        default=False, alias="ENABLE_TERM_DICTIONARY_REVIEW"
    )

    # ===== AI 应用管理（P1-08 · V1.4）=====
    # `/api/v1/ai-applications` 整组路由的开关；关闭时整组不注册（404）。
    # **默认关**：应用清单/版本发布/灰度/运行解析与恢复入口在正式签署前不对外暴露；
    # 回退 = 关开关（保留既有应用/运行/审计记录，不影响原采购 Copilot 入口）。
    enableAiApplications: bool = Field(
        default=False, alias="ENABLE_AI_APPLICATIONS"
    )
    # ===== 低代码应用设计器（APP-01 · V1.5.1 A 线）=====
    # 八步向导入口（获准资源目录 / 清单推导 / 草稿保存）的开关；关闭时设计器
    # 端点对外 404（**原管理页与已存草稿保留**，回退 = 关开关，无需迁移）。
    # 与 ``ENABLE_AI_APPLICATIONS`` 独立：设计器是**新增面**，可单独关闭。
    # **默认关**：向导尚未签署，业务人员仍走原应用管理页。
    enableAiAppDesigner: bool = Field(
        default=False, alias="ENABLE_AI_APP_DESIGNER"
    )
    # ===== 开放 REST/MCP 只读执行端口（V1.5.1 D 线 · INT-05）=====
    # `/api/v1/open/*` 与 MCP `app_query`/`app_evidence` 的**业务执行端口**是否
    # 接到真实只读业务服务（INT-04 / P1-08 的统一业务服务）。
    # **默认关**：关闭时端口**未装配** ⇒ 授权通过后仍返回 503
    # ``DOMAIN_PORT_UNBOUND``（**默认拒绝**，不伪造事实、不回落管理员）。
    # 与 ``ENABLE_AI_APPLICATIONS`` **同时**成立才装配（没有已发布应用时开放面
    # 本就无对象可执行）。回退 = 关开关（无迁移、无数据副作用）。
    enableOpenApiDomainPort: bool = Field(
        default=False, alias="ENABLE_OPEN_API_DOMAIN_PORT"
    )

    # ===== 新用户导航（NAV-01 契约冻结 · NAV-02）=====
    # ``GET /api/v1/menu-config/navigation``（nav-v1 七中心递归导航）的开关；
    # **默认关**（路由始终注册，关闭时返回 404 NAV_CENTERS_DISABLED，前端回退旧壳）。
    # 运维前置：先完成 NAV-07 中心/分组迁移（或新装中心 seed）再开启；
    # 迁移前误开时旧 section 根一律按 OUTSIDE_CENTER 排除 ⇒ centers=[]。
    # 回退 = 关开关（旧 GET /api/v1/menu-config 始终可用）。
    enableNavCenters: bool = Field(default=False, alias="ENABLE_NAV_CENTERS")

    # ===== 标准响应样本（CHAT-01 · V1.5.1 A 线）=====
    # `/api/v1/answer-samples/*` 的开关；关闭时样本端点 404（前端不显示演示面板）。
    # **默认关**：样本是**演练数据**（总控 §9.1 公布的 D1–D7 / 生产双行），
    # 不是已核定的业务口径；INT-04 真实联调前只作展示用。
    # 回退 = 关开关（零数据残留，样本本身不落库）。
    enableAnswerSamples: bool = Field(
        default=False, alias="ENABLE_ANSWER_SAMPLES"
    )

    # ===== 明细下钻 / 收藏 / 分析报告（CHAT-02 · V1.5.1 A 线）=====
    # `/api/v1/chat-analysis/*` 的开关；关闭时整组端点 404（前端不显示
    # 下钻 / 收藏 / 导出入口）。**默认关**：本包尚未签署，取数口径与
    # 撤权重验的证据链待评审；回退 = 关开关（已存收藏 / 分析件留在库里，
    # 不产生业务副作用，可由运维按需清理）。
    enableChatAnalysis: bool = Field(
        default=False, alias="ENABLE_CHAT_ANALYSIS"
    )
    # ===== 质量联查扫描（GOV-01 · V1.5.1 B 线）=====
    # ``POST /api/v1/governance/quality/scan``（**发起新扫描**）的开关；
    # 关闭时该端点对外 404（**读端点照常** ⇒ 问题台账 / 汇总 / 趋势 / 规则清单
    # 与既有历史、原报告一律保留）。
    # **默认关**：全量扫描会扫遍本体 / 文档 / 指标 / 知识三域，未签署前不对外开。
    # 回退 = 关开关（零数据副作用；关掉只是不再**新增**扫描批次，
    # 已落账的问题与流水**不动**）。
    enableGovQualityScan: bool = Field(
        default=False, alias="ENABLE_GOV_QUALITY_SCAN"
    )
    # OPS-01 · V1.5.1 D 线：AI 运营、评测与反馈（运营指标聚合 + 反馈闭环）。
    # 路由**始终注册**，但开关关闭时运营端点一律 404（未开启 ⇒ 这个面不存在）。
    # **默认关**：回退 = 关开关 ⇒ 运营聚合与反馈入口同时消失，而**原调用明细与
    # 审批历史保留在库里**（不删数据 ⇒ 可随时恢复对照）。
    enableOpsMetrics: bool = Field(default=False, alias="ENABLE_OPS_METRICS")

    # ===== P5 工作流 / 审批 =====
    # 整组开关：关闭时工作流路由**不注册**（对外 404）⇒「没开 = 没有这个面」，
    # 回滚 = 关开关 + 停 Worker。**默认关**。
    enableWorkflow: bool = Field(default=False, alias="ENABLE_WORKFLOW")
    # Worker 轮询间隔（秒）。
    # ⚠️ **没有**租约时长：命令的「在飞」状态由 claim 的条件 UPDATE（``PENDING →
    #    EXECUTING``）原子化 ⇒ 不需要租约超时兜底 ⇒ 早期那个
    #    ``WORKFLOW_LEASE_SECONDS`` 是**死配置**（无人读）⇒ 已删（避免「配了
    #    以为生效」）。
    workflowPollSeconds: float = Field(default=2.0, alias="WORKFLOW_POLL_SECONDS")
    # 单条指令的最大重试次数（超过 ⇒ 置 FAILED 并触发补偿）。
    workflowMaxCommandAttempts: int = Field(default=3, alias="WORKFLOW_MAX_COMMAND_ATTEMPTS")
    # 单条指令调用适配器的**超时**（秒）。
    # ⚠️ 为什么必须有：没有超时 ⇒ 一个卡死的下游能把 Worker 的那一轮永远占住
    #    （事务不提交 ⇒ 连接不释放 ⇒ 连接池耗尽 ⇒ 全部命令停摆）。
    #    超时按**基础设施错误**归类（可重试 ⇒ 等下游恢复）。
    workflowCommandTimeoutSeconds: float = Field(
        default=60.0, alias="WORKFLOW_COMMAND_TIMEOUT_SECONDS"
    )

    # ===== 通用 Agent 编排 =====
    enableAgentOrchestration: bool = Field(default=False, alias="ENABLE_AGENT_ORCHESTRATION")
    agentOrchestrationPollSeconds: float = Field(default=2.0, alias="AGENT_ORCHESTRATION_POLL_SECONDS")
    agentOrchestrationLeaseSeconds: int = Field(default=60, alias="AGENT_ORCHESTRATION_LEASE_SECONDS")
    agentOrchestrationMaxIterations: int = Field(default=20, alias="AGENT_ORCHESTRATION_MAX_ITERATIONS")
    agentOrchestrationMaxToolCalls: int = Field(default=30, alias="AGENT_ORCHESTRATION_MAX_TOOL_CALLS")
    agentOrchestrationMaxCostUsd: float = Field(default=5.0, alias="AGENT_ORCHESTRATION_MAX_COST_USD")
    agentOrchestrationMaxTimeoutSeconds: int = Field(default=900, alias="AGENT_ORCHESTRATION_MAX_TIMEOUT_SECONDS")
    agentOrchestrationMaxObservationChars: int = Field(default=50000, alias="AGENT_ORCHESTRATION_MAX_OBSERVATION_CHARS")
    agentOrchestrationMaxPlannerCorrections: int = Field(default=2, alias="AGENT_ORCHESTRATION_MAX_PLANNER_CORRECTIONS")
    agentOrchestrationMaxToolFailures: int = Field(default=2, alias="AGENT_ORCHESTRATION_MAX_TOOL_FAILURES")

    # ===== ResearchCheckpoint TTL（B2）=====
    researchCheckpointTtlHours: int = Field(default=24, alias="RESEARCH_CHECKPOINT_TTL_HOURS")

    # ===== CORS =====
    # 默认值覆盖常见 dev 来源：localhost / 127.0.0.1 / 局域网子网 192.168.x.x /
    # 10.0.x.x / 172.16-31.x.x（Docker Desktop 主机回环 192.168.65.x 兼容）。
    # 显式 allowlist（非 "*"）的原因：allow_credentials=True 与 "*" 组合违反 CORS 规范，
    # 浏览器会拒绝 SSE 等跨域请求。
    # 生产仍走 isProduction 分支返回 []，由 Nginx 反代同源承载。
    corsOrigins: str = Field(
        default=(
            "http://localhost:5173,"
            "http://127.0.0.1:5173,"
            "http://192.168.50.26:5173"
        ),
        alias="CORS_ORIGINS",
    )

    # ===== RBAC / Auth (feat-user-auth) =====
    authMinDelayMs: int = Field(default=200, alias="AUTH_MIN_DELAY_MS")
    """登录失败时的等长延迟（毫秒），用于拖慢枚举攻击；0=禁用。"""
    bcryptRounds: int = Field(default=10, alias="BCRYPT_ROUNDS")
    """bcrypt 哈希轮数；当前默认 10（生效值，与本文件唯一声明一致）；生产建议 ≥ 12，
    抬升需显式设 BCRYPT_ROUNDS（bcrypt 校验自带成本参数，旧哈希不受影响）。"""
    jwtTtlSeconds: int = Field(default=86400, alias="JWT_TTL_SECONDS")
    """access token 有效期（秒）；默认 24h。"""
    jwtSecret: str = Field(default="development-jwt-secret-change-me", alias="JWT_SECRET")
    """JWT 签名密钥（HS256/HS512）；生产必须 ≥ 32 字节随机串。"""
    jwtAlgorithm: str = Field(default="HS256", alias="JWT_ALGORITHM")
    """JWT 签名算法；HS256/HS384/HS512。"""
    jwtIssuer: str = Field(default="qa-system", alias="JWT_ISSUER")
    """JWT iss claim。"""
    jwtAudience: str = Field(default="qa-system", alias="JWT_AUDIENCE")
    """JWT aud claim。"""
    dbPoolSize: int = Field(default=20, alias="DB_POOL_SIZE")
    """SQLAlchemy 连接池 size（feat-db-pool-size-tune / 0081）。运行时由 system_config
    行 ``DB_POOL_SIZE`` 覆盖（main.py lifespan 启动期一次性读取后注入
    ``app.infrastructure.database._db_pool_config``）；此处仅作 env 未设时的默认。
    2026-09-19 bump：50 并发下旧默认 5/10=15 max 会排队，20/10=30 给 DB 留 headroom
    （配合 PG max_connections=200；0081 已把已 seed 的旧默认 5 幂等升到 20）。"""
    dbMaxOverflow: int = Field(default=10, alias="DB_MAX_OVERFLOW")
    """SQLAlchemy 连接池 max_overflow（同上，system_config ``DB_MAX_OVERFLOW`` 运行时覆盖）。"""

    @field_validator("rateLimitRequests")
    @classmethod
    def _validateRateLimitRequests(cls, value: int) -> int:
        if value < 1:
            raise ValueError(MSG_RATE_LIMIT_REQUESTS_INVALID)
        return value

    @field_validator("documentVectorCollection")
    @classmethod
    def _validateDocumentVectorCollection(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in ("v1", "v2"):
            raise ValueError(
                f"DOCUMENT_VECTOR_COLLECTION 只接受 v1|v2，得到 {value!r}"
            )
        return normalized

    # ===== 路由策略 =====
    sessionAffinityTurns: int = Field(default=3, alias="SESSION_AFFINITY_TURNS")
    nl2sqlMaxRetries: int = Field(default=2, alias="NL2SQL_MAX_RETRIES")
    # B3 灰度开关：KPI 治理契约注入 plan system prompt（关闭 = prompt 与 B3 前完全一致）
    kpiContractInjectionEnabled: bool = Field(
        default=True, alias="KPI_CONTRACT_INJECTION_ENABLED"
    )
    # P1 匹配器 v2 灰度开关：包含式匹配 + 歧义澄清（关闭 = 行为与 P0 完全一致）
    kpiMatchContainmentEnabled: bool = Field(
        default=True, alias="KPI_MATCH_CONTAINMENT_ENABLED"
    )
    # P2 Tier A 确定性执行器灰度开关（env 只作一键止血；system_config 行才是旋钮）
    kpiMetricTierAEnabled: bool = Field(
        default=True, alias="KPI_METRIC_TIER_A_ENABLED"
    )
    # KPI 向量/图同步开关（feat-kpi-vector-graph-sync）：env 只作一键止血；
    # system_config 行缺失 ⇒ 默认 on（见 kpi_metric_switches.isKpiSyncEnabled docstring）
    kpiSyncEnabled: bool = Field(default=True, alias="KPI_SYNC_ENABLED")
    # KPI 匹配器向量候选步灰度开关（默认关：向量召回改变 chat 行为）
    kpiMatchVectorEnabled: bool = Field(
        default=False, alias="KPI_MATCH_VECTOR_ENABLED"
    )

    # ===== 证据分页（feat-evidence-extension）=====
    evidence_page_default: int = Field(default=50, alias="EVIDENCE_PAGE_DEFAULT")
    evidence_page_max: int = Field(default=200, alias="EVIDENCE_PAGE_MAX")

    @property
    def isProduction(self) -> bool:
        return self.appEnv == "production"

    @property
    def datasourceHosts(self) -> list[str]:
        """解析数据源主机白名单；为空表示不限制。"""
        if not self.datasourceHostAllowlist.strip():
            return []
        return [h.strip() for h in self.datasourceHostAllowlist.split(",") if h.strip()]

    @property
    def corsOriginList(self) -> list[str]:
        """解析 CORS 允许来源列表（逗号分隔）。

        生产环境强制为空：前端由 Nginx 反代同源承载，拒绝一切跨域请求。
        非生产默认允许本地 Vite dev server（localhost/127.0.0.1:5173）。
        使用显式 origin 而非 "*"：allow_origins=["*"] 与 allow_credentials=True 组合
        违反 CORS 规范，浏览器会直接拒绝 SSE 等跨域请求。
        """
        if self.isProduction:
            return []
        return [origin.strip() for origin in self.corsOrigins.split(",") if origin.strip()]


# 开发占位 JWT 密钥。Settings.jwtSecret 的默认值就是它：dev 便利与「漏配即暴露」之间的
# 妥协——缺省构造可跑，但启动自检（jwtSecretInsecurityReason，main.py lifespan 接线）
# 会对空值/占位符大声 warning。生产部署必须显式设置 JWT_SECRET（≥32 字节随机串）。
DEV_JWT_SECRET_PLACEHOLDER = "development-jwt-secret-change-me"


def jwtSecretInsecurityReason(secret: str) -> str | None:
    """返回 JWT 密钥的不安全原因；安全则返回 None（纯函数，启动自检用）。

    只判两种已知不安全形态（空 = 旧块曾声明的意图；占位符 = 缺省默认值），
    不发明「长度不足」等启发式——长度策略属于 authMode=real 的 fail-fast 范畴，另议。
    """
    if not secret:
        return (
            "JWT_SECRET 未设置（空字符串）：JWT 将无法签名/校验，"
            "authMode=real 下所有请求都会 401。请显式设置 JWT_SECRET。"
        )
    if secret == DEV_JWT_SECRET_PLACEHOLDER:
        return (
            "JWT_SECRET 仍用开发占位密钥（development-jwt-secret-change-me，公开已知）："
            "任何能连到服务的人都能伪造任意用户 token。生产必须显式设置 "
            "JWT_SECRET（≥32 字节随机串）。"
        )
    return None


def productionAuthMisconfiguration(settings: Settings) -> str | None:
    """返回生产环境鉴权配置错误的原因；无错误则返回 None（纯函数，启动自检用）。

    判两种已知形态，二者互相独立：

    1) ``APP_ENV=production`` 但 ``AUTH_MODE`` 不是 ``real``（漏设即默认 ``stub``）：
       ``getCurrentUser`` 会把无头请求解析为 ``anonymous`` 而**不抛异常**，
       router 级 ``Depends(getCurrentUser)`` 因此形同虚设——非公开路由匿名可达。
    2) ``APP_ENV=production`` 但 ``AUTH_STUB_ENABLED`` 为真：**生产策略禁止**
       该配置。严格说，``AUTH_MODE=real`` + ``ALLOW_STUB_WHEN_REAL=false`` 时
       stub 头在解析前已被拒（暴露面判定见 ``_stubHeadersUnreachable``），
       但生产不允许保留「stub 可用」的开关状态：一旦有人同时打开
       ``ALLOW_STUB_WHEN_REAL`` 就立刻变成可伪造，而这种组合很难在部署 review
       里被发现。故本条是**策略闸**（刻意比暴露面更严），与
       ``_stubHeadersUnreachable`` 不是同一口径。

    只做「返回原因」这一件事，不抛异常、不阻塞启动：是否 fail-fast 是调用方的
    运行时行为决定，不属于本函数。
    """
    if settings.appEnv != "production":
        return None
    if settings.authMode != "real":
        return (
            f"APP_ENV=production 但 AUTH_MODE={settings.authMode!r}（应为 'real'）："
            "stub 模式把无头请求解析为 anonymous 而不报错，router 级 "
            "Depends(getCurrentUser) 形同虚设，非公开路由匿名可达。"
            "生产必须设 AUTH_MODE=real。"
        )
    if settings.authStubEnabled:
        return (
            "APP_ENV=production 但 AUTH_STUB_ENABLED 为真："
            "任何客户端可伪造 X-User-Roles=admin 绕过 ACL。"
            "生产必须设 AUTH_STUB_ENABLED=0 + 反向代理剥离 X-User-* 头，"
            "或接入 JWT/IdP 替换 getCurrentUser。"
        )
    return None


def _stubHeadersUnreachable(settings: Settings) -> bool:
    """当前配置是否**根本走不到** stub 头解析（决定开关类告警是否需要响）。

    判定必须与应用实际鉴权分支一致（`app/dependencies.py` 的
    `getCurrentUser`）：stub 分支只有在
    ``(AUTH_MODE != "real" 或 ALLOW_STUB_WHEN_REAL) 且 AUTH_STUB_ENABLED`` 时才可达；
    其余组合下带 `X-User-*` 的请求在解析头之前就被拒（403）⇒ **不可伪造**。

    用 `AUTH_STUB_ENABLED` 单变量判断会漏掉三件事：① `AUTH_MODE=real` +
    `ALLOW_STUB_WHEN_REAL=false` 时已经拒了；② 该变量只在落到 stub 分支后才检查；
    ③ 否则「real 模式本地栈全开开关」会刷 5 条假 ERROR，让真告警失去信号价值。
    """
    stubBranchReachable = (
        settings.authMode != "real" or settings.allowStubWhenReal
    ) and settings.authStubEnabled
    return not stubBranchReachable


def semanticReleaseAuthMisconfiguration(settings: Settings) -> str | None:
    """启用语义发布只读 API 时鉴权必须是「真鉴权」；否则返回原因（纯函数）。

    该 API 下发完整语义快照（本体类/属性/JOIN、指标口径、KPI 定义），属于治理 IP。
    在 stub 鉴权下 `requireAdmin` 可被任意客户端的 `X-User-Roles: admin` 伪造，
    等于匿名可读 —— 这与 `productionAuthMisconfiguration` 是同一类风险，只是
    一个端点的敏感级别把后果放大到了「治理数据外泄」。

    不阻塞启动：本地开发与测试套件依赖 stub 鉴权。但必须大声告警，
    由部署方决定是否真的在非真鉴权环境启用该开关。
    """
    if not settings.enableSemanticRelease:
        return None
    if _stubHeadersUnreachable(settings):
        return None
    return (
        "ENABLE_SEMANTIC_RELEASE=true 但鉴权仍为 stub"
        f"（AUTH_MODE={settings.authMode!r}, AUTH_STUB_ENABLED={settings.authStubEnabled}, "
        f"ALLOW_STUB_WHEN_REAL={settings.allowStubWhenReal}）："
        "任意客户端可伪造 X-User-Roles=admin 读取完整语义快照。"
        "该开关只应在真鉴权环境启用（AUTH_MODE=real 且 ALLOW_STUB_WHEN_REAL=0；"
        "AUTH_STUB_ENABLED 单独为 true 不会放行 stub 头）。"
    )


def semanticRegistryNl2sqlAuthMisconfiguration(settings: Settings) -> str | None:
    """启用语义注册表影子接入时鉴权必须是「真鉴权」；否则返回原因（纯函数）。

    语义快照（类/属性/JOIN/描述/指标口径）是**治理 IP**：只读 API 因此收 admin
    （见 `semanticReleaseAuthMisconfiguration`）。

    影子接入开关 `ENABLE_SEMANTIC_REGISTRY_NL2SQL` 让**问答链路**也按已发布
    快照的口径作答 —— 在 stub 鉴权下这条路对**匿名请求**同样开放 ⇒ 与只读 API
    同一类暴露面（治理内容外泄），而且更难察觉（不报错、不留痕）。

    不阻塞启动：本地开发与测试套件依赖 stub 鉴权。但必须大声告警，
    由部署方决定是否真的在非真鉴权环境启用该开关。
    """
    if not settings.enableSemanticRegistryNl2sql:
        return None
    if _stubHeadersUnreachable(settings):
        return None
    return (
        "ENABLE_SEMANTIC_REGISTRY_NL2SQL=true 但鉴权仍为 stub"
        f"（AUTH_MODE={settings.authMode!r}, AUTH_STUB_ENABLED={settings.authStubEnabled}, "
        f"ALLOW_STUB_WHEN_REAL={settings.allowStubWhenReal}）："
        "问答链路会按已发布语义快照作答，任意客户端可伪造身份读到治理 IP 口径。"
        "该开关只应在真鉴权环境启用（AUTH_MODE=real 且 ALLOW_STUB_WHEN_REAL=0；"
        "AUTH_STUB_ENABLED 单独为 true 不会放行 stub 头）。"
    )


def semanticRegistryRagAuthMisconfiguration(settings: Settings) -> str | None:
    """启用语义注册表 RAG 过滤时鉴权必须是「真鉴权」；否则返回原因（纯函数）。

    该开关让向量召回按**治理维度**（数据域/组织/业务对象）收窄——一旦过滤维度
    来自「按调用方身份解析的可见域」，它就是一条**授权边界**。在 stub 鉴权下
    身份可被任意客户端伪造（``X-User-Roles``）⇒ 收窄依据本身不可信 ⇒ 过滤形同虚设。

    不阻塞启动：本地开发与测试套件依赖 stub 鉴权。但必须大声告警，
    由部署方决定是否真的在非真鉴权环境启用该开关。
    """
    if not settings.enableSemanticRegistryRag:
        return None
    if _stubHeadersUnreachable(settings):
        return None
    return (
        "ENABLE_SEMANTIC_REGISTRY_RAG=true 但鉴权仍为 stub"
        f"（AUTH_MODE={settings.authMode!r}, AUTH_STUB_ENABLED={settings.authStubEnabled}, "
        f"ALLOW_STUB_WHEN_REAL={settings.allowStubWhenReal}）："
        "过滤维度（域/组织/实体）的来源身份不可信，治理维度收窄形同虚设。"
        "该开关只应在真鉴权环境启用（AUTH_MODE=real 且 ALLOW_STUB_WHEN_REAL=0；"
        "AUTH_STUB_ENABLED 单独为 true 不会放行 stub 头）。"
    )


def knowledgeFacadeAuthMisconfiguration(settings: Settings) -> str | None:
    """启用知识服务 Facade 时鉴权必须是「真鉴权」；否则返回原因（纯函数）。

    知识 Facade 的**域可见性**是按调用方身份推导的
    （`data_domain.primary_org_id → organizations.code ∈ user.departments`，
    见 `app/services/knowledge/permission.py`）⇒ 它就是一条**授权边界**。
    在 stub 鉴权下身份可被任意客户端用 ``X-User-Roles`` /
    ``X-User-Departments`` 之类头伪造 ⇒ 可见域推导的依据不可信 ⇒ 域级隔离形同虚设。

    与 `semanticRegistryRagAuthMisconfiguration` 是**同一类风险**（收窄维度来自
    可伪造的身份），只是这条开关影响的是整个知识查询入口。

    不阻塞启动：本地开发与测试套件依赖 stub 鉴权。但必须大声告警，
    由部署方决定是否真的在非真鉴权环境启用该开关。
    """
    if not settings.enableKnowledgeFacade:
        return None
    if _stubHeadersUnreachable(settings):
        return None
    return (
        "ENABLE_KNOWLEDGE_FACADE=true 但鉴权仍为 stub"
        f"（AUTH_MODE={settings.authMode!r}, AUTH_STUB_ENABLED={settings.authStubEnabled}, "
        f"ALLOW_STUB_WHEN_REAL={settings.allowStubWhenReal}）："
        "知识查询的域可见性按可伪造的调用方身份推导，域级隔离形同虚设。"
        "该开关只应在真鉴权环境启用（AUTH_MODE=real 且 ALLOW_STUB_WHEN_REAL=0；"
        "AUTH_STUB_ENABLED 单独为 true 不会放行 stub 头）。"
    )


def workflowAuthMisconfiguration(settings: Settings) -> str | None:
    """启用工作流审批面时鉴权必须是「真鉴权」；否则返回原因（纯函数）。

    审批面是**写入口**：能推进审批 = 能放行业务写操作。在 stub 鉴权下
    ``X-User-Roles`` 可被任意客户端伪造 ⇒ 「角色才有资格批」形同虚设；
    决策接口虽然额外要求 ``dbUserId is not None``，但 stub 头命中 DB 用户时
    依然可由客户端指定用户名来顶替。

    与 `semanticReleaseAuthMisconfiguration` 是同一类风险（治理面暴露），
    但这条开关影响的是**写路径** ⇒ 后果更重。

    不阻塞启动：本地开发与测试套件依赖 stub 鉴权。但必须大声告警，
    由部署方决定是否真的在非真鉴权环境启用该开关。
    """
    if not settings.enableWorkflow:
        return None
    if _stubHeadersUnreachable(settings):
        return None
    return (
        "ENABLE_WORKFLOW=true 但鉴权仍为 stub"
        f"（AUTH_MODE={settings.authMode!r}, AUTH_STUB_ENABLED={settings.authStubEnabled}, "
        f"ALLOW_STUB_WHEN_REAL={settings.allowStubWhenReal}）："
        "任意客户端可伪造 X-User-Roles / X-User-Id 冒充审批人，推进审批并放行业务写。"
        "该开关只应在真鉴权环境启用（AUTH_MODE=real 且 ALLOW_STUB_WHEN_REAL=0；"
        "AUTH_STUB_ENABLED 单独为 true 不会放行 stub 头）。"
    )


@lru_cache
def getSettings() -> Settings:
    """返回缓存的只读 Settings 单例。"""
    return Settings()
