"""测试 FastAPI 应用构建（供 sqlite 与真实 PG 两套 client fixture 复用）。

把路由挂载 / 中间件 / 异常处理器 / 依赖注入统一封装，避免两套 client 各写一遍。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic_core import ValidationError
from slowapi.errors import RateLimitExceeded
from sqlalchemy.ext.asyncio import AsyncSession

from app import __version__
from app.api.v1 import (
    agent_runtime,
    agent_tools,
    agents,
    audit,
    business_object,
    chat,
    contract_clauses,
    data_domains,
    data_lineage,
    data_permission,
    data_quality,
    data_quality_generate,
    data_quality_rule_params,
    datasource,
    dictionaries,
    document_jobs,
    document_relations_review,
    document_versions,
    documents,
    embedding_provider,
    entity_mapping,
    evaluation_report,
    evaluation_report_share_resolve,
    features,
    feature_rules,
    business_rules,
    gov_quality,
    graph,
    graph_traversal,
    home,
    kpi_catalog,
    kpi_diagnose,
    local_import,
    menu_config,
    messages,
    model_config,
    object_workbench,
    open_api,
    ontology,
    ontology_canvas,
    ontology_templates,
    ops_dashboard,
    ops_feedback,
    ops_health,
    ops_metrics,
    organizations,
    procurement_bindings,
    retrieval_eval,
    research,
    roles,
    reports,
    session,
    supplier_360,
    supplier_risk,
    system,
    system_config,
    term_dictionary,
    users,
    wiki,
    wiki_import,
    wiki_compile,
    wiki_graph,
    workbook_review,
    evidences,
    graph,
    id_mapping,
    vectors,
)
from app.config import getSettings
from app.dependencies import getDataAccessScope, getDb, mustChangePasswordGuard
from fastapi import Depends
from app.domain.exceptions import DomainError
from app.domain.schemas import ErrorResponse, HealthResponse
from app.infrastructure.rate_limit import limiter, rateLimitDep, rateLimitExceededHandler
from app.services.error_payload import redactDomainError


def buildTestApp(testFactory: Any) -> FastAPI:
    """构建干净的测试 app，并把 getDb 依赖覆盖为 testFactory 提供的会话。

    关键修复（FastAPI 0.141 _IncludedRouter bug）：
    v1Router.include_router(sub) 会把子路由的 prefix 叠加到路径上（如 '/ontology'），
    再在 app.include_router(v1Router, prefix='/api/v1') 时又叠加一次，
    导致最终路径变成 '/api/v1/ontology/ontology/classes'，匹配失败。
    解决：直接从各子路由模块 import 并以正确前缀挂载到测试 app，绕过 v1Router。
    """
    testApp = FastAPI(title="QA System API (test)")
    settings = getSettings()

    # 限流：limiter.state + 429 处理器（与 main.py 一致），默认关闭。
    # audit-fx-3.1: 移除 SlowAPIMiddleware，改为路由级 rateLimitDep（在 getCurrentUser
    # 之后执行，确保能读取 request.state.user）。
    limiter.enabled = False
    testApp.state.limiter = limiter
    testApp.add_exception_handler(RateLimitExceeded, rateLimitExceededHandler)
    testApp.add_middleware(
        CORSMiddleware,
        allow_origins=getSettings().corsOriginList,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # 注册领域异常处理器（与 main.py 一致）：用 isinstance 而非 __class__.__name__，
    # 支持子类化（如 _ToolInUseConflict(ConflictError)）正确映射 409。
    # 异常 → 状态码映射复用 main.py 同一份实现（exceptions.statusForError）：
    # 各写一份会漂移，曾导致测试 app 把 LLMUnavailableError 返成 400。
    from app.domain.exceptions import statusForError

    @testApp.exception_handler(DomainError)
    async def handleDomainError(request, exc: DomainError) -> JSONResponse:
        status = statusForError(exc)
        # P1-07.T07：与生产 app 同一脱敏收口（密钥不进响应体）。
        safeMessage, safeDetail, safeDetails = redactDomainError(exc)
        return JSONResponse(
            status_code=status,
            content=ErrorResponse(
                error=safeMessage,
                detail=safeDetail,
                details=safeDetails,
            ).model_dump(by_alias=True),
        )

    # pydantic-core ValidationError from field validators → 422
    def _sanitize_value(v):
        if isinstance(v, (ValueError, Exception)):
            return str(v)
        if isinstance(v, dict):
            return {kk: _sanitize_value(vv) for kk, vv in v.items()}
        if isinstance(v, list):
            return [_sanitize_value(item) for item in v]
        if isinstance(v, (set, tuple)):
            return [_sanitize_value(item) for item in v]
        try:
            _ = str(v)
            return v
        except Exception:
            return str(v)

    @testApp.exception_handler(ValidationError)
    async def handlePydanticCoreValidationError(
        request, exc: ValidationError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content={"detail": [_sanitize_value(e) for e in exc.errors()]},
        )

    # 直接挂载子路由（子路由自身已有 prefix，故用 /api/v1 前缀覆盖）
    # audit-fx-1.3: 所有非 auth 路由加 mustChangePasswordGuard
    testApp.include_router(model_config.router, prefix="/api/v1/models", tags=["models"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(
        embedding_provider.router,
        prefix="/api/v1/embedding-providers",
        tags=["embedding-providers"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(session.router, prefix="/api/v1/sessions", tags=["sessions"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(ontology.router, prefix="/api/v1", tags=["ontology"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(
        ontology_canvas.router,
        prefix="/api/v1",
        tags=["ontology-canvas"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        ontology_templates.router,
        prefix="/api/v1",
        tags=["ontology-templates"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        term_dictionary.router, prefix="/api/v1", tags=["term-dictionary"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        procurement_bindings.router,
        prefix="/api/v1",
        tags=["procurement-bindings"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(datasource.router, prefix="/api/v1/datasources", tags=["datasources"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(local_import.router, prefix="/api/v1/datasources", tags=["datasources"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(
        dictionaries.router,
        prefix="/api/v1/dictionaries",
        tags=["dictionaries"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        data_quality.router, prefix="/api/v1/data-quality/rules", tags=["data-quality"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        data_quality.scores_router,
        prefix="/api/v1/data-quality/scores",
        tags=["data-quality"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        data_quality_rule_params.router,
        prefix="/api/v1",
        tags=["dq-rule-params"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        data_quality_generate.router,
        prefix="/api/v1/data-quality/rules/generate",
        tags=["data-quality-generate"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        evaluation_report.router,
        prefix="/api/v1/data-quality/reports",
        tags=["data-quality"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 公开的 share/{token} 解析：与 main.py 同样模式（不带 mustChangePasswordGuard）。
    # 详见 app/api/v1/evaluation_report_share_resolve.py 头部注释。
    testApp.include_router(
        evaluation_report_share_resolve.router,
        prefix="/api/v1/data-quality/reports",
        tags=["data-quality"],
    )
    testApp.include_router(chat.router, prefix="/api/v1/chat", tags=["chat"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(research.router, prefix="/api/v1", tags=["research"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(
        data_lineage.router, prefix="/api/v1/lineage/edges", tags=["lineage"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        entity_mapping.router,
        prefix="/api/v1/entity-mappings",
        tags=["entity-mapping"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        kpi_catalog.router, prefix="/api/v1/kpi-catalog", tags=["kpi-catalog"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        business_object.router, prefix="/api/v1", tags=["business-object"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        object_workbench.router, prefix="/api/v1", tags=["object-workbench"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        data_domains.router, prefix="/api/v1/data-domains", tags=["data-domain"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(features.router, prefix="/api/v1/features", tags=["features"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(
        supplier_360.router,
        prefix="/api/v1/supplier-360",
        tags=["supplier-360"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        reports.router, prefix="/api/v1", tags=["reports"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        supplier_risk.router,
        prefix="/api/v1/supplier-risk",
        tags=["supplier-risk"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 合同条款候选复核 API：与 main.py 同位置、同 prefix/tags/依赖。
    testApp.include_router(
        contract_clauses.router,
        prefix="/api/v1",
        tags=["contract-clauses"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 文档↔本体自动关联待复核 API：与 main.py 同位置、同 prefix/tags/依赖。
    testApp.include_router(
        document_relations_review.router,
        prefix="/api/v1",
        tags=["document-relations-review"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # ⚠️ 顺序必须与 main.py 一致：document_jobs 在 documents 之前注册
    # （`{catalogId:int}` 路径比 documents 的 `{documentKey}` 更精确）。
    testApp.include_router(
        document_jobs.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    # document_versions 与 document_jobs 同为 `{catalogId:int}` 路径，必须早于
    # documents 的 `{documentKey}`（str）注册（与 main.py 顺序一致）。
    testApp.include_router(
        document_versions.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    # 作业指导书复核 API：同为 `{catalogId:int}` 路径，必须早于 documents 的
    # `{documentKey}`（与 main.py 顺序一致）。
    testApp.include_router(
        workbook_review.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    # A5 检索评估只读 API：与 main.py 同位置、同 prefix/tags/依赖。
    testApp.include_router(
        retrieval_eval.router,
        prefix="/api/v1/retrieval-evals",
        tags=["retrieval-evals"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 运行看板只读 API（批 5c）：与 main.py 同位置、同 prefix/tags/依赖。
    testApp.include_router(
        ops_dashboard.router,
        prefix="/api/v1",
        tags=["ops-dashboard"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 服务健康 / 容量 / 恢复监控只读 API（OPS-02）：与 main.py 同位置、同依赖。
    testApp.include_router(
        ops_health.router,
        prefix="/api/v1",
        tags=["ops-health"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 数据 / 本体 / 知识质量联查 API（GOV-01 · V1.5.1 B 线）：与 ops_health
    # 紧邻注册（main.py 同位置、同依赖）。
    testApp.include_router(
        gov_quality.router,
        prefix="/api/v1",
        tags=["governance-quality"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # AI 运营指标 / 反馈闭环（OPS-01 · V1.5.1 D 线）：与 main.py 同位置、同依赖。
    testApp.include_router(
        ops_metrics.router,
        prefix="/api/v1",
        tags=["ops-metrics"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        ops_feedback.router,
        prefix="/api/v1",
        tags=["ops-feedback"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 默认首页（工作台）只读 API（批 6 T4）：与 main.py 同位置、同 prefix/tags/依赖。
    testApp.include_router(
        home.router,
        prefix="/api/v1",
        tags=["home"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        documents.router, prefix="/api/v1/documents", tags=["documents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(agents.router, prefix="/api/v1/agents", tags=["agents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(
        agent_runtime.router, prefix="/api/v1/agents", tags=["agents"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(agent_tools.router, tags=["agent-tools"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 通用 Agent 编排配置 API：与 main.py 同一开关、同一依赖；关闭时不注册（404）。
    if settings.enableAgentOrchestration:
        from app.api.v1 import agent_orchestrations

        testApp.include_router(
            agent_orchestrations.router,
            prefix="/api/v1/agent-orchestrations",
            tags=["agent-orchestrations"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        # Task 7：run 生命周期（create/list/get/steps/resume/cancel）
        from app.api.v1 import agent_runs

        testApp.include_router(
            agent_runs.router,
            prefix="/api/v1/agent-runs",
            tags=["agent-runs"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        # I3-a 采购 Copilot 入口：与 main.py 同一开关、同一前缀、同一依赖。
        from app.api.v1 import procurement_copilot

        testApp.include_router(
            procurement_copilot.router,
            prefix="/api/v1/procurement",
            tags=["procurement-copilot"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
    # 语义发布只读 API（P1b / D9）：与 main.py 同一开关、同一 admin 门禁。
    if settings.enableSemanticRelease:
        from app.api.v1 import semantic_releases
        from app.dependencies import requireAdmin

        testApp.include_router(
            semantic_releases.router,
            prefix="/api/v1/semantic/releases",
            tags=["semantic-release"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
                Depends(requireAdmin),
            ],
        )
    # 本体治理面板（ONT-03 · V1.4）：与 main.py 同一开关、同一前缀、同一门禁。
    if settings.enableOntologyGovernance:
        from app.api.v1 import ontology_governance

        testApp.include_router(
            ontology_governance.router,
            prefix="/api/v1/ontology-governance",
            tags=["ontology-governance"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 草稿隔离 / 成组发布（V1.5 INT-02 · C 线）：与 main.py 同开关、同前缀、同门禁。
    if settings.enableKnowledgeDraft:
        from app.api.v1 import knowledge_drafts

        testApp.include_router(
            knowledge_drafts.router,
            prefix="/api/v1/knowledge-drafts",
            tags=["knowledge-drafts"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # AI 辅助本体建模（ONT-08 · V1.5.1）：与 main.py 同一开关、同一门禁分层。
    if settings.enableOntologyModeling:
        from app.api.v1 import ontology_modeling

        testApp.include_router(
            ontology_modeling.router,
            prefix="/api/v1",
            tags=["ontology-modeling"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 对象实例 / 指标 / 知识与证据面板（ONT-04 · V1.4）：与 main.py 同开关、同前缀、同门禁。
    if settings.enableObjectKnowledge:
        from app.api.v1 import object_knowledge

        testApp.include_router(
            object_knowledge.router,
            prefix="/api/v1/object-knowledge",
            tags=["object-knowledge"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 规则函数与动作绑定沙箱（ONT-05 · V1.4）：与 main.py 同一开关、同一前缀/门禁。
    if settings.enableOntologyActions:
        from app.api.v1 import ontology_actions

        testApp.include_router(
            ontology_actions.router,
            prefix="/api/v1",
            tags=["ontology-actions"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # C4 受控查询契约（P1-04 · V1.4）：与 main.py 同一开关、同一前缀、同一依赖。
    if settings.enableSemanticQuery:
        from app.api.v1 import semantic_query

        testApp.include_router(
            semantic_query.router,
            prefix="/api/v1/semantic/query",
            tags=["semantic-query"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # AI 应用管理（P1-08 · V1.4）：与 main.py 同一开关、同一前缀、同一依赖。
    if settings.enableAiApplications:
        from app.api.v1 import ai_applications

        testApp.include_router(
            ai_applications.router,
            prefix="/api/v1/ai-applications",
            tags=["ai-applications"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
        from app.api.v1 import me_ai_applications

        testApp.include_router(
            me_ai_applications.router,
            prefix="/api/v1",
            tags=["me-ai-applications"],
            dependencies=[
                Depends(mustChangePasswordGuard),
                Depends(rateLimitDep),
                Depends(getDataAccessScope),
            ],
        )
    # 回答反馈（CHAT-01 · V1.5.1 A 线）：与 main.py 同一前缀、同一门禁分层。
    from app.api.v1 import answer_feedback

    testApp.include_router(
        answer_feedback.router,
        prefix="/api/v1",
        tags=["answer-feedback"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 标准响应样本（CHAT-01 · V1.5.1 A 线）：与 main.py 同一前缀、同一门禁分层。
    from app.api.v1 import answer_samples

    testApp.include_router(
        answer_samples.router,
        prefix="/api/v1",
        tags=["answer-samples"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 明细下钻 / 收藏 / 分析报告（CHAT-02 · V1.5.1 A 线）：与 main.py 同一前缀、
    # 同一门禁分层；端点由 `ENABLE_CHAT_ANALYSIS` 闸门控（默认关 ⇒ 404）。
    from app.api.v1 import chat_analysis

    testApp.include_router(
        chat_analysis.router,
        prefix="/api/v1/chat-analysis",
        tags=["chat-analysis"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 本体发现 API（WP-ONT-AI A1-4）：与 main.py 同一前缀、同一门禁分层。
    from app.api.v1 import ontology_discovery

    testApp.include_router(
        ontology_discovery.router,
        prefix="/api/v1/ontology-discovery",
        tags=["ontology-discovery"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(users.router, tags=["users"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(roles.router, tags=["roles"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(organizations.router, tags=["organizations"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 表级数据权限管理面（feat-data-table-permission P5）：三主体 set-replace + 有效集。
    testApp.include_router(data_permission.router, tags=["data-permissions"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 认证端点（feat-user-auth）：login/me/logout/me-password/password-policy - 不加 guard
    from app.api.v1 import auth as authRouter

    testApp.include_router(
        authRouter.router, prefix="/api/v1/auth", tags=["auth"], dependencies=[Depends(rateLimitDep)]
    )
    # 品牌配置（feat-configurable-brand）：**公开**只读端点（无鉴权、无改密守卫）
    # —— 登录页也要显示系统名称/标题。写入口仍是 admin-only 的 system-config。
    from app.api.v1 import branding as brandingRouter

    testApp.include_router(
        brandingRouter.router, prefix="/api/v1", tags=["branding"], dependencies=[Depends(rateLimitDep)]
    )
    testApp.include_router(
        graph_traversal.router, prefix="/api/v1/graph", tags=["graph"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(audit.router, prefix="/api/v1/audit", tags=["audit"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(feature_rules.router, tags=["feature-rules"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # V1.5 RULE-01（B 线）：版本化业务规则与决策表（只判定不执行）——与 main.py 同构。
    testApp.include_router(business_rules.router, tags=["business-rules"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 催货单（feat/delivery-chase-closed-loop）—— 与 main.py 同构
    from app.api.v1 import procurement_chase

    testApp.include_router(
        procurement_chase.router,
        prefix="/api/v1/procurement/chase",
        tags=["procurement-chase"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 待到货场景轻量统计（欢迎态业务现状卡；只读，登录即可）
    from app.api.v1 import procurement_analytics

    testApp.include_router(
        procurement_analytics.router,
        prefix="/api/v1/procurement",
        tags=["procurement-analytics"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(system.router, prefix="/api/v1/system", tags=["system"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 图只读查询（/system/graph/nodes*）。此前漏挂 ⇒ 该端点零集成覆盖，
    # 「列表不下发主键 + 关系端点恒返空」两个静默缺陷得以长期隐身。
    testApp.include_router(graph.router, prefix="/api/v1/system", tags=["system"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(vectors.router, prefix="/api/v1/system", tags=["system"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(
        system_config.router,
        prefix="/api/v1/admin/system-config",
        tags=["system-config"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # KPI 诊断（P0 D2）：router 自带 /api/v1/admin/kpi 前缀。
    testApp.include_router(
        kpi_diagnose.router,
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    testApp.include_router(
        menu_config.router, prefix="/api/v1/menu-config", tags=["menu-config"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(
        messages.router, prefix="/api/v1/messages", tags=["messages"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)]
    )
    testApp.include_router(wiki.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(wiki_import.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(wiki_compile.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(wiki_graph.router, prefix="/api/v1", tags=["wiki"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(evidences.router, prefix="/api/v1", tags=["evidences"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    testApp.include_router(id_mapping.router, prefix="/api/v1", tags=["id-mapping"], dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    from app.api.v1.admin_wiki_links import router as admin_wiki_links_router
    testApp.include_router(admin_wiki_links_router, dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)])
    # 开放 API（P1-10 T04 独立部分）：与 main.py 同位置、同 prefix/tags/依赖。
    testApp.include_router(
        open_api.router,
        tags=["open-api"],
        dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
    )
    # 知识服务 Facade（P4 D32）：与 main.py 同一开关、同一前缀、同一依赖。
    # 漏掉这里 ⇒ 集成测试打过去 404（两套 wiring 是手工平行维护的）。
    if settings.enableKnowledgeFacade:
        from app.api.v1 import knowledge_facade, procurement_agents, procurement_knowledge, procurement_knowledge_documents, procurement_knowledge_entities, procurement_knowledge_graph

        testApp.include_router(
            knowledge_facade.router,
            prefix="/api/v1/semantic/knowledge",
            tags=["semantic-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        testApp.include_router(
            procurement_knowledge.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        testApp.include_router(
            procurement_knowledge_entities.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        testApp.include_router(
            procurement_knowledge_graph.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        testApp.include_router(
            procurement_knowledge_documents.router,
            prefix="/api/v1/procurement/knowledge",
            tags=["procurement-knowledge"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        testApp.include_router(
            procurement_agents.router,
            prefix="/api/v1/procurement",
            tags=["procurement-agents"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
    # P5 工作流 / 审批：与 main.py 同一开关、同一前缀、同一依赖。
    # 漏掉这里 ⇒ 集成测试打过去 404（两套 wiring 是手工平行维护的）。
    if settings.enableWorkflow:
        from app.api.v1 import procurement_rfqs, workflow

        testApp.include_router(
            workflow.router,
            prefix="/api/v1/workflow",
            tags=["workflow"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )
        testApp.include_router(
            procurement_rfqs.router,
            prefix="/api/v1/procurement/rfqs",
            tags=["procurement-rfqs"],
            dependencies=[Depends(mustChangePasswordGuard), Depends(rateLimitDep), Depends(getDataAccessScope)],
        )

    @testApp.get("/api/v1/health", response_model=HealthResponse, tags=["system"])
    async def health() -> HealthResponse:
        return HealthResponse(status="ok", version=__version__, appEnv="test")

    # 注入测试数据库会话
    # 注意：getDb() 函数在模块导入时已关闭了对 getSessionFactory 的引用，
    # 直接 override getDb 无法让 dbModule.getSessionFactory 被调用。
    # 因此调用方需先替换 dbModule._sessionFactory，这里只 override getDb。
    async def _overrideDb() -> AsyncIterator[AsyncSession]:
        async with testFactory() as s:
            yield s

    testApp.dependency_overrides[getDb] = _overrideDb
    return testApp
