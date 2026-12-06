"""测试夹具：用 reportlab 造多页 PDF（``None`` = 无文字层的空白页）。

**为什么不用手搓 PDF 字节**：xref 偏移量极易写错，而且写错之后 pypdf 读到的是
**0 页**而非报错 —— 测试会以「空结果」的形式静默通过。reportlab 是
``pyproject.toml`` 里已声明的正式依赖。

⚠️ **必须显式指定 CJK 字体。** reportlab 默认的 Helvetica 编不了中文，
它不报错，而是把每个汉字替换成一个豆腐块 —— pypdf 抽出来是 `■■■■■`。
于是「夹具画中文、断言比中文」两个动作互相矛盾，任何 PDF 解析用例都过不了，
而失败信息还完全指向不到字体上。``STSong-Light`` 是 reportlab 自带的 CID 字体，
不需要额外依赖或字体文件。
"""

from __future__ import annotations

import io


def makePdf(pageTexts: list[str | None]) -> bytes:
    """构造多页 PDF 字节；``pageTexts`` 的 ``None`` 项表示该页**无文字层**。

    每页都要重设字体：``showPage()`` 会重置字体状态，只在循环外设一次不够。
    """
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfgen import canvas

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))

    buf = io.BytesIO()
    canvas_ = canvas.Canvas(buf, pagesize=A4)
    for text in pageTexts:
        if text is not None:
            canvas_.setFont("STSong-Light", 14)
            canvas_.drawString(72, 720, text)
        canvas_.showPage()
    canvas_.save()
    return buf.getvalue()
