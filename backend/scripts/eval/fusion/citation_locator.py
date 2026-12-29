"""V1.0 A03 · 引用位置/版本契约的**评测侧消费**（O-5 / O-10）。

上游（C03）在 ``document_search.buildDocumentEvidence`` 里把命中转成
``KnowledgeEvidenceRead``：

- ``ref`` 页级优先：``DOC-EVAL-001#p1``；页码未知 ⇒ 文档级 ``DOC-EVAL-001``
  （**不猜页**）；
- ``sourceRef.page`` / ``sourceRef.chunkId`` + 版本维度
  ``versionId`` / ``parseRunId`` / ``blockIds``（v2 检索带版本时；v1 为
  ``None`` / ``()`` ⇒ **版本未知**，不回落到最新版）。

评测运行链只做**被动消费**（不猜页、不补版本）：

1. 证据 ``ref`` 已是页级 ⇒ 原样保留；
2. ``ref`` 仍是文档级但 ``sourceRef.page`` 有真实页码 ⇒ 组装 ``DOC#pN``；
3. 页码缺失 / 非法哨兵（``<=0``）⇒ 保持文档级（**不猜页**）；
4. 版本字段缺省 ⇒ 记为 ``unknown``（**不**当作最新版）。

这样在 C03 合入后无需再改评测侧即可产出页/版本级引用；C03 未合入时
``sourceRef.page`` 尚未回填 ⇒ 行为退化为文档级（与既有 24/32 一致），
不会伪造页级锚点。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

__all__ = [
    "PAGE_ANCHOR_SEPARATOR",
    "VERSION_UNKNOWN",
    "EvidenceCitationLocator",
    "anchorRef",
    "evidenceLocators",
    "injectedCitationRefs",
    "locatorVersionLabel",
    "versionKey",
]

#: 页级锚点分隔符（与题库 ``citation_locator`` / C03 契约一致）。
PAGE_ANCHOR_SEPARATOR = "#p"

#: 版本未知标记（v1 检索 / 字段缺省 ⇒ 明确未知，不回落最新版）。
VERSION_UNKNOWN = "unknown"


def _cleanText(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


def _asPositiveInt(value: object) -> int | None:
    """页码规范化：仅接受正整数；``-1``/0/缺失 ⇒ ``None``（不猜页）。"""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        return parsed if parsed > 0 else None
    return None


def _field(container: object, name: str) -> Any:
    """兼容对象属性（snake_case）与 dict（snake/camel）两种形态。"""
    if container is None:
        return None
    if isinstance(container, dict):
        if name in container:
            return container.get(name)
        camel = name.split("_")[0] + "".join(
            part.title() for part in name.split("_")[1:]
        )
        return container.get(camel)
    return getattr(container, name, None)


def _pageFromRef(ref: str) -> int | None:
    """从既有页级 ref（``DOC#p1``）解析页码；文档级 ⇒ ``None``。"""
    if PAGE_ANCHOR_SEPARATOR not in ref:
        return None
    tail = ref.split(PAGE_ANCHOR_SEPARATOR, 1)[1].strip()
    return _asPositiveInt(tail)


def anchorRef(documentId: str, page: int | None) -> str:
    """构造引用锚点：有有效页码 ⇒ ``DOC#pN``；否则文档级 ``DOC``。"""
    doc = (documentId or "").strip()
    if not doc:
        return ""
    pageNo = _asPositiveInt(page)
    if pageNo is None:
        return doc
    if PAGE_ANCHOR_SEPARATOR in doc:
        return doc  # 已是页级锚点（保留原串）
    return f"{doc}{PAGE_ANCHOR_SEPARATOR}{pageNo}"


@dataclass(frozen=True, slots=True)
class EvidenceCitationLocator:
    """一条证据的引用定位（文档号 + 页 + chunk + 版本维度）。"""

    documentId: str
    ref: str
    page: int | None = None
    chunkId: str | None = None
    versionId: str | None = None
    parseRunId: str | None = None
    blockIds: tuple[str, ...] = ()

    @property
    def hasVersion(self) -> bool:
        """是否带**真实版本维度**（v2 检索）；否则版本未知。"""
        return bool(self.versionId or self.parseRunId or self.blockIds)

    @property
    def versionKey(self) -> str:
        """版本键（未知 ⇒ ``unknown``；不回落最新版）。"""
        return versionKey(self.versionId, self.parseRunId, self.blockIds)

    def toDict(self) -> dict[str, Any]:
        return {
            "document_id": self.documentId,
            "ref": self.ref,
            "page": self.page,
            "chunk_id": self.chunkId,
            "version_id": self.versionId,
            "parse_run_id": self.parseRunId,
            "block_ids": list(self.blockIds),
            "version_key": self.versionKey,
        }


def versionKey(
    versionId: str | None,
    parseRunId: str | None,
    blockIds: tuple[str, ...] = (),
) -> str:
    """版本键（稳定、可比较；缺省 ⇒ ``unknown``）。"""
    if not (versionId or parseRunId or blockIds):
        return VERSION_UNKNOWN
    parts = [f"version={versionId or '-'}", f"parse={parseRunId or '-'}"]
    if blockIds:
        parts.append("blocks=" + ",".join(sorted(blockIds)))
    return "|".join(parts)


def locatorFromEvidence(evidence: Any) -> EvidenceCitationLocator:
    """``KnowledgeEvidenceRead``（或同形对象）⇒ 引用定位。"""
    rawRef = _cleanText(_field(evidence, "ref"))
    sourceRef = _field(evidence, "source_ref")
    documentId = _cleanText(_field(sourceRef, "document_id")) or (
        rawRef.split("#", 1)[0].strip() if rawRef else ""
    )
    page = _asPositiveInt(_field(sourceRef, "page"))
    if page is None:
        page = _pageFromRef(rawRef)
    ref = (
        rawRef
        if rawRef and PAGE_ANCHOR_SEPARATOR in rawRef
        else anchorRef(documentId, page)
    )
    chunkId = _cleanText(_field(sourceRef, "chunk_id")) or None
    versionId = _cleanText(_field(sourceRef, "version_id")) or None
    parseRunId = _cleanText(_field(sourceRef, "parse_run_id")) or None
    rawBlocks = _field(sourceRef, "block_ids") or ()
    blockIds = tuple(
        sorted(
            {
                str(item).strip()
                for item in rawBlocks
                if isinstance(item, (str, int)) and str(item).strip()
            }
        )
    )
    return EvidenceCitationLocator(
        documentId=documentId,
        ref=ref,
        page=page,
        chunkId=chunkId,
        versionId=versionId,
        parseRunId=parseRunId,
        blockIds=blockIds,
    )


def evidenceLocators(contextResult: Any) -> tuple[EvidenceCitationLocator, ...]:
    """从 ``DocumentContextResult`` 的实际检索证据提取定位（去重保序）。"""
    retrieval = getattr(contextResult, "retrieval", None)
    evidence = getattr(retrieval, "evidence", None) or ()
    seen: set[str] = set()
    locators: list[EvidenceCitationLocator] = []
    for item in evidence:
        locator = locatorFromEvidence(item)
        if not locator.documentId and not locator.ref:
            continue
        key = f"{locator.ref}|{locator.versionKey}|{locator.chunkId or ''}"
        if key in seen:
            continue
        seen.add(key)
        locators.append(locator)
    return tuple(locators)


def injectedCitationRefs(contextResult: Any) -> tuple[str, ...]:
    """文档依据里实际注入的引用（页级优先；无页码 ⇒ 文档级）。

    与既有 ``_injectedRefs`` 同源（同一份 ``retrieval.evidence``），
    只是把 ``sourceRef.page`` 纳入锚点（C03 契约），避免生产已给页码时
    评测侧仍只按文档级引用。
    """
    refs: list[str] = []
    for locator in evidenceLocators(contextResult):
        ref = locator.ref
        if ref and ref not in refs:
            refs.append(ref)
    return tuple(refs)


def locatorVersionLabel(locator: EvidenceCitationLocator) -> str:
    """版本审计标签（写进主记录 ``retrieval_versions``）。"""
    suffix = locator.versionKey
    if locator.chunkId:
        suffix = f"{suffix}|chunk={locator.chunkId}"
    return f"{locator.ref}@{suffix}"
