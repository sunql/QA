"""Build step 2: validate that both engine stacks actually run.

Model weights are already baked in by ``download_models.py`` (a separate,
code-independent layer).  This step feeds a blank page through both engines;
it must not need the network.  Any failure fails the build on purpose — a
green image is supposed to run offline.
"""

from __future__ import annotations

import io


def _log(message: str) -> None:
    print(f"[warmup] {message}", flush=True)


def _blankPdf() -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=595, height=842)
    buffer = io.BytesIO()
    writer.write(buffer)
    return buffer.getvalue()


def warmDocling() -> None:
    from docling.datamodel.base_models import DocumentStream, InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions, RapidOcrOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions()
    options.do_ocr = True
    options.do_table_structure = True
    options.images_scale = 2.0
    options.ocr_options = RapidOcrOptions()
    converter = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    result = converter.convert(
        DocumentStream(name="warmup.pdf", stream=io.BytesIO(_blankPdf()))
    )
    _log(f"docling warmup ok, pages={len(result.document.pages)}")


def warmPaddle() -> None:
    import numpy as np
    from paddleocr import PPStructureV3

    _log("initializing PP-StructureV3")
    pipeline = PPStructureV3(
        lang="ch",
        use_doc_orientation_classify=False,
        use_doc_unwarping=False,
        use_textline_orientation=False,
        use_seal_recognition=False,
        use_table_recognition=True,
        use_formula_recognition=False,
        use_chart_recognition=False,
        use_region_detection=False,
    )
    blank = np.full((842, 595, 3), 255, dtype=np.uint8)
    outputs = pipeline.predict(input=blank, use_table_orientation_classify=False)
    _log(f"paddle warmup ok, results={len(outputs)}")


if __name__ == "__main__":
    warmDocling()
    warmPaddle()
    _log("all engines warmed up")
