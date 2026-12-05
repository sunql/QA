"""合同条款候选复核 DTO（批 4a Task 5）。

字段名 snake_case、JSON 别名 camelCase（``CamelModel``）——与仓库全部 DTO 一致。
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import ConfigDict, Field

from app.domain.schemas import CamelModel

#: 决策备注长度上限（与 discovery 复核 DTO 同口径）。
MAX_NOTE_LENGTH = 2000

#: 复核决策词表（pydantic Literal 在 DTO 边界拒绝非法值 ⇒ 422）。
REVIEW_DECISION_ACCEPT = "ACCEPT"
REVIEW_DECISION_REJECT = "REJECT"


class ContractClauseCandidateRead(CamelModel):
    """一行抽取候选（含锚点/证据/四眼字段）。"""

    id: int
    catalog_id: int
    version_id: int
    status: str
    clause_no: str | None
    clause_type: str
    title: str
    content: str
    amount: str | None
    effective_date: str | None
    counterparty: str | None
    contract_no: str | None
    page_number: int | None
    block_ids: list[Any]
    confidence: float | None
    llm_model: str
    evidence_refs: list[Any]
    extracted_by: str | None
    reviewed_by: str | None
    reviewed_time: datetime | None
    content_hash: str
    created_time: datetime
    updated_time: datetime


class ContractClauseCandidatePage(CamelModel):
    """候选分页（照 ``DiscoveryCandidatePage`` 形态）。"""

    rows: list[ContractClauseCandidateRead]
    total: int


class ContractClauseReviewRequest(CamelModel):
    """复核决策请求体；``note`` 仅入审计（候选表无备注列）。"""

    model_config = ConfigDict(**CamelModel.model_config, extra="forbid")

    decision: Literal["ACCEPT", "REJECT"]
    note: str | None = Field(default=None, max_length=MAX_NOTE_LENGTH)
