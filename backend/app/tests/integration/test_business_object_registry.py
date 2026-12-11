"""BusinessObjectRegistry warmUp / reloadOne / isValid 集成测试。

真实 PostgreSQL（qa_metadata_test）+ 完整 API 链路。
"""
from __future__ import annotations

import pytest

from app.domain.models import BusinessObject, OntologyClass
from app.services.business_object_registry import businessObjectRegistry


async def _createHeaderClass(dbSession, name: str = "InvoiceHeader") -> int:
    """建一个测试自有 header 类，供 business_object.header_class_id 使用。

    0133 收紧 header_class_id NOT NULL + 唯一索引（uq_business_object_header_class）：
    不能复用 conftest 已 seed 的 Supplier/Receipt 等 header（会撞唯一索引），
    也不能放宽 DB 约束。
    """
    header = OntologyClass(
        class_name=name,
        source_table=f"t_{name.lower()}",
        created_by="test",
    )
    dbSession.add(header)
    await dbSession.commit()
    await dbSession.refresh(header)
    return header.id


@pytest.mark.asyncio
async def test_isValid_after_warmUp_returns_true_for_seeded_codes(dbSession) -> None:
    """warmUp 后，seed 过的 5 个 code 均 valid。

    NCR 自 0133（header_class_id NOT NULL）起不再 seed —— 它没有对应本体类，
    见 scripts/seed_business_objects.py 模块 docstring；IQC 依赖 IncomingInspection
    类，conftest 会补种。
    """
    await businessObjectRegistry.warmUp(dbSession)
    for code in ["SUPPLIER", "MATERIAL", "PO", "GR", "IQC"]:
        assert businessObjectRegistry.isValid(code), f"{code} should be valid"


@pytest.mark.asyncio
async def test_isValid_returns_false_for_unknown_code(dbSession) -> None:
    """未知 code 返回 False。"""
    await businessObjectRegistry.warmUp(dbSession)
    assert businessObjectRegistry.isValid("INVOICE") is False
    assert businessObjectRegistry.isValid("ZZZ") is False


@pytest.mark.asyncio
async def test_getAll_returns_frozenset(dbSession) -> None:
    """getAll 返回 frozenset，且包含已知 code。"""
    await businessObjectRegistry.warmUp(dbSession)
    codes = businessObjectRegistry.getAll()
    assert isinstance(codes, frozenset)
    assert "SUPPLIER" in codes


@pytest.mark.asyncio
async def test_reloadOne_adds_new_code(dbSession) -> None:
    """插入新 business_object 行后 reloadOne，isValid 对新 code 返回 True。"""
    await businessObjectRegistry.warmUp(dbSession)
    # 直接插一行（绕过 service 层）；header_class_id NOT NULL 且唯一 ⇒ 专用 header 类
    new_code = "INVOICE"
    headerClassId = await _createHeaderClass(dbSession)
    new_obj = BusinessObject(
        code=new_code,
        name="发票",
        header_class_id=headerClassId,
        primary_domain_id="PROCUREMENT",
        graph_label=None,
        description="Test invoice object",
        created_by="test",
    )
    dbSession.add(new_obj)
    await dbSession.commit()
    await businessObjectRegistry.reloadOne(dbSession, new_code)
    assert businessObjectRegistry.isValid(new_code) is True


@pytest.mark.asyncio
async def test_reloadOne_removes_deleted_code(dbSession) -> None:
    """删除 business_object 行后 reloadOne，isValid 对已删 code 返回 False。"""
    await businessObjectRegistry.warmUp(dbSession)
    # 先插再删（确保存在）；header_class_id NOT NULL 且唯一 ⇒ 专用 header 类
    new_code = "INVOICE"
    headerClassId = await _createHeaderClass(dbSession)
    new_obj = BusinessObject(
        code=new_code,
        name="发票",
        header_class_id=headerClassId,
        primary_domain_id="PROCUREMENT",
        graph_label=None,
        description="Test invoice object",
        created_by="test",
    )
    dbSession.add(new_obj)
    await dbSession.commit()
    await businessObjectRegistry.reloadOne(dbSession, new_code)
    assert businessObjectRegistry.isValid(new_code) is True
    # 删除
    row = await dbSession.get(BusinessObject, new_code)
    assert row is not None
    await dbSession.delete(row)
    await dbSession.commit()
    await businessObjectRegistry.reloadOne(dbSession, new_code)
    assert businessObjectRegistry.isValid(new_code) is False


def test_isValid_raises_runtime_error_before_warmUp() -> None:
    """未 warmUp 前调用 isValid 抛 RuntimeError。"""
    businessObjectRegistry.invalidate()
    with pytest.raises(RuntimeError, match="未 warmUp"):
        businessObjectRegistry.isValid("SUPPLIER")
