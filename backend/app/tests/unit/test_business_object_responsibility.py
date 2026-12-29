"""业务对象责任归属装配单元测试（UI-B03 · V1.3）。

覆盖：
- 空值口径（None / 纯空白 ⇒ 未填）；
- 标识解析不到实体 ⇒ **标识保留、显示名为空**（未建立关联 = 未填）；
- 头表类缺失 ⇒ 四项皆空；
- **不得使用 ``ontology_class.object_owner``**（ACL 归属，不是责任元数据）——
  用 AST 静态守卫钉住（仓库约定：守卫走 AST，不走正则）。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from app.domain.models import BusinessObject
from app.services.business_object_responsibility import (
    ResponsibilityInfo,
    _ClassResponsibility,
    _infoFor,
    _trimmed,
)

_MODULE_PATH = (
    Path(__file__).resolve().parents[2]
    / "services"
    / "business_object_responsibility.py"
)


def _bo(code: str, headerClassId: int | None) -> BusinessObject:
    return BusinessObject(
        code=code,
        name=code,
        header_class_id=headerClassId,
        primary_domain_id="PROCUREMENT",
    )


def _cls(
    classId: int,
    *,
    department: str | None = None,
    user: str | None = None,
) -> _ClassResponsibility:
    return _ClassResponsibility(department=department, user=user)


def _info(
    row: BusinessObject,
    classes: dict[int, _ClassResponsibility],
    deptNames: dict[str, str],
    userNames: dict[str, str],
) -> ResponsibilityInfo:
    return _infoFor(row, classes, deptNames, userNames)


# --- 空值口径 ---------------------------------------------------------------


@pytest.mark.parametrize("value", [None, "", "   ", "\t\n"])
def test_trimmed_treats_blank_as_missing(value: str | None) -> None:
    assert _trimmed(value) is None


def test_trimmed_strips_surrounding_whitespace() -> None:
    assert _trimmed("  procurement  ") == "procurement"


def test_is_empty_for_fully_blank_info() -> None:
    assert ResponsibilityInfo().isEmpty is True
    assert ResponsibilityInfo(department="procurement").isEmpty is False


# --- 装配口径 ----------------------------------------------------------------


def test_info_uses_header_class_responsible_fields() -> None:
    row = _bo("SUPPLIER", 3)
    classes = {3: _cls(3, department="procurement", user="CG004")}
    info = _info(row, classes, {"procurement": "采购部门"}, {"CG004": "采购CG004"})
    assert info.department == "procurement"
    assert info.departmentName == "采购部门"
    assert info.user == "CG004"
    assert info.userName == "采购CG004"


def test_info_without_header_class_is_all_null() -> None:
    info = _info(_bo("PR", None), {}, {"procurement": "采购部门"}, {})
    assert info.department is None
    assert info.departmentName is None
    assert info.user is None
    assert info.userName is None
    assert info.isEmpty is True


def test_info_with_unresolvable_identifiers_keeps_code_and_nulls_name() -> None:
    """标识解析不到实体（组织/用户被删）⇒ 标识保留、显示名为空。

    与本体类卡片视图（V1.2 §3.1）同口径：「未建立关联 ⇒ 视为未填」。
    """
    row = _bo("MATERIAL", 2)
    classes = {2: _cls(2, department="ghost_dept", user="ghost_user")}
    info = _info(row, classes, {}, {})
    assert info.department == "ghost_dept"
    assert info.departmentName is None
    assert info.user == "ghost_user"
    assert info.userName is None


def test_info_trims_whitespace_in_stored_identifiers() -> None:
    row = _bo("SUPPLIER", 3)
    classes = {3: _cls(3, department="  procurement ", user=" CG004 ")}
    info = _info(row, classes, {"procurement": "采购部门"}, {"CG004": "采购CG004"})
    assert info.department == "procurement"
    assert info.user == "CG004"


def test_info_with_header_class_but_no_responsible_metadata_is_empty() -> None:
    row = _bo("PO", 19)
    classes = {19: _cls(19)}
    info = _info(row, classes, {}, {})
    assert info.isEmpty is True


# --- 静态守卫：不得读 object_owner -----------------------------------------


def test_module_never_reads_object_owner() -> None:
    """``object_owner`` 是 ACL 归属（改责任人 = 改权限）⇒ 装配器不得引用它。

    守卫走 AST（仓库约定）：正则会误伤注释与文档字符串里的说明文字。
    """
    tree = ast.parse(_MODULE_PATH.read_text(encoding="utf-8"))
    used: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute):
            used.append(node.attr)
        elif isinstance(node, ast.Name):
            used.append(node.id)
    assert "object_owner" not in used, (
        "责任归属装配器不得引用 ontology_class.object_owner（ACL 归属列）"
    )
