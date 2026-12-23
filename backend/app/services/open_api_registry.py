"""开放 API / MCP 操作映射表（P1-10 · T01）。

单一事实源：登记所有对外/挂载 HTTP、stdio 与内部调用可见的操作，
包含版本、输入输出、作用域、副作用、审计事件与内部服务。

原则（T01 完成判据）：
- 所有外部可见项必须有归属（操作 id）⇒ 清单脚本 ``scripts/v14_p110_open_api_inventory.py``
  按真实路由表 / OpenAPI / 工具注册与它逐项对账，缺归属直接失败；
- 写入、未知副作用及未批准项**默认不开放** ⇒ ``EXTERNAL_MCP_ALLOWED_TOOLS`` 与
  ``OPEN_REST_OPERATIONS`` 只列只读项；其它工具/路由一律不进入外部面。

本模块只有声明，无 IO/无副作用；外部面过滤与 MCP 守卫直接消费这里。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

# ---------------------------------------------------------------------------
# 面 / 暴露 / 副作用枚举（字符串常量，便于 CSV/JSON 导出）
# ---------------------------------------------------------------------------

SURFACE_HTTP_MOUNT = "http-mount"  # 挂载的 ASGI / REST 路由
SURFACE_STDIO = "stdio"  # 本地进程 stdio
SURFACE_INTERNAL = "internal"  # 进程内直接调用

EXPOSURE_EXTERNAL_READONLY = "external-readonly"
EXPOSURE_INTERNAL_ONLY = "internal-only"
EXPOSURE_UNAPPROVED = "unapproved"  # 默认不开放（写入/未知副作用）
EXPOSURE_GATED_READONLY = "gated-readonly"
"""只读但**需开关开启**才对外可见（INT-05 新增）。

用于「开放面 AI 应用工具」：``ENABLE_OPEN_API_DOMAIN_PORT``（默认关）打开后
才进入外部 MCP 发现面；关闭时既不可见也不可调 ⇒ **默认拒绝**。

⚠️ 与 ``EXPOSURE_EXTERNAL_READONLY`` 分开的原因：``EXTERNAL_MCP_ALLOWED_TOOLS``
由 ``exposure == EXPOSURE_EXTERNAL_READONLY`` 计算 ⇒ 若把开关型工具也标成它，
「开关关」就等于「对外开放」，破坏 fail-closed。
"""

SIDE_EFFECT_READ = "read"
SIDE_EFFECT_LLM_PREVIEW = "llm-preview-no-write"
SIDE_EFFECT_WRITE = "write"

KIND_HTTP = "http"
KIND_MCP_TOOL = "mcp-tool"

EXTERNAL_MCP_ALLOWLIST_VERSION = "v1"


@dataclass(frozen=True)
class OperationSpec:
    operationId: str
    kind: Literal["http", "mcp-tool"]
    version: str
    method: str | None = None
    path: str | None = None
    toolName: str | None = None
    inputSummary: str = ""
    outputSummary: str = ""
    scopes: tuple[str, ...] = ()
    sideEffect: str = SIDE_EFFECT_READ
    auditEvent: str = "none"
    internalService: str = ""
    exposure: str = EXPOSURE_INTERNAL_ONLY
    surfaces: tuple[str, ...] = ()
    owner: str = ""
    notes: str = ""
    extra: dict[str, Any] = field(default_factory=dict)


# ---------------------------------------------------------------------------
# MCP 工具（10 个，全部由 mcp.list_tools() 实测注册）
# ---------------------------------------------------------------------------

MCP_TOOL_SPECS: tuple[OperationSpec, ...] = (
    OperationSpec(
        operationId="wiki_status",
        kind=KIND_MCP_TOOL,
        toolName="wiki_status",
        version="1",
        inputSummary="{}",
        outputSummary="{ok, userId, authMode}",
        scopes=("mcp.read",),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="none",
        internalService="app.services.mcp_server._openContext",
        exposure=EXPOSURE_EXTERNAL_READONLY,
        surfaces=(SURFACE_HTTP_MOUNT, SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
    ),
    OperationSpec(
        operationId="wiki_search",
        kind=KIND_MCP_TOOL,
        toolName="wiki_search",
        version="1",
        inputSummary="{query: str, dimension?: str, limit?: int<=50}",
        outputSummary="{total, results[{pageId,title,dimension,status,snippet}]}",
        scopes=("mcp.read", "wiki.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="none",
        internalService="app.services.wiki_page_service.WikiPageService.searchPages",
        exposure=EXPOSURE_EXTERNAL_READONLY,
        surfaces=(SURFACE_HTTP_MOUNT, SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
    ),
    OperationSpec(
        operationId="wiki_read",
        kind=KIND_MCP_TOOL,
        toolName="wiki_read",
        version="1",
        inputSummary="{page_id: str, include_content?: bool, include_claims?: bool, include_relations?: bool}",
        outputSummary="{pageId,title,dimension,status,version,validFrom,content?,claims?,relations?}",
        scopes=("mcp.read", "wiki.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="none",
        internalService="app.services.wiki_page_service.WikiPageService.getPage",
        exposure=EXPOSURE_EXTERNAL_READONLY,
        surfaces=(SURFACE_HTTP_MOUNT, SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
    ),
    OperationSpec(
        operationId="wiki_graph_insights",
        kind=KIND_MCP_TOOL,
        toolName="wiki_graph_insights",
        version="1",
        inputSummary="{gap_kind?: str, limit?: int}",
        outputSummary="{surprisingConnections[], knowledgeGaps[], bridgeNodes[], scannedAt}",
        scopes=("mcp.read", "wiki.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="none",
        internalService="app.services.learning.insight_service",
        exposure=EXPOSURE_EXTERNAL_READONLY,
        surfaces=(SURFACE_HTTP_MOUNT, SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
    ),
    OperationSpec(
        operationId="wiki_graph_communities",
        kind=KIND_MCP_TOOL,
        toolName="wiki_graph_communities",
        version="1",
        inputSummary="{}",
        outputSummary="[{id, communityKey, name, topic, pageCount, cohesionScore, topPages}]",
        scopes=("mcp.read", "wiki.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="none",
        internalService="app.services.knowledge_graph.listCommunities",
        exposure=EXPOSURE_EXTERNAL_READONLY,
        surfaces=(SURFACE_HTTP_MOUNT, SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
    ),
    OperationSpec(
        operationId="wiki_preview_classify",
        kind=KIND_MCP_TOOL,
        toolName="wiki_preview_classify",
        version="1",
        inputSummary="{page_id: str}",
        outputSummary="{pageId, primary, confidence, alternatives[], reason}",
        scopes=("mcp.read", "wiki.preview"),
        sideEffect=SIDE_EFFECT_LLM_PREVIEW,
        auditEvent="none",
        internalService="app.services.learning.auto_classifier.AutoClassifier.classify",
        exposure=EXPOSURE_UNAPPROVED,
        surfaces=(SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
        notes="不写库但触发 LLM 调用；审批前不开放外部面。",
    ),
    OperationSpec(
        operationId="wiki_preview_relations",
        kind=KIND_MCP_TOOL,
        toolName="wiki_preview_relations",
        version="1",
        inputSummary="{page_id: str}",
        outputSummary="{pageId,total,classExtractionStatus,candidates[]}",
        scopes=("mcp.read", "wiki.preview"),
        sideEffect=SIDE_EFFECT_LLM_PREVIEW,
        auditEvent="none",
        internalService="app.services.learning.relation_discovery.RelationDiscovery.discoverForPage",
        exposure=EXPOSURE_UNAPPROVED,
        surfaces=(SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
        notes="dryRun=True 不写库；审批前不开放外部面。",
    ),
    OperationSpec(
        operationId="wiki_preview_community_topic",
        kind=KIND_MCP_TOOL,
        toolName="wiki_preview_community_topic",
        version="1",
        inputSummary="{community_key: str}",
        outputSummary="{communityKey, topic, pageCount, pageTitles[]}",
        scopes=("mcp.read", "wiki.preview"),
        sideEffect=SIDE_EFFECT_LLM_PREVIEW,
        auditEvent="none",
        internalService="app.services.learning.community_topic_suggester.CommunityTopicSuggester.suggest",
        exposure=EXPOSURE_UNAPPROVED,
        surfaces=(SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
        notes="不写库但触发 LLM 调用；审批前不开放外部面。",
    ),
    OperationSpec(
        operationId="wiki_update_dimension",
        kind=KIND_MCP_TOOL,
        toolName="wiki_update_dimension",
        version="1",
        inputSummary="{page_id: str, dimension: str, auto_classification?: object}",
        outputSummary="{pageId, dimension}",
        scopes=("mcp.write", "wiki.write"),
        sideEffect=SIDE_EFFECT_WRITE,
        auditEvent="learning_feedback_conditional (无 audit_log)",
        internalService="app.services.wiki_page_service.WikiPageService.updatePage",
        exposure=EXPOSURE_UNAPPROVED,
        surfaces=(SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
        notes="写工具：外部 HTTP 不可见且直接点名调用被拒；仅保留已鉴权内部路径。",
    ),
    OperationSpec(
        operationId="wiki_update_community_topic",
        kind=KIND_MCP_TOOL,
        toolName="wiki_update_community_topic",
        version="1",
        inputSummary="{community_key: str, topic: str|null}",
        outputSummary="{communityKey, topic}",
        scopes=("mcp.write", "wiki.write"),
        sideEffect=SIDE_EFFECT_WRITE,
        auditEvent="none",
        internalService="app.services.mcp_server._openContext / KnowledgeCommunity",
        exposure=EXPOSURE_UNAPPROVED,
        surfaces=(SURFACE_STDIO, SURFACE_INTERNAL),
        owner="wiki-mcp",
        notes="写工具：外部 HTTP 不可见且直接点名调用被拒；仅保留已鉴权内部路径。",
    ),
)

# 外部 HTTP/SSE（``/mcp/``）只暴露已批准的只读工具集合。
# 注意：预览类工具副作用为 LLM 调用（外部成本/能力面）且未批准 ⇒ 同样不开放。
EXTERNAL_MCP_ALLOWED_TOOLS: frozenset[str] = frozenset(
    spec.toolName
    for spec in MCP_TOOL_SPECS
    if spec.exposure == EXPOSURE_EXTERNAL_READONLY and spec.sideEffect == SIDE_EFFECT_READ
)

# 两个 Wiki 写工具（C05 专门断言外部不可见且不可执行）
WIKI_WRITE_TOOLS: frozenset[str] = frozenset(
    {"wiki_update_dimension", "wiki_update_community_topic"}
)

# ---------------------------------------------------------------------------
# 开放 REST（/api/v1/open/...）—— 两个只读操作
# ---------------------------------------------------------------------------

OPEN_QUERY_OPERATION_ID = "app_query"
OPEN_EVIDENCE_OPERATION_ID = "app_evidence"

OPEN_REST_OPERATIONS: tuple[OperationSpec, ...] = (
    OperationSpec(
        operationId=OPEN_QUERY_OPERATION_ID,
        kind=KIND_HTTP,
        method="POST",
        path="/api/v1/open/apps/{appId}/query",
        version="1",
        inputSummary="{question: str<=2000, filters?: {organizationCodes?,supplierKeys?,materialKeys?,siteKeys?,dateFrom?,dateTo?,period?,siteCode?,unit?,asOfDate?}, sessionHandle?, timeoutMs?}",
        outputSummary="{answer, facts[], citations[], appVersion, executionId, runId, requestId}",
        scopes=("open:query", "app.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="none",
        internalService="app.services.open_api_adapter.OpenApiReadOnlyAdapter.query",
        exposure=EXPOSURE_INTERNAL_ONLY,
        surfaces=(SURFACE_HTTP_MOUNT,),
        owner="open-api",
        notes=(
            "P1-10.T04 独立部分：路由/参数/错误契约/共享适配器已落地；"
            "委托授权接 P0-01+P1-08+P1-06（真实阻塞）⇒ 默认 fail-closed 拒绝；"
            "批准前不对外启用（exposure=internal-only，未开放）。"
        ),
    ),
    OperationSpec(
        operationId=OPEN_EVIDENCE_OPERATION_ID,
        kind=KIND_HTTP,
        method="GET",
        path="/api/v1/open/apps/{appId}/runs/{runId}/evidence",
        version="1",
        inputSummary="{appId, runId, limit?: int<=100, offset?: int>=0}",
        outputSummary="{runId, executionId, appVersion, items[], total, requestId}",
        scopes=("open:evidence", "app.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="none",
        internalService="app.services.open_api_adapter.OpenApiReadOnlyAdapter.evidence",
        exposure=EXPOSURE_INTERNAL_ONLY,
        surfaces=(SURFACE_HTTP_MOUNT,),
        owner="open-api",
        notes=(
            "每次调用重新鉴权（含应用/运行归属与版本）；委托授权未就绪 ⇒ 默认 fail-closed。"
        ),
    ),
)

# ---------------------------------------------------------------------------
# 开放面 AI 应用 MCP 工具（INT-05）
# ---------------------------------------------------------------------------
#
# **为什么与 ``MCP_TOOL_SPECS`` 分开登记**：``MCP_TOOL_SPECS`` 是 **Wiki MCP 面**
# 的工具集（10 个，既有契约 ``len(MCP_TOOL_SPECS) == 10`` 钉住）；开放面 AI
# 应用工具属于**另一个面**（委托授权 + 只读业务端口），登记在同一张表里会让
# 「Wiki 工具白名单」与「开放面开关型工具」语义混淆。
#
# **默认不开放**：``exposure = gated-readonly`` ⇒ 不进 ``EXTERNAL_MCP_ALLOWED_TOOLS``
# （该集合由 ``external-readonly`` 计算）⇒ 开关关时外部 MCP 既不可见也不可调。

OPEN_APP_MCP_TOOL_SPECS: tuple[OperationSpec, ...] = (
    OperationSpec(
        operationId=OPEN_QUERY_OPERATION_ID,
        kind=KIND_MCP_TOOL,
        toolName="app_query",
        version="1",
        inputSummary="{app_id: str, question: str<=2000, filters?: {organizationCodes?,supplierKeys?,period?,siteCode?,unit?,asOfDate?}, session_handle?, timeout_ms?}",
        outputSummary="{answer, facts[], citations[], appVersion, executionId, runId, requestId}",
        scopes=("open:query", "app.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="open_api_delegation_created",
        internalService="app.services.open_api_adapter.OpenApiReadOnlyAdapter.query",
        exposure=EXPOSURE_GATED_READONLY,
        surfaces=(SURFACE_HTTP_MOUNT, SURFACE_INTERNAL),
        owner="open-api",
        notes=(
            "与 REST ``app_query`` 共用同一适配器/委托解析/业务端口 ⇒ 拒绝语义一致；"
            "开关关时外部不可见不可调。"
        ),
    ),
    OperationSpec(
        operationId=OPEN_EVIDENCE_OPERATION_ID,
        kind=KIND_MCP_TOOL,
        toolName="app_evidence",
        version="1",
        inputSummary="{app_id: str, run_id: str, execution_id?: str, limit?: int<=100, offset?: int>=0}",
        outputSummary="{runId, executionId, appVersion, items[], total, requestId}",
        scopes=("open:evidence", "app.read"),
        sideEffect=SIDE_EFFECT_READ,
        auditEvent="open_api_delegation_created",
        internalService="app.services.open_api_adapter.OpenApiReadOnlyAdapter.evidence",
        exposure=EXPOSURE_GATED_READONLY,
        surfaces=(SURFACE_HTTP_MOUNT, SURFACE_INTERNAL),
        owner="open-api",
        notes="与 REST ``app_evidence`` 共用同一适配器；每次取证重验授权与运行归属。",
    ),
)

#: 开放面 AI 应用 MCP 工具名（外部发现面按开关放行）。
OPEN_APP_MCP_TOOL_NAMES: frozenset[str] = frozenset(
    spec.toolName for spec in OPEN_APP_MCP_TOOL_SPECS if spec.toolName
)


# ---------------------------------------------------------------------------
# 内部/挂载面分类常量
# ---------------------------------------------------------------------------

INTERNAL_REST_EXPOSURE = "internal-authenticated-not-open"
"""除 ``/api/v1/open/*`` 外的既有 REST 路由：登录鉴权内部面，不属开放 API。"""

MCP_HTTP_MOUNT_PATH = "/mcp"
OPEN_REST_PATH_PREFIX = "/api/v1/open/"


def mcpSpecByTool() -> dict[str, OperationSpec]:
    return {spec.toolName: spec for spec in MCP_TOOL_SPECS if spec.toolName}


def openAppSpecByTool() -> dict[str, OperationSpec]:
    """开放面 AI 应用 MCP 工具登记（**与 Wiki MCP 面分开**）。"""
    return {spec.toolName: spec for spec in OPEN_APP_MCP_TOOL_SPECS if spec.toolName}


def mcpSpecByOperationId(operationId: str) -> OperationSpec | None:
    for spec in MCP_TOOL_SPECS:
        if spec.operationId == operationId:
            return spec
    return None


def openOperationByRoute(method: str, path: str) -> OperationSpec | None:
    """按 HTTP 方法 + 路径匹配开放 REST 操作（占位参数用模板匹配）。"""
    requested = _normalisePath(path)
    for spec in OPEN_REST_OPERATIONS:
        if spec.method != method.upper() or spec.path is None:
            continue
        if _pathMatchesTemplate(requested, spec.path):
            return spec
    return None


def openOperationByPathAndMethods(path: str) -> tuple[OperationSpec, ...]:
    requested = _normalisePath(path)
    return tuple(
        spec
        for spec in OPEN_REST_OPERATIONS
        if spec.path is not None and _pathMatchesTemplate(requested, spec.path)
    )


def _normalisePath(path: str) -> str:
    if len(path) > 1 and path.endswith("/"):
        return path.rstrip("/")
    return path


def _pathMatchesTemplate(path: str, template: str) -> bool:
    pathParts = path.strip("/").split("/")
    templateParts = template.strip("/").split("/")
    if len(pathParts) != len(templateParts):
        return False
    for actual, expected in zip(pathParts, templateParts, strict=True):
        if expected.startswith("{") and expected.endswith("}"):
            continue
        if actual != expected:
            return False
    return True


def isExternalMcpToolAllowed(toolName: str) -> bool:
    """外部 MCP 面（HTTP/SSE）是否允许该工具。

    fail-closed：未登记或未列入只读白名单一律拒绝。
    """
    return toolName in EXTERNAL_MCP_ALLOWED_TOOLS


__all__ = [
    "EXPOSURE_EXTERNAL_READONLY",
    "EXPOSURE_GATED_READONLY",
    "EXPOSURE_INTERNAL_ONLY",
    "EXPOSURE_UNAPPROVED",
    "EXTERNAL_MCP_ALLOWED_TOOLS",
    "EXTERNAL_MCP_ALLOWLIST_VERSION",
    "INTERNAL_REST_EXPOSURE",
    "KIND_HTTP",
    "KIND_MCP_TOOL",
    "MCP_HTTP_MOUNT_PATH",
    "MCP_TOOL_SPECS",
    "OPEN_APP_MCP_TOOL_NAMES",
    "OPEN_APP_MCP_TOOL_SPECS",
    "OPEN_EVIDENCE_OPERATION_ID",
    "OPEN_QUERY_OPERATION_ID",
    "OPEN_REST_OPERATIONS",
    "OPEN_REST_PATH_PREFIX",
    "OperationSpec",
    "SIDE_EFFECT_LLM_PREVIEW",
    "SIDE_EFFECT_READ",
    "SIDE_EFFECT_WRITE",
    "SURFACE_HTTP_MOUNT",
    "SURFACE_INTERNAL",
    "SURFACE_STDIO",
    "WIKI_WRITE_TOOLS",
    "isExternalMcpToolAllowed",
    "mcpSpecByOperationId",
    "mcpSpecByTool",
    "openAppSpecByTool",
    "openOperationByPathAndMethods",
    "openOperationByRoute",
]
