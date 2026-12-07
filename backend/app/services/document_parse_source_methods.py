"""逐页来源四态词表（批 5b；生产侧与产物侧共用一份定义）。

**为什么独立成模块**：``document_parser_routing``（生产侧产出逐页证据）与
``document_artifact_service``（产物侧统计 coverage）都需要同一份四态字面量。
两处各写一份必然漂移（改了一边另一边静默失配 ⇒ coverage 四态之和 ≠ 页数）。

**零依赖**：本模块不 import 任何业务模块（无 DB / MinIO / httpx / ORM）⇒ 产物侧
（``document_artifact_service``）可安全 import 而不破坏「纯函数、可单测」的边界。

四态语义（与 ``document_parser_routing`` 的写入端逐字一致）：

- ``text_layer``：该页有文字层，直接抽取（零引擎调用）
- ``engine_ocr``：该页无文字层，由 sidecar OCR 产出（含「有图无文」的图片页）
- ``failed``：该页超时/空块，明示失败，不冒充
- ``tesseract_fallback``：sidecar 整体不可达 ⇒ 整档降级现有 pytesseract 路径
"""

from __future__ import annotations

#: 文字层页直接抽取（零引擎调用）
SOURCE_METHOD_TEXT_LAYER = "text_layer"
#: 无文字层页由 sidecar OCR 产出
SOURCE_METHOD_ENGINE_OCR = "engine_ocr"
#: 单页超时/空块（明示失败，不冒充）
SOURCE_METHOD_FAILED = "failed"
#: sidecar 整体不可达 ⇒ 整档降级现有 pytesseract 路径
SOURCE_METHOD_TESSERACT_FALLBACK = "tesseract_fallback"

#: 四态全集（逐页证据的合法取值；产物侧据此把未知来源归入 failed）
SOURCE_METHODS: tuple[str, ...] = (
    SOURCE_METHOD_TEXT_LAYER,
    SOURCE_METHOD_ENGINE_OCR,
    SOURCE_METHOD_FAILED,
    SOURCE_METHOD_TESSERACT_FALLBACK,
)
