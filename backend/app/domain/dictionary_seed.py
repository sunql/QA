"""文档类型字典的**种子数据单一事实源**（SSOT，2026-12-02）。

为什么单独一个模块：12 项文档类型既写在**迁移 0187** 里，又需要能被
**可重跑的 seed 脚本**（`scripts/seed_document_type_dictionary.py`）与
**集成测试夹具**复用。两处各写一份 12 项 ⇒ 迟早漂移（新增一项只改了一处，
前端下拉与后端字典就对不上）。故把「数据 + 插入语句」都收在这里，
迁移与脚本都从这里 import。

本模块**纯常量、零副作用**：不 import ORM、不读配置、不碰 DB ⇒
alembic 迁移文件可以安全 import（迁移是唯一必须在 DB 尚未建表时也能跑的路径）。

12 项与 `frontend/src/types/document.ts` 的 `DOCUMENT_TYPE_OPTIONS` **逐字一致**
（含中文名「8D 报告」「质量协议」等）；`sort_order` 间隔 10，便于新增项插中间。
"""

from __future__ import annotations

#: 文档类型字典的 dict_type 值
DOCUMENT_TYPE_DICT = "DOCUMENT_TYPE"

#: 字典类型行的显示名
DOCUMENT_TYPE_DICT_NAME = "文档类型"

#: 字典类型行的说明
DOCUMENT_TYPE_DICT_DESCRIPTION = (
    "作业指导书/合同/报告等文档的运行时类型字典（12 种）"
)

#: 12 项文档类型种子：`(item_code, item_name, sort_order)`
DOCUMENT_TYPE_ITEMS: tuple[tuple[str, str, int], ...] = (
    ("CONTRACT", "合同", 10),
    ("8D_REPORT", "8D 报告", 20),
    ("AUDIT_REPORT", "审计报告", 30),
    ("SPEC", "规格书", 40),
    ("SOP", "SOP", 50),
    ("QUALITY_AGREEMENT", "质量协议", 60),
    ("INSPECTION_SPEC", "检验规范", 70),
    ("REMEDIATION_REPORT", "整改报告", 80),
    ("PURCHASE_SPEC", "采购规格", 90),
    ("MEETING_MINUTES", "会议纪要", 100),
    ("SAFETY_SHEET", "安全数据表", 110),
    ("OTHER", "其他", 120),
)

#: 期望的文档类型种子条数（fail-fast 校验用）
EXPECTED_DOCUMENT_TYPE_ITEM_COUNT = len(DOCUMENT_TYPE_ITEMS)

# ---------------------------------------------------------------------------
# 插入语句（迁移与 seed 脚本共用 ⇒ 幂等语义逐字一致）
# ---------------------------------------------------------------------------

#: 字典类型行插入（insert-if-absent：冲突即 DO NOTHING，不覆盖既有行）
DICTIONARY_TYPE_INSERT_SQL = (
    "INSERT INTO system_dictionary "
    "(dict_type, dict_name, description, enabled) "
    "VALUES (:dict_type, :dict_name, :description, TRUE) "
    "ON CONFLICT (dict_type) DO NOTHING"
)

#: 字典项插入（insert-if-absent：依赖 `uq_dictionary_item_code` 唯一约束）
DICTIONARY_ITEM_INSERT_SQL = (
    "INSERT INTO system_dictionary_item "
    "(dict_type, item_code, item_name, sort_order, enabled) "
    "VALUES (:dict_type, :item_code, :item_name, :sort_order, TRUE) "
    "ON CONFLICT (dict_type, item_code) DO NOTHING"
)
