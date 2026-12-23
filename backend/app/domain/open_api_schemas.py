"""开放 API 只读 REST 契约（P1-10 · T04）。

安全边界（均在 DTO 层强制）：
- ``extra="forbid"``：调用方**不能**指定 userId / roles / toolUrl / sql / appVersion
  等未授权字段（出现即 422 INVALID_ARGUMENT）；
- 问题长度、筛选值个数/长度、分页与超时均有上限；
- 响应只含授权字段（answer/facts/citations/appVersion/executionId/runId/requestId
  或 evidence 的授权字段），不含内部 SQL/堆栈/令牌。
"""

from __future__ import annotations

from decimal import Decimal

from pydantic import ConfigDict, Field, field_validator

from app.domain.schemas import CamelModel

OPEN_MAX_QUESTION_LENGTH = 2000
OPEN_MAX_FILTER_VALUES = 20
OPEN_MAX_FILTER_VALUE_LENGTH = 64
OPEN_MIN_TIMEOUT_MS = 100
OPEN_MAX_TIMEOUT_MS = 30_000
OPEN_DEFAULT_TIMEOUT_MS = 10_000
OPEN_MAX_SESSION_HANDLE_LENGTH = 128
OPEN_DEFAULT_EVIDENCE_LIMIT = 20
OPEN_MAX_EVIDENCE_LIMIT = 100


class OpenQueryFilters(CamelModel):
    """受限筛选：只允许组织/供应商/物料/基地/日期段。

    **INT-05 增补（加性、全部可选 ⇒ 既有调用方逐字兼容）**：
    比率型应用（``RATIO_AGGREGATE``）需要「期间 / 基地 / 单位」三个维度才能
    产出业务真值，而内部入口 ``AiApplicationQueryFilters`` 本就带这三个字段 ⇒
    开放面此前缺这三个维度 ⇒ **生产应用无法通过开放面被正确查询**。
    增补后开放面与内部面使用**同一组维度名**，三端口径才对得上。

    - ``period``：期间（如 ``2026-12``）；
    - ``site_code``：基地（内部面同名 ``site_code``）；
    - ``unit``：计量单位（**不同单位不直接相加**，由业务引擎保证）；
    - ``as_of_date``：逾期计算的「截止日」（内部面 ``parameters.asOfDate``）。
    """

    model_config = ConfigDict(extra="forbid")

    organization_codes: list[str] = Field(default_factory=list)
    supplier_keys: list[str] = Field(default_factory=list)
    material_keys: list[str] = Field(default_factory=list)
    site_keys: list[str] = Field(default_factory=list)
    date_from: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    date_to: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    period: str | None = Field(default=None, max_length=32)
    site_code: str | None = Field(default=None, max_length=64)
    unit: str | None = Field(default=None, max_length=32)
    as_of_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator(
        "organization_codes", "supplier_keys", "material_keys", "site_keys"
    )
    @classmethod
    def _validate_filter_values(cls, value: list[str]) -> list[str]:
        if len(value) > OPEN_MAX_FILTER_VALUES:
            raise ValueError(f"筛选值最多 {OPEN_MAX_FILTER_VALUES} 个")
        cleaned: list[str] = []
        for item in value:
            text = str(item).strip()
            if not text:
                raise ValueError("筛选值不能为空")
            if len(text) > OPEN_MAX_FILTER_VALUE_LENGTH:
                raise ValueError(
                    f"筛选值长度不得超过 {OPEN_MAX_FILTER_VALUE_LENGTH}"
                )
            cleaned.append(text)
        return cleaned

    @field_validator("date_to")
    @classmethod
    def _validate_date_order(cls, value: str | None, info):
        date_from = info.data.get("date_from")
        if value and date_from and value < date_from:
            raise ValueError("dateTo 不能早于 dateFrom")
        return value


class OpenQueryRequest(CamelModel):
    """``POST /api/v1/open/apps/{appId}/query`` 请求体。"""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=1, max_length=OPEN_MAX_QUESTION_LENGTH)
    filters: OpenQueryFilters | None = None
    session_handle: str | None = Field(
        default=None, min_length=1, max_length=OPEN_MAX_SESSION_HANDLE_LENGTH
    )
    timeout_ms: int = Field(
        default=OPEN_DEFAULT_TIMEOUT_MS,
        ge=OPEN_MIN_TIMEOUT_MS,
        le=OPEN_MAX_TIMEOUT_MS,
    )

    @field_validator("question")
    @classmethod
    def _stripQuestion(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("问题不能为空")
        return stripped


class OpenCitation(CamelModel):
    """引用定位（授权字段）。"""

    document_id: str | None = None
    version_id: str
    locator: str


class OpenFact(CamelModel):
    organization: str
    row_key: str
    metric: str
    value: Decimal | None = None
    unit: str
    citations: list[OpenCitation] = Field(default_factory=list)


class OpenQueryResponse(CamelModel):
    outcome: str = "ok"
    answer: str
    facts: list[OpenFact] = Field(default_factory=list)
    citations: list[OpenCitation] = Field(default_factory=list)
    app_version: str
    execution_id: str | None = None
    run_id: str | None = None
    request_id: str


class OpenEvidenceItem(CamelModel):
    evidence_id: str
    document_id: str | None = None
    version_id: str
    locator: str
    source_type: str | None = None


class OpenEvidenceResponse(CamelModel):
    run_id: str
    execution_id: str | None = None
    app_version: str
    items: list[OpenEvidenceItem] = Field(default_factory=list)
    total: int = 0
    limit: int = OPEN_DEFAULT_EVIDENCE_LIMIT
    offset: int = 0
    request_id: str


__all__ = [
    "OPEN_DEFAULT_EVIDENCE_LIMIT",
    "OPEN_DEFAULT_TIMEOUT_MS",
    "OPEN_MAX_EVIDENCE_LIMIT",
    "OPEN_MAX_FILTER_VALUE_LENGTH",
    "OPEN_MAX_FILTER_VALUES",
    "OPEN_MAX_QUESTION_LENGTH",
    "OPEN_MAX_SESSION_HANDLE_LENGTH",
    "OPEN_MAX_TIMEOUT_MS",
    "OPEN_MIN_TIMEOUT_MS",
    "OpenCitation",
    "OpenEvidenceItem",
    "OpenEvidenceResponse",
    "OpenFact",
    "OpenQueryFilters",
    "OpenQueryRequest",
    "OpenQueryResponse",
]
