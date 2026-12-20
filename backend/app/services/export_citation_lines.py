"""V1.4 A03.03：导出件里的「引用」条目（序号 + 版本 + 授权回查入口）。

V1.3 登记的缺口 **G1**：「导出 PDF 整体丢弃引用」—— ``ChatExportTurn`` 没有
``citations`` 字段 ⇒ 导出件里：

- 没有**序号**（读者对不上正文里的 ``[n]``）；
- 没有**版本**（换版后无法判断引的是哪一版）；
- 没有**授权回查入口**（拿到 PDF 也回不到原件、更谈不上重新授权）。

本模块产出导出件里的引用行（**纯函数**，可单测）：

``[1] 合同与送货表（DOC-A03-0001）· 版本 12 · 回查：/api/v1/documents/DOC-A03-0001/source?versionId=12（需授权）``

口径
----
- **序号**取引用的 ``id``（与正文里的 ``[n]`` 同一个号 ⇒ 对得上）；
- **版本**取 ``versionId``（``document_version.id``）；**没有版本维度** ⇒
  显式写「版本未知」并注明「不得以当前版本顶替」——**不猜、不回落**；
- **授权回查入口**是**站内相对路径**（不是公开地址）：回查必须重新走
  「登录 + 密级闸 + 数据权限复核」，因此**不产生任何长期公开地址**。

⚠️ 本模块**不做权限判定**：能否回查由服务端在回查时判定（403/404）。
导出件里的路径只是「去哪里回查」，不是「已经授权」。
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "buildCitationLines",
    "citationRecheckPath",
]


def _citationVersionId(citation: dict[str, Any]) -> int | None:
    """引用 ⇒ 版本 id（camelCase 优先；非正整数 ⇒ ``None`` = 未知）。"""
    for key in ("versionId", "version_id"):
        value = citation.get(key)
        if isinstance(value, bool) or not isinstance(value, int):
            continue
        if value > 0:
            return value
    return None


def citationRecheckPath(citation: dict[str, Any]) -> str | None:
    """引用 ⇒ **站内**回查路径（版本钉住的原件入口）。

    相对路径（不是公开 URL）⇒ 读者必须回到系统内、带自己的身份重新授权；
    不产生长期公开地址。
    """
    documentId = citation.get("document_id")
    if not isinstance(documentId, str) or not documentId.strip():
        return None
    path = f"/api/v1/documents/{documentId.strip()}/source"
    versionId = _citationVersionId(citation)
    if versionId is not None:
        return f"{path}?versionId={versionId}"
    return path


def buildCitationLines(citations: list[dict[str, Any]] | None) -> list[str]:
    """引用列表 ⇒ 导出件里的引用行（**逐条独立**，不折叠）。

    ⚠️ **缺引用不补行**：没有 ``document_id`` 的引用**跳过**（而不是造一条
    无回查入口的行）—— 半条引用在导出件里只会误导读者。
    """
    lines: list[str] = []
    for index, citation in enumerate(citations or []):
        if not isinstance(citation, dict):
            continue
        path = citationRecheckPath(citation)
        if path is None:
            continue
        rawId = citation.get("id")
        ordinal = rawId if isinstance(rawId, int) and not isinstance(rawId, bool) else index + 1
        name = citation.get("document_name")
        documentLabel = (
            f"{name.strip()}（{citation.get('document_id')}）"
            if isinstance(name, str) and name.strip()
            else str(citation.get("document_id"))
        )
        versionId = _citationVersionId(citation)
        if versionId is None:
            versionLabel = "版本未知（该引用无版本维度，不得以当前版本顶替）"
        else:
            versionLabel = f"版本 {versionId}"
        lines.append(
            f"[{ordinal}] {documentLabel} · {versionLabel} · "
            f"回查：{path}（需授权）"
        )
    return lines
