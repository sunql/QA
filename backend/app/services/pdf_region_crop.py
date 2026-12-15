"""PDF 区域裁剪（P0-03.T03）：把原页的一个区域裁成独立 PDF 页，供引擎 OCR。

**为什么不能直接用 pypdf 的 cropbox**
1. ``/Rotate`` 是**显示属性**：pypdfium2（sidecar 的渲染器）按 ``/Rotate`` 旋转，
   但 pypdf 的 ``cropbox`` 在**未旋转的用户空间**。⇒ 直接设 cropbox 裁出来的
   区域和用户在 PDF 阅读器里看到的区域**不是同一块**。
2. 引擎返回的 bbox 是相对**渲染后页面**的 0..1 ⇒ 必须有一份「渲染坐标系 ↔
   原页坐标系」的确定映射。

**本模块的做法（旋转烘焙）**
先把每一页的 ``/Rotate`` **烘焙进内容**（``transfer_rotation_to_content``）：
内容被真正旋转、``/Rotate`` 归零、mediabox 变成旋转后的尺寸。烘焙后
**用户空间 == 显示空间** ⇒ 区域框在两套坐标里含义一致，裁剪即「按同一坐标
切矩形」。

实测（本仓实测记录，见归档 verification.md）：
- 旋转 90° 的页烘焙前后 **渲染像素逐点相同**（差异像素 0）；
- 烘焙后 pdfplumber 报告的页宽高与渲染图尺寸一致。

**裁剪方式**：用 ``merge_translated_page`` 把原页内容平移到新页原点，
而不是设 cropbox —— 这样新页尺寸 = 区域尺寸、内容恰在原点，引擎拿到的 bbox
就是「相对区域」的 0..1，与 :func:`pdf_region_router.mapEngineBboxToPage`
的逆变换严格对应。
"""

from __future__ import annotations

from dataclasses import dataclass

from app.services.pdf_region_router import RegionBox


@dataclass(frozen=True)
class RegionCrop:
    """一次区域裁剪的产物与坐标元数据。

    - ``pageNo``：原 PDF 页号（1-based，对外口径）。
    - ``box``：区域在**原页**的归一化框（0..1，左上原点）。
    - ``pdfBytes``：裁剪后的单页 PDF（引擎可直接解析）。
    """

    pageNo: int
    box: RegionBox
    pdfBytes: bytes


def bakePageRotations(pdfBytes: bytes) -> bytes:
    """把每页的 ``/Rotate`` 烘焙进内容，返回新 PDF 字节。

    - 无旋转的页原样保留（内容流不变 ⇒ 体积不变）。
    - 烘焙后 ``/Rotate`` 归零、mediabox = 旋转后尺寸 ⇒ **用户空间 == 显示空间**。
    - 任何一步失败 ⇒ 抛异常（调用方决定降级；**不返回半成品**）。
    """

    import io

    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(pdfBytes))
    # **clone_from + 改 writer 的页**：未挂到 writer 的页调 ``replace_contents()``
    # 已被 pypdf 标注为「不可靠」且将在 7.0 移除；挂载后再改则走正式路径。
    writer = pypdf.PdfWriter(clone_from=reader)
    for index in range(len(writer.pages)):
        page = writer.pages[index]
        if page.get("/Rotate"):
            page.transfer_rotation_to_content()
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def cropRegionToPdf(pdfBytes: bytes, pageNo: int, box: RegionBox) -> bytes:
    """把原 PDF 第 ``pageNo`` 页的 ``box`` 区域裁成单页 PDF 字节。

    ``box`` 是**归一化**框（0..1，左上原点）。调用方应先对整份 PDF 做
    :func:`bakePageRotations`，使坐标在两套空间里含义一致。

    Raises:
        ValueError: 页号越界。
    """

    import io

    import pypdf

    reader = pypdf.PdfReader(io.BytesIO(pdfBytes))
    if pageNo < 1 or pageNo > len(reader.pages):
        raise ValueError(
            f"page {pageNo} out of range [1, {len(reader.pages)}]"
        )
    sourcePage = reader.pages[pageNo - 1]
    pageWidth = float(sourcePage.mediabox.width)
    pageHeight = float(sourcePage.mediabox.height)

    # 归一化（左上原点）⇒ 用户空间（PDF 原点左下）。
    x0 = box.x0 * pageWidth
    x1 = box.x1 * pageWidth
    y0 = pageHeight - box.y1 * pageHeight
    y1 = pageHeight - box.y0 * pageHeight
    cropWidth = max(0.0, x1 - x0)
    cropHeight = max(0.0, y1 - y0)
    if cropWidth <= 0 or cropHeight <= 0:
        raise ValueError(f"degenerate region on page {pageNo}: {box.asTuple()}")

    writer = pypdf.PdfWriter()
    cropped = writer.add_blank_page(width=cropWidth, height=cropHeight)
    cropped.merge_translated_page(sourcePage, -x0, -y0)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def cropRegions(
    pdfBytes: bytes,
    regions: list[tuple[int, RegionBox]],
) -> list[RegionCrop]:
    """批量裁剪多个（页号, 区域）对。

    **先整体烘焙旋转再裁**：一次烘焙 ⇒ 所有区域坐标同源，避免逐页烘焙导致
    同一份 PDF 的不同页坐标系不一致。
    """

    baked = bakePageRotations(pdfBytes)
    return [
        RegionCrop(
            pageNo=pageNo,
            box=box,
            pdfBytes=cropRegionToPdf(baked, pageNo, box),
        )
        for pageNo, box in regions
    ]


def buildRegionCropPdf(
    pdfBytes: bytes,
    regions: list[tuple[int, RegionBox]],
) -> tuple[bytes, list[RegionBox]]:
    """把所有区域裁到**一份**多页 PDF（每区域一页），供引擎一次调用解析。

    引擎的页预算（单页超时 / 整档超时 / 页数上限）按页计 ⇒ 合成一份多页
    PDF 恰好让既有预算语义继续生效：第 k 页 = 第 k 个区域。

    Returns:
        ``(裁剪PDF字节, 与裁剪PDF页序一致的区域框列表)``。第 k 个区域
        （1-based）对应该列表的第 k-1 项。
    """

    import io

    import pypdf

    if not regions:
        raise ValueError("regions must not be empty")

    baked = bakePageRotations(pdfBytes)
    reader = pypdf.PdfReader(io.BytesIO(baked))
    writer = pypdf.PdfWriter()
    boxes: list[RegionBox] = []
    for pageNo, box in regions:
        _addCroppedPage(writer, reader.pages[pageNo - 1], box)
        boxes.append(box)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue(), boxes


def _addCroppedPage(
    writer: object,
    sourcePage: object,
    box: RegionBox,
) -> None:
    """往 ``writer`` 里加一页「区域尺寸、内容落在原点」的裁剪页。

    **必须直接在目标 writer 上建页**：跨 writer 搬运页对象会丢资源/产生
    不可靠的深拷贝（pypdf 对未挂载页的 ``replace_contents()`` 已标注将在
    7.0 移除且「已被证明不可靠」）。
    """

    pageWidth = float(sourcePage.mediabox.width)  # type: ignore[attr-defined]
    pageHeight = float(sourcePage.mediabox.height)  # type: ignore[attr-defined]

    # 归一化（左上原点）⇒ 用户空间（PDF 原点左下）。
    x0 = box.x0 * pageWidth
    x1 = box.x1 * pageWidth
    y0 = pageHeight - box.y1 * pageHeight
    y1 = pageHeight - box.y0 * pageHeight
    cropWidth = max(0.0, x1 - x0)
    cropHeight = max(0.0, y1 - y0)
    if cropWidth <= 0 or cropHeight <= 0:
        raise ValueError(f"degenerate region: {box.asTuple()}")

    cropped = writer.add_blank_page(width=cropWidth, height=cropHeight)
    cropped.merge_translated_page(sourcePage, -x0, -y0)
