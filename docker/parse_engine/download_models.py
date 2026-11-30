"""Build step 1: download engine weights into the image (cached separately).

Kept as its own Dockerfile layer before the application code is copied, so
changing adapter code does NOT re-download the ~1GB of weights.  Downloads:
- Docling layout + TableFormer + RapidOCR (ONNX) artifacts under DOCLING_CACHE_DIR
- PaddleX layout/det/rec/table models under PADDLE_PDX_CACHE_HOME
"""

from __future__ import annotations

import os
from pathlib import Path


def _log(message: str) -> None:
    print(f"[models] {message}", flush=True)


def downloadDoclingModels() -> None:
    from docling.utils.model_downloader import download_models

    cacheDir = Path(os.environ.get("DOCLING_CACHE_DIR", "/models/docling"))
    _log(f"downloading docling models into {cacheDir}")
    download_models(
        output_dir=cacheDir / "models",
        progress=True,
        with_layout=True,
        with_tableformer=True,
        with_code_formula=False,
        with_picture_classifier=False,
        # Docling's RapidOcrOptions + artifacts_path reads OCR weights from
        # <artifacts>/RapidOcr; without them OCR fails only on scanned pages.
        with_rapidocr=True,
        with_easyocr=False,
    )


def downloadPaddleModels() -> None:
    import numpy as np
    from paddleocr import PPStructureV3

    _log("initializing PP-StructureV3 (downloads det/rec/layout/table models)")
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
    # PaddleX resolves weights lazily on first inference; a blank page forces
    # the layout/det/rec stages to materialize.
    pipeline.predict(input=blank, use_table_orientation_classify=False)
    _log("paddle models ready")


if __name__ == "__main__":
    _log(
        f"cache dirs: DOCLING_CACHE_DIR={os.environ.get('DOCLING_CACHE_DIR')} "
        f"PADDLE_PDX_CACHE_HOME={os.environ.get('PADDLE_PDX_CACHE_HOME')} "
        f"HF_ENDPOINT={os.environ.get('HF_ENDPOINT')}"
    )
    downloadDoclingModels()
    downloadPaddleModels()
    _log("all model downloads complete")
