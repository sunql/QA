"""**禁止删除菜单/授权行**的源码守卫（2026-12-16 事故后加）。

事故：排查菜单守卫红时跑了一个「按当前种子清单清理不在清单里的行」的临时脚本，
把用户在「菜单管理」里自定义的分区/条目删了；而
``menu_config.parent_id`` 与 ``permission_grant.menu_code`` 的外键都是
**ON DELETE CASCADE** ⇒ 连同子项与授权一起消失，**且没有备份可还原**。

根因不在 SQL，在**认知**：菜单遵循 **UI 优先策略**（用户在 UI 里的自定义
本就不在种子清单里），任何「以清单为准清理多出来的行」的动作都是错的。

本守卫把这条认知固化成机器可验的断言：

- ``backend/scripts/**``：不得出现对 ``menu_config`` / ``permission_grant``
  的删除（ORM ``delete(...)`` 或原生 SQL 都算）——脚本是「批量改库」的高危面。
- ``backend/app/**``（不含 ``app/tests``）：不得出现
  ``DELETE FROM menu_config / permission_grant`` 原生 SQL（ORM 的
  ``delete(PermissionGrant).where(subject_...)`` 是**授权页的既定 set-replace**，
  合法，不拦）。

守卫本身也要被守卫：``test_guard_detects_synthetic_raw_sql_delete`` 用合成源码
证明它**能**报出来（否则恒返回 [] 的实现会让全树断言永远静默通过）。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

from app import __file__ as appInitFile

_BACKEND_DIR = Path(appInitFile).resolve().parents[1]
_REPO_DIR = _BACKEND_DIR.parent
_SCRIPTS_DIR = _BACKEND_DIR / "scripts"
_APP_DIR = _BACKEND_DIR / "app"
#: 仓库根的运维脚本目录（.sh / .py 混合）——事故脚本也可能落在这里
_ROOT_SCRIPTS_DIR = _REPO_DIR / "scripts"

#: 受保护的表（删除它们 = 破坏用户的自定义菜单）
PROTECTED_TABLES = ("menu_config", "permission_grant")

#: ORM 模型名 → 受保护表
_MODEL_TO_TABLE = {
    "MenuConfig": "menu_config",
    "PermissionGrant": "permission_grant",
}

_RAW_DELETE_RE = re.compile(
    r"delete\s+from\s+(" + "|".join(PROTECTED_TABLES) + r")\b",
    re.IGNORECASE,
)

#: 允许出现删除的路径片段（测试夹具会清空测试库；守卫自身要能表达反例）
_ALLOWED_SUBSTRINGS = (
    "app/tests/",
    "test_menu_config_delete_guard.py",
)


def _iterSources(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if p.is_file())


def _iterScripts(root: Path) -> list[Path]:
    """运维脚本：``.py`` 与 ``.sh`` 都看（事故脚本可能是任一种）。"""
    out: list[Path] = []
    for pattern in ("*.py", "*.sh"):
        out.extend(p for p in root.rglob(pattern) if p.is_file())
    return sorted(out)


def _isAllowed(path: Path) -> bool:
    posix = path.as_posix()
    return any(marker in posix for marker in _ALLOWED_SUBSTRINGS)


def _rawDeleteTables(source: str) -> set[str]:
    """源码里原生 SQL ``DELETE FROM <受保护表>`` 涉及的表。"""
    found: set[str] = set()
    for match in _RAW_DELETE_RE.finditer(source):
        found.add(match.group(1).lower())
    return found


def _ormDeleteTables(tree: ast.AST) -> set[str]:
    """源码里 ORM ``delete(MenuConfig)`` / ``delete(PermissionGrant)`` 涉及的表。"""
    found: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if name != "delete" or not node.args:
            continue
        target = node.args[0]
        if isinstance(target, ast.Name):
            found.add(target.id) if target.id in _MODEL_TO_TABLE else None
        elif isinstance(target, ast.Attribute) and target.attr in _MODEL_TO_TABLE:
            found.add(target.attr)
    return {_MODEL_TO_TABLE[model] for model in found}


def _scanFile(path: Path) -> set[str]:
    """返回该文件里「删除受保护表」的表名集合。"""
    source = path.read_text(encoding="utf-8")
    try:
        tree = ast.parse(source)
    except SyntaxError:  # pragma: no cover —— 语法错误由 ruff/pytest 其它用例兜底
        return set()
    return _rawDeleteTables(source) | _ormDeleteTables(tree)


def _violations(root: Path, *, includeOrm: bool) -> list[str]:
    problems: list[str] = []
    for path in _iterSources(root):
        if _isAllowed(path):
            continue
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source)
        except SyntaxError:  # pragma: no cover
            continue
        tables = _rawDeleteTables(source)
        if includeOrm:
            tables |= _ormDeleteTables(tree)
        for table in sorted(tables):
            problems.append(f"{path.relative_to(_BACKEND_DIR)}: 删除受保护表 {table}")
    return problems


def test_scripts_never_delete_menu_or_grant_rows() -> None:
    """``backend/scripts/**`` 不得删除 menu_config / permission_grant。

    离线脚本是「批量改库」的高危面：种子是 **insert-only**（``on_conflict_do_nothing``），
    用户的自定义行不在种子清单里 ⇒ 以清单为准做清理 = 删用户数据。
    """
    problems = _violations(_SCRIPTS_DIR, includeOrm=True)
    assert problems == [], "离线脚本不得删除菜单/授权行：\n" + "\n".join(problems)


def test_app_code_has_no_raw_sql_delete_on_menu_or_grant() -> None:
    """``backend/app/**``（不含测试）不得出现原生 ``DELETE FROM menu_config``。

    ORM 的 ``delete(PermissionGrant).where(subject_type=..., subject_id=...)``
    是**授权页的既定 set-replace**（``PermissionService.replaceGrants``），
    合法 ⇒ 本守卫只拦原生 SQL 与 scripts 里的 ORM 批量删除。
    """
    problems = _violations(_APP_DIR, includeOrm=False)
    assert problems == [], "应用代码不得用原生 SQL 删除菜单/授权行：\n" + "\n".join(problems)


def test_root_ops_scripts_never_delete_menu_or_grant_rows() -> None:
    """仓库根 ``scripts/**``（``.sh`` / ``.py``）不得删除菜单/授权行。

    事故脚本最初就是临时落在仓库脚本目录里的 ⇒ 这一层也要兜住。
    """
    if not _ROOT_SCRIPTS_DIR.is_dir():
        return
    problems: list[str] = []
    for path in _iterScripts(_ROOT_SCRIPTS_DIR):
        if _isAllowed(path):
            continue
        source = path.read_text(encoding="utf-8", errors="replace")
        for table in sorted(_rawDeleteTables(source)):
            problems.append(f"{path.relative_to(_REPO_DIR)}: 删除受保护表 {table}")
    assert problems == [], "运维脚本不得删除菜单/授权行：\n" + "\n".join(problems)


def test_guard_detects_synthetic_raw_sql_delete() -> None:
    """守卫自证：合成源码里的原生 DELETE 必须被抓到（防空集假绿）。"""
    synthetic = "UPDATE x SET y = 1; DELETE FROM menu_config WHERE code = 'x';"
    assert _rawDeleteTables(synthetic) == {"menu_config"}
    assert _rawDeleteTables("DELETE FROM permission_grant;") == {"permission_grant"}
    assert _rawDeleteTables("DELETE FROM kpi_catalog;") == set()


def test_guard_detects_synthetic_orm_delete() -> None:
    """守卫自证：ORM ``delete(MenuConfig)`` 也能被 AST 抓到。"""
    tree = ast.parse("from sqlalchemy import delete\ndelete(MenuConfig)\n")
    assert _ormDeleteTables(tree) == {"menu_config"}
    tree2 = ast.parse("from sqlalchemy import delete\ndelete(PermissionGrant)\n")
    assert _ormDeleteTables(tree2) == {"permission_grant"}
    tree3 = ast.parse("from sqlalchemy import delete\ndelete(KpiCatalog)\n")
    assert _ormDeleteTables(tree3) == set()


# ---------------------------------------------------------------------------
# NAV-04: 管理端菜单结构统一校验（纯函数，无 DB）
# ---------------------------------------------------------------------------


def _row(
    row_id: int,
    code: str,
    parent_id: int | None = None,
    path: str | None = None,
    visible: bool = True,
):
    from app.services.menu_structure import MenuRowData

    return MenuRowData(
        id=row_id,
        code=code,
        parent_id=parent_id,
        label_key=code,
        icon_code=None,
        sort_order=row_id,
        path=path,
        permission_code=None,
        roles=None,
        visible=visible,
    )


def _rules(issues) -> set[str]:
    return {issue.rule for issue in issues}


def test_validator_accepts_center_page_and_center_group_page() -> None:
    from app.services.menu_admin_validation import validateMenuTree

    centerPage = [_row(1, "center.c1"), _row(2, "item.p", 1, "/p")]
    assert validateMenuTree(centerPage) == ()

    nested = [
        _row(1, "center.c1"),
        _row(2, "group.g1", 1),
        _row(3, "item.p", 2, "/p"),
    ]
    assert validateMenuTree(nested) == ()


def test_validator_rejects_fourth_level_and_directory_at_depth_three() -> None:
    from app.services.menu_admin_validation import validateMenuTree

    nestedDir = [
        _row(1, "center.c1"),
        _row(2, "group.g1", 1),
        _row(3, "group.g2", 2),
    ]
    issues = validateMenuTree(nestedDir)
    assert "TOO_DEEP" in _rules(issues) or "DIRECTORY_DEPTH" in _rules(issues)

    fourLevel = [
        _row(1, "center.c1"),
        _row(2, "group.g1", 1),
        _row(3, "group.g2", 2),
        _row(4, "item.p", 3, "/p"),
    ]
    assert "TOO_DEEP" in _rules(validateMenuTree(fourLevel))


def test_validator_rejects_eighth_center_but_allows_legacy_roots() -> None:
    from app.services.menu_admin_validation import (
        MAX_TOP_LEVEL_CENTERS,
        validateMenuTree,
    )

    seven = [_row(i, f"center.c{i}") for i in range(1, 8)]
    assert validateMenuTree(seven) == ()
    withLegacy = seven + [_row(8, "section.legacy"), _row(9, "ontologycon")]
    assert validateMenuTree(withLegacy) == ()
    eighth = seven + [_row(8, "center.c8")]
    assert "CENTER_LIMIT" in _rules(validateMenuTree(eighth))
    assert MAX_TOP_LEVEL_CENTERS == 7


def test_validator_rejects_cycle_orphan_leaf_child_invalid_path_duplicate() -> None:
    from app.services.menu_admin_validation import validateMenuTree

    cycle = [
        _row(1, "center.c1"),
        _row(2, "group.g1", 1),
        _row(3, "group.g2", 2),
    ]
    # 手工构造 2↔3 互相引用（绕过先验 id 顺序）
    cycle[1] = _row(2, "group.g1", 3)
    cycle[2] = _row(3, "group.g2", 2)
    assert "CYCLE" in _rules(validateMenuTree(cycle))

    orphan = [_row(1, "center.c1"), _row(2, "item.p", 99, "/p")]
    assert "ORPHAN" in _rules(validateMenuTree(orphan))

    leafChild = [
        _row(1, "center.c1"),
        _row(2, "item.p", 1, "/p"),
        _row(3, "item.child", 2, "/child"),
    ]
    assert "LEAF_HAS_CHILDREN" in _rules(validateMenuTree(leafChild))

    badPath = [_row(1, "center.c1"), _row(2, "item.p", 1, "no-slash")]
    assert "INVALID_PATH" in _rules(validateMenuTree(badPath))

    duplicate = [_row(1, "center.c1"), _row(2, "center.c1")]
    assert "DUPLICATE_CODE" in _rules(validateMenuTree(duplicate))


def test_validator_rejects_center_nesting_and_group_at_root() -> None:
    from app.services.menu_admin_validation import validateMenuTree

    nestedCenter = [_row(1, "center.c1"), _row(2, "center.c2", 1)]
    assert "INVALID_KIND" in _rules(validateMenuTree(nestedCenter))

    rootGroup = [_row(1, "group.g1")]
    assert "INVALID_KIND" in _rules(validateMenuTree(rootGroup))


def test_kind_and_legacy_root_helpers() -> None:
    from app.services.menu_admin_validation import (
        isLegacyRootRow,
        isTopLevelCenterRow,
        menuNodeKind,
    )

    assert menuNodeKind(None, None) == "center"
    assert menuNodeKind(None, 1) == "group"
    assert menuNodeKind("/p", 1) == "page"
    assert isLegacyRootRow(None, None, "section.aiAgent") is True
    assert isLegacyRootRow(None, None, "center.data") is False
    assert isLegacyRootRow("/p", 1, "item.chat") is False
    assert isTopLevelCenterRow(None, None, "center.data") is True
    assert isTopLevelCenterRow(None, None, "section.aiAgent") is False
