"""测试夹具的**schema 契约**守卫（2026-12-12）。

**为什么需要**
------------
0133 起 `business_object.header_class_id` 是 `NOT NULL` + 唯一索引
（`uq_business_object_header_class`）。任何**直接 ORM 建 `BusinessObject`** 的
测试夹具都必须给一个 header 类 + 主域，否则：

- `NotNullViolationError` ⇒ 用例在**夹具 setup 里 ERROR** ⇒ 它**什么都没验**，
  而且在 CI 的失败集合里表现为 `ERROR`（不是 `FAILED`）——**很容易被只看
  `FAILED` 的统计漏掉**（2026-12-12 实测：本仓连续两轮的失败面统计因此漏了
  2 条，误以为「没有新红」）。

**本守卫做什么**
----------------
AST 扫描 `app/tests/**` 下所有 `BusinessObject(...)` 构造调用 ⇒ 凡是不带
`header_class_id` 关键字参数的 ⇒ 报错。

- **AST 而不是正则**：正则会命中注释与 docstring 里的示例代码（仓内多处
  docstring 写了 `BusinessObject(...)` 的示意）⇒ 假红。
- **只看关键字参数**：`header_class_id` 是关键字传参（ORM 的
  `Mapped[...]` 属性不能用位置参数传），所以判据明确。

**同类问题的推广**
----------------
本守卫是「schema 演进 ⇒ 陈旧夹具」这一类的**样板**。其它 `NOT NULL` 列演进
时，应当在这里加一条同类检查，而不是等 CI 发现。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_TESTS_ROOT = Path(__file__).resolve().parents[2] / "tests"  # backend/app/tests

#: 必须显式给出 header 类的构造目标：(类名, 必填关键字参数)。
#:
#: ⚠️ 加新条目时**同时**确认该列在 DB 侧是 NOT NULL（读对应迁移），
#: 否则这条守卫会把合法的宽松夹具判红。
#:
#: 2026-12-15（0213）：ONT-01 放开 ``business_object.header_class_id`` 可空
#: （未绑类对象样本「质量异常 NCR 无主类」）⇒ 该列不再是 NOT NULL，
#: 原 ("BusinessObject", "header_class_id") 条目已撤。守卫机制保留供后续
#: NOT NULL 列演进使用。
_REQUIRED_KEYWORDS: tuple[tuple[str, str], ...] = ()


def _businessObjectCallsWithout(tree: ast.AST) -> list[tuple[int, str]]:
    """返回 (行号, 缺失的关键字参数) 列表。"""
    missing: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        name = (
            func.attr
            if isinstance(func, ast.Attribute)
            else (func.id if isinstance(func, ast.Name) else "")
        )
        for className, keyword in _REQUIRED_KEYWORDS:
            if name != className:
                continue
            given = {kw.arg for kw in node.keywords if kw.arg}
            if keyword not in given:
                missing.append((node.lineno, keyword))
    return missing


def _testFiles() -> list[Path]:
    """扫**全部** .py（含 helper 文件，如 `_semantic_rows.py`）。

    ⚠️ 不只扫 ``test_*.py``：造数的 helper 也会直接构造 ORM 对象
    （``_semantic_rows.makeBusinessObject`` 就是）⇒ 漏掉 helper 就漏掉了
    一整条造数路径。
    """
    return sorted(_TESTS_ROOT.rglob("*.py"))


def test_scanner_finds_a_business_object_without_header_class_id(tmp_path: Path) -> None:
    """**反证**：扫描器本身必须能抓到缺失 ⇒ 否则下面那条守卫是空集恒真。

    顺带钉住「注释里的示意代码不误伤」（AST 免疫注释）。
    """
    sample = tmp_path / "sample_test.py"
    sample.write_text(
        "\n".join(
            [
                "# BusinessObject(code='X') —— 注释里的示意，不该被算",
                '"""docstring 里的 BusinessObject(code="Y") 示意，也不该被算"""',
                "def test_x():",
                "    BusinessObject(code='Z', name='z')",
            ]
        ),
        encoding="utf-8",
    )
    tree = ast.parse(sample.read_text(encoding="utf-8"))
    # 0213 后默认条目为空：本自测显式注入一条规则验证扫描器仍有效
    import app.tests.unit.test_ci_test_fixture_schema_contract as mod

    monkey = [(("BusinessObject", "header_class_id"))]
    saved = mod._REQUIRED_KEYWORDS
    mod._REQUIRED_KEYWORDS = tuple(monkey)
    try:
        missing = _businessObjectCallsWithout(tree)
    finally:
        mod._REQUIRED_KEYWORDS = saved
    assert missing == [(4, "header_class_id")], missing


def test_every_business_object_fixture_declares_its_header_class() -> None:
    """每个 `BusinessObject(...)` 夹具都必须显式给 `header_class_id`。

    漏掉 ⇒ 用例在夹具 setup 里 ERROR（NotNullViolationError）⇒ **什么都没验**，
    且在失败集合里表现为 `ERROR`（易被只看 `FAILED` 的统计漏掉）。
    """
    offenders: list[str] = []
    for path in _testFiles():
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            # 语法错误由 pytest 收集期负责；本守卫不重复报。
            continue
        for lineno, keyword in _businessObjectCallsWithout(tree):
            relPath = path.relative_to(_TESTS_ROOT.parents[1]).as_posix()
            offenders.append(f"{relPath}:{lineno} 缺 {keyword}")

    assert not offenders, (
        "这些 BusinessObject 夹具没给 header_class_id ⇒ 夹具 setup 会 "
        f"NotNullViolationError（0133 起 NOT NULL）⇒ 用例什么都没验: {offenders}"
    )


@pytest.mark.parametrize("className,keyword", _REQUIRED_KEYWORDS)
async def test_required_keyword_is_actually_not_null_in_db(className: str, keyword: str) -> None:
    """守卫的前提自检：目标列在 DB 侧确实 NOT NULL。

    若哪天该列被放宽（可空），这条守卫就失去依据 ⇒ 显式红出来提醒
    「可以撤掉这条守卫了」，而不是让它继续误伤合法的宽松夹具。
    """
    from sqlalchemy import text

    from app.tests import _pg_support

    engine = await _pg_support._newEngine()
    try:
        async with engine.connect() as conn:
            rows = (
                await conn.execute(
                    text(
                        "SELECT is_nullable FROM information_schema.columns "
                        "WHERE table_schema = 'public' AND table_name = :table "
                        "AND column_name = :column"
                    ),
                    {"table": "business_object", "column": keyword},
                )
            ).all()
    finally:
        await engine.dispose()

    assert rows, f"business_object.{keyword} 在库里不存在 ⇒ 守卫依据失效"
    assert rows[0][0] == "NO", (
        f"business_object.{keyword} 已不再是 NOT NULL（is_nullable={rows[0][0]}）"
        " ⇒ 这条守卫的依据消失，请重新评估是否还要保留"
    )
