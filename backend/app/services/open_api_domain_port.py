"""INT-05 · 开放 API 只读领域端口（把「获准客户端」接到真实业务执行路径）。

## 为什么现在才有真实实现

P1-10 交付时开放 API 面只有 ``UnboundOpenApiDomainPort``（恒 503
``DOMAIN_PORT_UNBOUND``）⇒ 授权链路可验、**业务执行链路从未被真正接线**。
INT-05 的 Δ（首项差异验证）核对的就是这件事：**生产装配下
``getOpenApiDomainPort`` 恒返回未绑定端口**（只有测试用 ``dependency_overrides``
覆盖过）⇒ 「授权先于执行」可验，「授权后能拿到与内部一致的业务结果」从未在
真实代码路径上跑通。

本模块提供**受控的只读业务执行端口**：它**不自己实现业务口径**，而是复用
INT-04 / P1-08 的统一业务服务 ``AiApplicationRuntimeService``（同一个
``evaluateApplicationQuery`` + ``generateApplicationAnswer`` + 运行落库）⇒
「内部入口 / REST / MCP」三端走的是**同一份**业务实现 ⇒ 行键、指标、单位、
引用版本天然一致（本包只做**一致性断言**，不另写第二套口径）。

## 执行期重验（授权交集）

委托解析（客户端 / 受托范围 / 用户当前权限 / 应用清单交集）在**请求入口**已做过
一次；本端口在**执行前**通过 ``resolveApplication`` 再解析一次 ⇒ 撤权、停用、
换版、灰度撤出在**下一次调用**即生效（不复用入口处的旧结论）。

## 默认拒绝

``ENABLE_OPEN_API_DOMAIN_PORT``（默认关）+ ``ENABLE_AI_APPLICATIONS``（默认关）
同时成立才装配真实端口；否则一律回落 ``UnboundOpenApiDomainPort``
（503 ``DOMAIN_PORT_UNBOUND``）⇒ **未配置 = 默认拒绝**，不伪造事实。
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

from app.dependencies import CurrentUser
from app.domain.ai_application_schemas import (
    AiApplicationQueryFilters,
    AiApplicationQueryRequest,
)
from app.domain.open_api_schemas import (
    OpenCitation,
    OpenEvidenceItem,
    OpenFact,
    OpenQueryFilters,
)
from app.infrastructure.database import getSessionFactory
from app.services.ai_application_runtime import AiApplicationRuntimeService
from app.services.open_api_adapter import (
    OpenApiPrincipal,
    OpenDomainEvidenceResult,
    OpenDomainQueryResult,
    openApiDomainPortEnabled,
)
from app.services.open_api_errors import (
    ErrorCategory,
    OpenApiException,
    OpenApiFailure,
)

#: 逾期未交量的指标码（与内部 ``OVERDUE_OPEN_LINES`` 结果一一对应）。
OVERDUE_METRIC_CODE = "OVERDUE_OPEN_QTY"

#: 比率型应用的兜底指标码（清单里没有 ``metricCode`` 时才用）。
FALLBACK_RATIO_METRIC_CODE = "RATIO_AGGREGATE"

#: 聚合结果的行键前缀（比率型应用没有单行键 ⇒ 用证据行键集合做稳定行键）。
AGGREGATE_ROW_KEY_PREFIX = "aggregate:"


def _currentUserFromPrincipal(principal: OpenApiPrincipal) -> CurrentUser:
    """开放面主体 → 内部服务用的 ``CurrentUser``（**只带 DB 权威标识**）。

    ``dbUserId`` 来自委托解析时的 ``resolveIdentity``（DB 权威）⇒ 内部服务
    再次 ``resolveIdentity`` 时读到的仍是**同一个真实用户**的角色/组织。
    这里**不**伪造 ``jti``：``jti`` 只由 Bearer 鉴权写入，本端口不参与签发。
    """
    if principal.db_user_id is None:
        raise OpenApiException(
            OpenApiFailure(
                ErrorCategory.AUTH_INVALID,
                "FINAL_USER_REQUIRED",
                401,
                "缺少最终用户或客户端身份无效",
            )
        )
    return CurrentUser(
        userId=principal.user_id,
        dbUserId=principal.db_user_id,
        roles=tuple(principal.effective_roles),
    )


def _decimalOrNone(value: Any) -> Decimal | None:
    if value is None:
        return None
    return Decimal(str(value))


def _citationList(result: dict[str, Any]) -> tuple[OpenCitation, ...]:
    """内部结果里的引用定位 → 开放面引用（只保留授权字段）。"""
    citations: list[OpenCitation] = []
    for item in result.get("citations") or []:
        if not isinstance(item, dict):
            continue
        citations.append(
            OpenCitation(
                document_id=str(item.get("documentId") or "") or None,
                version_id=str(item.get("versionId") or ""),
                locator=str(item.get("locator") or ""),
            )
        )
    return tuple(citations)


def _overdueFacts(
    result: dict[str, Any], citations: tuple[OpenCitation, ...]
) -> tuple[OpenFact, ...]:
    """逾期未交行 → 开放面事实（行键 = 数据集行键，指标 = 未交量，单位同行）。"""
    facts: list[OpenFact] = []
    for row in result.get("rows") or []:
        if not isinstance(row, dict):
            continue
        facts.append(
            OpenFact(
                organization=str(row.get("orgCode") or ""),
                row_key=str(row.get("rowKey") or ""),
                metric=OVERDUE_METRIC_CODE,
                value=_decimalOrNone(row.get("openQty")),
                unit=str(row.get("unit") or ""),
                citations=list(citations),
            )
        )
    return tuple(facts)


def _ratioFacts(
    result: dict[str, Any], citations: tuple[OpenCitation, ...]
) -> tuple[OpenFact, ...]:
    """比率型结果 → 单条聚合事实（行键 = 证据行键集合，指标 = 清单 metricCode）。

    ⚠️ **单位口径**：引擎 ``result["unit"]`` 是**聚合单位**（如「件」），而
    ``value`` 是**比率**（如 73.33）⇒ 直接把「件」当比率的单位是**错标**。
    这里按引擎自己的展示口径推导：``displayText`` 以 ``%`` 结尾 ⇒ 单位是
    百分比；否则沿用聚合单位。**不新造口径**，只按引擎输出解释。
    """
    evidenceRows = [str(item) for item in (result.get("evidenceRows") or [])]
    rowKey = AGGREGATE_ROW_KEY_PREFIX + (",".join(evidenceRows) if evidenceRows else "empty")
    organizations = ",".join(str(item) for item in (result.get("organizationCodes") or []))
    displayText = str(result.get("displayText") or "")
    unit = "%" if displayText.endswith("%") else str(result.get("unit") or "")
    return (
        OpenFact(
            organization=organizations,
            row_key=rowKey,
            metric=str(result.get("metricCode") or FALLBACK_RATIO_METRIC_CODE),
            value=_decimalOrNone(result.get("value")),
            unit=unit,
            citations=list(citations),
        ),
    )


def _factsFromResult(
    result: dict[str, Any], citations: tuple[OpenCitation, ...]
) -> tuple[OpenFact, ...]:
    kind = str(result.get("kind") or "")
    if kind == "OVERDUE_OPEN_LINES":
        return _overdueFacts(result, citations)
    if kind == "RATIO_AGGREGATE":
        return _ratioFacts(result, citations)
    # 未知类型 ⇒ 不编造事实（空事实集，答案仍由模型给出）
    return ()


def _answerText(result: dict[str, Any]) -> str:
    """内部结果的答案字段 → 开放面 answer 字符串。

    模型不可用时内部服务返回 ``answerStatus != OK`` 且 ``answer`` 为 None ⇒
    开放面返回**空字符串**（不编造答案），事实与引用仍照常给出。
    """
    answer = result.get("answer")
    if isinstance(answer, dict):
        return str(answer.get("answer") or "")
    if isinstance(answer, str):
        return answer
    return ""


def _filtersToInternal(filters: OpenQueryFilters | None) -> AiApplicationQueryFilters:
    """开放面筛选 → 内部筛选（**只做维度映射，不扩权**）。"""
    if filters is None:
        return AiApplicationQueryFilters()
    siteCode = filters.site_code or (filters.site_keys[0] if filters.site_keys else None)
    return AiApplicationQueryFilters(
        organization_codes=list(filters.organization_codes),
        supplier_keys=list(filters.supplier_keys),
        period=filters.period,
        site_code=siteCode,
        unit=filters.unit,
    )


def _parametersFromFilters(filters: OpenQueryFilters | None) -> dict[str, Any]:
    """开放面筛选 → 内部 ``parameters``（截止日等非筛选维度）。"""
    if filters is None:
        return {}
    parameters: dict[str, Any] = {}
    if filters.as_of_date:
        parameters["asOfDate"] = filters.as_of_date
    if filters.date_from:
        parameters["dateFrom"] = filters.date_from
    if filters.date_to:
        parameters["dateTo"] = filters.date_to
    return parameters


def _versionMismatchFailure() -> OpenApiException:
    """版本漂移（请求期间发生发布/回退）⇒ 明确失败，不谎报版本。"""
    return OpenApiException(
        OpenApiFailure(
            ErrorCategory.DEPENDENCY_UNAVAILABLE,
            "APP_VERSION_CHANGED",
            409,
            "应用版本在请求期间发生变化，请重试",
            retryable=True,
        )
    )


class AiApplicationOpenApiDomainPort:
    """开放面只读领域端口（复用 INT-04 / P1-08 的统一业务服务）。

    **只读**：只调用 ``AiApplicationRuntimeService.runQuery`` /
    ``getRunEvidence``；不调用任何写工具、不落业务写表（运行/会话落库是
    **运行记录**，不是采购/生产业务写入）。

    **重验**：执行与取证前都重新解析委托（撤权 ⇒ 下一次调用即拒）。
    """

    def __init__(self, runtime: AiApplicationRuntimeService | None = None) -> None:
        self._runtime = runtime or AiApplicationRuntimeService()

    async def executeQuery(
        self,
        principal: OpenApiPrincipal,
        *,
        question: str,
        filters: OpenQueryFilters | None,
        sessionHandle: str | None,
        timeoutSeconds: float,
        requestId: str,
    ) -> OpenDomainQueryResult:
        user = _currentUserFromPrincipal(principal)
        dto = AiApplicationQueryRequest(
            question=question,
            parameters=_parametersFromFilters(filters),
            filters=_filtersToInternal(filters),
            session_id=sessionHandle,
        )
        async with getSessionFactory()() as session:
            run = await self._runtime.runQuery(session, user, principal.app_id, dto)
        if str(run.version_no) != str(principal.app_version):
            # 请求期间发生发布/回退 ⇒ 版本口径会不一致 ⇒ 明确失败让调用方重试
            raise _versionMismatchFailure()
        result = run.result or {}
        citations = _citationList(result)
        return OpenDomainQueryResult(
            answer=_answerText(result),
            facts=_factsFromResult(result, citations),
            execution_id=run.execution_id,
            run_id=run.run_id,
        )

    async def loadEvidence(
        self,
        principal: OpenApiPrincipal,
        *,
        runId: str,
        executionId: str | None,
        limit: int,
        offset: int,
        requestId: str,
    ) -> OpenDomainEvidenceResult:
        user = _currentUserFromPrincipal(principal)
        async with getSessionFactory()() as session:
            evidence = await self._runtime.getRunEvidence(
                session, user, principal.app_id, runId
            )
        if evidence.app_key != principal.app_id:
            # 跨应用运行 ⇒ 与「不存在」同形状（不泄露存在性）
            raise OpenApiException(
                OpenApiFailure(
                    ErrorCategory.RESOURCE_NOT_VISIBLE,
                    "RESOURCE_NOT_VISIBLE",
                    404,
                    "资源不存在或无权访问",
                )
            )
        items = [
            OpenEvidenceItem(
                evidence_id=citation.citation_id,
                document_id=citation.document_id,
                version_id=citation.version_id,
                locator=citation.locator,
                source_type="knowledge_snapshot",
            )
            for citation in evidence.citations
        ]
        return OpenDomainEvidenceResult(
            run_id=evidence.run_id,
            execution_id=evidence.execution_id,
            items=tuple(items[offset : offset + limit]),
            total=len(items),
        )


def buildOpenApiDomainPort():
    """装配开放面只读执行端口（**未配置 ⇒ 默认拒绝端口**）。"""
    if not openApiDomainPortEnabled():
        from app.services.open_api_adapter import UnboundOpenApiDomainPort

        return UnboundOpenApiDomainPort()
    return AiApplicationOpenApiDomainPort()


__all__ = [
    "AGGREGATE_ROW_KEY_PREFIX",
    "AiApplicationOpenApiDomainPort",
    "FALLBACK_RATIO_METRIC_CODE",
    "OVERDUE_METRIC_CODE",
    "buildOpenApiDomainPort",
    "openApiDomainPortEnabled",
]
