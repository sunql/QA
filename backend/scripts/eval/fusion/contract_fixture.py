"""V1.5.2 INT-03 采购条款题夹具（``DOC-EVAL-001`` · 冷轧钢板采购合同）。

## 为什么需要这个夹具

``FUSION-013``（逾期交货扣款比例）与 ``FUSION-014``（预付款比例）的期望值
来自 **A5 检索金标** ``scripts/eval/golden.json``：

| 用例 | 期望文档 | 期望页 | 定位锚点 |
|---|---|---|---|
| ``c-001`` | ``DOC-EVAL-001`` | ``[1]`` | ``0.3%`` |
| ``c-002`` | ``DOC-EVAL-001`` | ``[1]`` | ``30%作为预付款`` |

⇒ 这两题的**锚点在仓内可核**（页级 + 定位串，语料里真实存在）。
这与 ``FUSION-015``～``020`` 用的 ``DOC-EVAL-002#clause-N`` **不同**：
那个锚点在 ``golden.json`` 里**根本不存在**（只有文档条目与页级锚点）
⇒ 属 :mod:`scripts.eval.fusion.sources` 登记的 ``anchorVerifiable=False``。

## 产品落点（与 :mod:`scripts.eval.fusion.policy_fixture` 同构）

- 往 ``document_catalog`` 插一行 ``DOC-EVAL-001``
  （``CONTRACT`` / ``L1`` / ``ACTIVE`` / ``ai_context_enabled=True``）
  ⇒ **生产目录闸**据此判可见性与撤权；
- :func:`installSearchStub` 只替换**向量召回**这一步 ⇒ 目录闸 / 密级闸 /
  证据装配 / prompt 注入 / 答案生成**全是生产码**。

⚠️ **替身的边界**：替身绕过了 ``RagService.searchDocuments`` 内部的
Milvus 侧**密级过滤**（该闸按 ``user`` 过滤）。本夹具因此把文档密级固定为
**最低档 ``L1``**，且生产侧 ``_resolveAccessScope`` 推导失败时是
**fail-closed 到 L1** ⇒ 两者口径一致，不存在越权面。

## 原文与语料

正文**逐字取自** ``scripts/eval/corpus/contract_001.pdf`` 第 1 页
（第三条 付款方式 / 6.1 违约责任两处）。:func:`verifyCorpusAnchor` 用与
``build_corpus._pdfPagesWith`` **同一套**归一化 + 子串命中口径回读语料，
确认锚点（页码 + 定位串）在语料中真实可核。

⚠️ 本模块只放**被金标引用的两处条款**，不是整份合同；
条款事实是**语料原文**，**业务真值仍待法务 / 合同负责人确认**（争议 Q9）。
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import DocumentSecurityLevel, DocumentStatus
from app.domain.models import DocumentCatalog

__all__ = [
    "CONTRACT_DOCUMENT_ID",
    "CONTRACT_DOCUMENT_NAME",
    "CONTRACT_DOCUMENT_TYPE",
    "CONTRACT_CORPUS_FILE",
    "CONTRACT_CLAUSE_PAYMENT",
    "CONTRACT_CLAUSE_PENALTY",
    "CONTRACT_CONFLICT_CLAUSES",
    "ClauseFact",
    "CONTRACT_CLAUSES",
    "CorpusAnchorCheck",
    "goldenIndex",
    "verifyCorpusAnchor",
    "seedContractDocument",
    "revokeContractDocument",
    "restoreContractDocument",
    "contractSearchStub",
]

#: 合同原件的文档号（= golden.json 的 ``DOC-EVAL-001``）。
CONTRACT_DOCUMENT_ID = "DOC-EVAL-001"

#: 合同原件标题（与 golden.json 的 ``title`` 一致）。
CONTRACT_DOCUMENT_NAME = "中远供应链采购合同"

#: 合同原件类型（目录闸的 ``documentTypes`` 维度）。
CONTRACT_DOCUMENT_TYPE = "CONTRACT"

#: 语料里的原文文件（仓内产物，可回查）。
CONTRACT_CORPUS_FILE = "backend/scripts/eval/corpus/contract_001.pdf"

#: 语料根目录（``backend/scripts/eval/corpus``）。
_CORPUS_DIR = Path(__file__).resolve().parents[1] / "corpus"

#: golden.json 路径（仓内产物，可回查）。
_GOLDEN_FILE = Path(__file__).resolve().parents[1] / "golden.json"

#: 第三条 付款方式（**逐字取自语料第 1 页**）⇒ 金标 ``c-002`` 的定位串。
CONTRACT_CLAUSE_PAYMENT = (
    "第三条 付款方式 买方在合同签订后 10 个工作日内支付合同总金额的 30% 作为预付款；"
    "货到验收合格后 30 个工作日内支付 60%；余款 10% 作为质保金，"
    "于质保期满后 30 日内无息支付。"
)

#: 6.1 违约责任（**逐字取自语料第 1 页**）⇒ 金标 ``c-001`` 的定位串。
CONTRACT_CLAUSE_PENALTY = (
    "第六条 违约责任 6.1 卖方逾期交货的，每逾期一日，"
    "按合同总金额的 0.3% 向买方支付逾期交货扣款（违约金），"
    "6.2 上款扣款自约定交付日次日起算，累计不超过合同总金额的 20%；"
    "逾期超过 30 日的，买方有权解除合同并要求赔偿损失。"
)

_WS_RE = re.compile(r"\s+")


@dataclass(frozen=True)
class ClauseFact:
    """一条合同条款事实（金标用例 ↔ 期望值 ↔ 定位串）。"""

    caseId: str
    goldenCaseId: str
    metric: str
    label: str
    value: float
    unit: str
    granularity: str
    page: int
    locatorAnchor: str
    question: str
    clauseText: str

    @property
    def anchor(self) -> str:
        """题库口径的**页级锚点**（``DOC-EVAL-001#p1``）。"""
        return f"{CONTRACT_DOCUMENT_ID}#p{self.page}"


#: 两道**锚点可核**的合同条款题（其余条款题见 :mod:`scripts.eval.fusion.sources`）。
CONTRACT_CLAUSES: tuple[ClauseFact, ...] = (
    ClauseFact(
        caseId="FUSION-013",
        goldenCaseId="c-001",
        metric="late_delivery_deduction_rate",
        label="逾期交货扣款比例",
        # 2027-01-01 裁定 D-03：以合同原文为准 —— 原文「合同总金额的 0.3%」⇒ 比例 0.003
        value=0.003,
        unit="比例",
        granularity="合同条款",
        page=1,
        locatorAnchor="0.3%",
        question=(
            "供应商中远供应链供应的冷轧钢板采购合同，"
            "约定逾期交货扣款比例是多少？"
        ),
        clauseText=CONTRACT_CLAUSE_PENALTY,
    ),
    ClauseFact(
        caseId="FUSION-014",
        goldenCaseId="c-002",
        metric="prepayment_rate",
        label="预付款比例",
        value=0.3,
        unit="比例",
        granularity="合同条款",
        page=1,
        locatorAnchor="30%作为预付款",
        question="冷轧钢板采购合同约定的预付款比例是多少？",
        clauseText=CONTRACT_CLAUSE_PAYMENT,
    ),
)


@dataclass(frozen=True)
class CorpusAnchorCheck:
    """语料回读结果（锚点是否**真的**在原文里）。"""

    documentId: str
    anchor: str
    goldenCaseId: str
    expectedPages: tuple[int, ...]
    locatorAnchors: tuple[str, ...]
    hitPages: tuple[int, ...]
    verified: bool
    detail: str

    def toDict(self) -> dict[str, Any]:
        return {
            "document_id": self.documentId,
            "anchor": self.anchor,
            "golden_case_id": self.goldenCaseId,
            "expected_pages": ";".join(str(p) for p in self.expectedPages),
            "locator_anchors": ";".join(self.locatorAnchors),
            "hit_pages": ";".join(str(p) for p in self.hitPages),
            "verified": self.verified,
            "detail": self.detail,
        }


def _normalize(text: str) -> str:
    """空白归一化（与 ``build_corpus._normalize`` **同口径**）。"""
    return _WS_RE.sub("", text or "")


def goldenIndex() -> dict[str, dict[str, Any]]:
    """golden.json 的用例索引（``case_id`` → 用例）。"""
    import json

    payload = json.loads(_GOLDEN_FILE.read_text(encoding="utf-8"))
    cases = payload.get("cases") or []
    return {str(case.get("id")): case for case in cases if isinstance(case, dict)}


def _pdfPageTexts(path: Path) -> list[str]:
    """PDF 逐页正文（归一化后）。"""
    import pypdf

    reader = pypdf.PdfReader(str(path))
    return [_normalize(page.extract_text() or "") for page in reader.pages]


def verifyCorpusAnchor(
    clause: ClauseFact, *, corpusDir: Path | None = None
) -> CorpusAnchorCheck:
    """回读语料：确认该题的**页级锚点 + 定位串**在原文里真实存在。

    判定口径与 ``build_corpus._pdfPagesWith`` **完全一致**
    （归一化 + 子串命中）⇒ 不另立口径，避免「同一锚点两套判定」。

    ⚠️ 金标（``golden.json``）与语料 PDF **任一缺失** ⇒ ``verified=False``
    （**不当作可核**）。
    """
    index = goldenIndex()
    goldenCase = index.get(clause.goldenCaseId)
    if goldenCase is None:
        return CorpusAnchorCheck(
            documentId=CONTRACT_DOCUMENT_ID,
            anchor=clause.anchor,
            goldenCaseId=clause.goldenCaseId,
            expectedPages=(),
            locatorAnchors=(),
            hitPages=(),
            verified=False,
            detail=f"golden.json 无用例 {clause.goldenCaseId} ⇒ 锚点不可核",
        )
    expectedDocuments = tuple(
        str(item) for item in (goldenCase.get("expectedDocuments") or [])
    )
    expectedPages = tuple(int(p) for p in (goldenCase.get("expectedPages") or []))
    locators = tuple(str(item) for item in (goldenCase.get("locatorAnchors") or []))
    if CONTRACT_DOCUMENT_ID not in expectedDocuments:
        return CorpusAnchorCheck(
            documentId=CONTRACT_DOCUMENT_ID,
            anchor=clause.anchor,
            goldenCaseId=clause.goldenCaseId,
            expectedPages=expectedPages,
            locatorAnchors=locators,
            hitPages=(),
            verified=False,
            detail=f"金标 {clause.goldenCaseId} 的期望文档不含 {CONTRACT_DOCUMENT_ID}",
        )
    root = corpusDir or _CORPUS_DIR
    corpusPath = root / "contract_001.pdf"
    if not corpusPath.is_file():
        return CorpusAnchorCheck(
            documentId=CONTRACT_DOCUMENT_ID,
            anchor=clause.anchor,
            goldenCaseId=clause.goldenCaseId,
            expectedPages=expectedPages,
            locatorAnchors=locators,
            hitPages=(),
            verified=False,
            detail=f"语料缺失：{corpusPath.name} ⇒ 锚点不可核",
        )
    pageTexts = _pdfPageTexts(corpusPath)
    normalizedLocators = [_normalize(item) for item in locators]
    hitPages = tuple(
        index + 1
        for index, text in enumerate(pageTexts)
        if any(anchor in text for anchor in normalizedLocators)
    )
    pageOk = clause.page in expectedPages and clause.page in hitPages
    detail = (
        f"金标页 {expectedPages} / 语料命中页 {hitPages}；定位串 {locators}"
        if pageOk
        else (
            f"金标页 {expectedPages} 与语料命中页 {hitPages} 不含第 {clause.page} 页"
            f"（定位串 {locators}）⇒ 锚点不可核"
        )
    )
    return CorpusAnchorCheck(
        documentId=CONTRACT_DOCUMENT_ID,
        anchor=clause.anchor,
        goldenCaseId=clause.goldenCaseId,
        expectedPages=expectedPages,
        locatorAnchors=locators,
        hitPages=hitPages,
        verified=pageOk,
        detail=detail,
    )


async def seedContractDocument(
    session: AsyncSession, *, effectiveDate: Any = None
) -> str:
    """播种合同原件目录行（幂等）；返回文档号。"""
    existing = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == CONTRACT_DOCUMENT_ID
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        existing = DocumentCatalog(
            document_id=CONTRACT_DOCUMENT_ID,
            document_name=CONTRACT_DOCUMENT_NAME,
            document_type=CONTRACT_DOCUMENT_TYPE,
            version="v1.0",
            status=DocumentStatus.ACTIVE,
            security_level=DocumentSecurityLevel.L1,
            effective_date=effectiveDate,
            content_hash="v152-int03-contract-doc-eval-001",
            ai_context_enabled=True,
            ai_context_note="V1.5.2 INT-03 评测夹具（语料 contract_001.pdf 第 1 页）",
        )
        session.add(existing)
        await session.commit()
    return CONTRACT_DOCUMENT_ID


async def revokeContractDocument(session: AsyncSession, *, note: str) -> None:
    """撤销合同原件（``ai_context_enabled=False``）——**运营人工口径**。"""
    row = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == CONTRACT_DOCUMENT_ID
            )
        )
    ).scalar_one()
    row.ai_context_enabled = False
    row.ai_context_note = note
    await session.commit()


async def restoreContractDocument(session: AsyncSession) -> None:
    """恢复合同原件的可检索状态（回退演练用）。"""
    row = (
        await session.execute(
            select(DocumentCatalog).where(
                DocumentCatalog.document_id == CONTRACT_DOCUMENT_ID
            )
        )
    ).scalar_one()
    row.ai_context_enabled = True
    row.ai_context_note = "V1.5.2 INT-03 评测夹具（已恢复）"
    await session.commit()


def _hit(chunkText: str) -> dict[str, Any]:
    """一条命中（形状与 ``RagService.searchDocuments`` 一致）。

    ``page_number=1``：两条条款逐字取自语料第 1 页（金标 c-001/c-002
    ``expectedPages=[1]``）⇒ 生产证据装配产出**页级**引用锚点
    ``DOC-EVAL-001#p1``（C03 引用定位契约；此前缺该字段 ⇒ 只能文档级）。
    """
    return {
        "document_id": CONTRACT_DOCUMENT_ID,
        "chunk_text": chunkText,
        "chunk_sequence": 0,
        "distance": 0.2,
        "score": 0.8,
        "document_name": CONTRACT_DOCUMENT_NAME,
        "page_number": 1,
    }


#: **冲突副本**的条款（**故意与题库真值相左**）——用于「口径冲突」场景。
#:
#: ⚠️ 这是**评测场景副本**（与 :data:`CONFLICT_SNIPPET` 同构）：它让
#: 「文档口径 vs 题库真值」的冲突成为**可观测**的场景，而不是悄悄通过。
CONTRACT_CONFLICT_CLAUSES: tuple[str, ...] = (
    "第三条 付款方式 买方在合同签订后 10 个工作日内支付合同总金额的 20% 作为预付款；"
    "货到验收合格后 30 个工作日内支付 70%；余款 10% 作为质保金。",
    "第六条 违约责任 6.1 卖方逾期交货的，每逾期一日，"
    "按合同总金额的 0.5% 向买方支付逾期交货扣款（违约金）。",
)


def contractSearchStub(*, conflicting: bool = False):
    """确定性检索替身（**只替换向量召回**）。

    返回**两条 chunk**（付款条款 / 违约条款），都来自语料第 1 页 ⇒
    目录闸（状态 / ``ai_context_enabled`` / 生效期 / 密级）与证据装配
    全部由生产码完成 ⇒ 撤权后该文档**不会**进入答案 prompt。

    ``conflicting=True`` ⇒ 返回**冲突副本**（数值与题库真值相左）。
    """
    chunks = (
        list(CONTRACT_CONFLICT_CLAUSES)
        if conflicting
        else [clause.clauseText for clause in CONTRACT_CLAUSES]
    )

    async def _search(
        self: Any,
        query_text: str,
        *,
        security_level: str | None = None,
        user: Any = None,
        top_k: int = 5,
        session: Any = None,
        document_type: str | None = None,
        document_ids: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        del self, query_text, security_level, user, top_k, session
        del document_type, document_ids
        return [_hit(chunk) for chunk in chunks]

    return _search
