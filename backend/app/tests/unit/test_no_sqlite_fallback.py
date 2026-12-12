"""Gate test: ensure no SQLite fallback exists in test fixtures.

This test enforces the project's "real PostgreSQL only" rule (CLAUDE.md core constraint #7
+ Harness/rules/测试规范.md).

**为什么用 AST 而不是 grep（2026-12-12 改）**
---------------------------------------------
原实现是 ``grep -r "sqlite" app/tests/`` + 逐行判词 ⇒ 把两类**与违规无关**的
出现也判成红：

1. **散文**（docstring / 注释里写「禁止 sqlite 内存库」）—— 恰恰是在**声明**
   禁令的那句话；
2. **反向用例**（``dialect="sqlite"``、``_pgDump("sqlite:///x.db", …)``）——
   断言的正是「sqlite 会被拒绝」。

⇒ 守卫长期在 main 上红，且每新增一个提到该词的文档/用例就再红一次（假红比
假绿更贵：它会让人开始习惯性地忽略这条守卫）。

改为 **AST 判定**：只看**真实语法节点**里的 sqlite 用法
（``import sqlite3`` / ``sqlite3.connect(...)`` / 传给
``create_engine`` 的 ``sqlite://`` DSN / ``aiosqlite`` 导入）⇒ 散文与反向
用例天然免疫，真违规（真的建了 sqlite 库）照样被抓住。

⇒ 遵循本仓既有纪律「守卫用 AST，不用正则扫字面量」
（见 memory ``qa-system-source-guard-ast-not-regex``）。

⚠️ **非空集自检**：AST 扫描器本身必须被验证能抓到真违规 ⇒
``test_scanner_detects_real_sqlite_usage`` 用临时文件做**变异反证**
（真造一个 sqlite 连接点 ⇒ 扫描器必须报出来）。
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

_TESTS_ROOT = Path(__file__).resolve().parents[2]  # backend/app/tests
_BACKEND_ROOT = Path(__file__).resolve().parents[3]  # backend/

#: 会被判成「sqlite 模块被导入」的模块名。
_SQLITE_MODULES = frozenset({"sqlite3", "aiosqlite", "pysqlite3"})

#: 会**建库**的调用名特征（传 sqlite:// DSN 给它们 ⇒ 真违规）。
#:
#: 用**模式**而不是穷举名字：本仓的建库入口既有 snake_case
#: （``create_async_engine``）也有 camelCase（``buildSessionFactory``，
#: 见 ``scripts/db_snapshot_guard.py``）⇒ 穷举必漏。
#:
#: 刻意**不含** ``db`` 之类宽泛片段：``db_snapshot_guard.pgDump(...)`` 这类
#: 「拿 DSN 传给外部命令」的调用不是建库（而且反向用例正要用它）。
#:
#: ⚠️ 但**要含** ``session``（2026-12-12 评审发现）：``sqlalchemy.orm.Session``
#: 是**真建库入口**（``Session("sqlite:///:memory:")``）⇒ 只认
#: ``sessionfactory``/``sessionmaker`` 会漏它。
def _isEngineFactory(name: str) -> bool:
    """这个函数名看起来是「建库/建会话」的入口吗？"""
    lowered = name.lower()
    return (
        "engine" in lowered
        or "sessionfactory" in lowered
        or "sessionmaker" in lowered
        or lowered == "session"  # sqlalchemy.orm.Session(...)
        or lowered.endswith("connect")
    )


def _sqliteUsageInTree(root: Path) -> list[str]:
    """扫 ``root`` 下所有 .py，返回真实 sqlite 用法（每条一行描述）。"""
    findings: list[str] = []
    for path in sorted(root.rglob("*.py")):
        findings.extend(_sqliteUsageInFile(path))
    return findings


def _sqliteUsageInFile(path: Path) -> list[str]:
    """单个文件里的真实 sqlite 用法（AST 判定，散文与反向用例免疫）。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except SyntaxError:
        # 语法错误由别的守卫（pytest 收集期）负责；本守卫不重复报。
        return []

    findings: list[str] = []
    relPath = _displayPath(path)

    # ⚠️ **DSN 存在变量里**（2026-12-12 评审发现）：最常见的写法是
    #   ``SQLITE_URL = "sqlite:///:memory:"`` 然后 ``create_engine(SQLITE_URL)``
    # ⇒ 字面量不在调用的实参里 ⇒ 只看 Call 的实参会漏。
    # ⇒ 先扫出「被赋成 sqlite DSN 的名字」，再在调用点按名字回查。
    sqliteDsnNames = _sqliteDsnAssignedNames(tree)

    for node in ast.walk(tree):
        # ① `import sqlite3` / `from sqlite3 import …` / `import aiosqlite`
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in _SQLITE_MODULES:
                    findings.append(f"{relPath}:{node.lineno}: import {alias.name}")
        elif isinstance(node, ast.ImportFrom):
            if (node.module or "").split(".")[0] in _SQLITE_MODULES:
                findings.append(
                    f"{relPath}:{node.lineno}: from {node.module} import …"
                )
        # ② `sqlite3.connect("…")` —— 直接建连接
        elif isinstance(node, ast.Call):
            func = node.func
            if isinstance(func, ast.Attribute):
                root = _rootName(func.value)
                if root in _SQLITE_MODULES and func.attr in ("connect", "Connection"):
                    findings.append(
                        f"{relPath}:{node.lineno}: {root}.{func.attr}(…) 调用"
                    )
            # ③ `create_engine("sqlite://…")` —— 传 sqlite DSN 给建库函数
            #    限定名（`sqlalchemy.create_engine(...)`）时**属性名**才是函数名
            #    ⇒ 根名与属性名都要判（`sqlalchemy.create_engine` 的根名是
            #    "sqlalchemy"，判根名会漏）。
            factoryNames = [_rootName(func)]
            if isinstance(func, ast.Attribute):
                factoryNames.append(func.attr)
            if any(_isEngineFactory(name) for name in factoryNames if name):
                # ⚠️ **位置参数与关键字参数都要看**（2026-12-12 评审发现）：
                # SQLAlchemy 的第一个形参就叫 ``url`` ⇒
                # ``create_engine(url="sqlite://…")`` 是最自然的写法，
                # 只扫 ``node.args`` 会整个漏掉。
                candidates = list(node.args) + [kw.value for kw in node.keywords]
                for arg in candidates:
                    literal = _staticStringOf(arg)
                    if literal is not None and _isSqliteDsn(literal):
                        findings.append(
                            f"{relPath}:{node.lineno}: "
                            f"{_rootName(func)}({literal!r}) 建 sqlite 库"
                        )
                    elif isinstance(arg, ast.Name) and arg.id in sqliteDsnNames:
                        findings.append(
                            f"{relPath}:{node.lineno}: "
                            f"{_rootName(func)}({arg.id}) 建 sqlite 库"
                        )
    return findings


def _staticStringOf(node: ast.AST) -> str | None:
    """取节点里的**静态字符串**（普通字面量，或 f-string 的静态片段）。

    ⚠️ f-string（``f"sqlite:///{path}"``）的静态片段足以判前缀 ⇒ 不必放弃。
    返回 None 表示「不是可静态判定的字符串」。
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if isinstance(node, ast.JoinedStr):
        return "".join(
            part.value
            for part in node.values
            if isinstance(part, ast.Constant) and isinstance(part.value, str)
        )
    return None


def _sqliteDsnAssignedNames(tree: ast.AST) -> set[str]:
    """被赋成 sqlite DSN 的变量名。

    覆盖 ``X = "sqlite://…"`` 与 ``X = f"sqlite:///{path}"``（f-string 的
    静态部分以 ``sqlite:`` 开头即可判定）。
    """
    names: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.Assign, ast.AnnAssign)):
            continue
        literal = _staticStringOf(node.value)
        if literal is None or not _isSqliteDsn(literal):
            continue
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            if isinstance(target, ast.Name):
                names.add(target.id)
    return names


def _isSqliteDsn(value: str) -> bool:
    """DSN 是否指向 sqlite。

    ⚠️ 认两种形态（SQLAlchemy 的 ``dialect+driver://`` 写法）：
    ``sqlite://…`` 与 ``sqlite+aiosqlite://…`` ⇒ 只判 ``sqlite:`` 前缀会漏掉
    后者（SQLAlchemy 的 async sqlite 驱动都是这个形态）。
    """
    lowered = value.lower()
    return lowered.startswith("sqlite:") or lowered.startswith("sqlite+")


def _rootName(node: ast.AST) -> str:
    """取表达式的根标识符名（``a.b.c`` → ``a``；非名字表达式 → ""）。"""
    current = node
    while isinstance(current, ast.Attribute):
        current = current.value
    if isinstance(current, ast.Name):
        return current.id
    return ""


def _displayPath(path: Path) -> str:
    """报告用的路径：仓内路径显示为 ``app/tests/…``；仓外（临时目录）显示绝对路径。"""
    try:
        return path.relative_to(_BACKEND_ROOT).as_posix()
    except ValueError:
        return path.as_posix()


def test_no_sqlite_in_fixtures() -> None:
    """真实 PG only：测试夹具不得建 sqlite 库（散文与反向用例不误伤）。"""
    findings = _sqliteUsageInTree(_TESTS_ROOT)
    assert not findings, (
        "禁止 SQLite 代码路径出现在 app/tests/ 中:\n"
        + "\n".join(f"  {f}" for f in findings)
    )


def test_scanner_detects_real_sqlite_usage(tmp_path: Path) -> None:
    """**变异反证**：扫描器必须能抓到真违规（否则上面那条是空集恒真）。

    三个正样本：``import sqlite3`` / ``sqlite3.connect(…)`` /
    ``create_engine("sqlite://…")``；三个负样本：散文、反向用例（断言
    sqlite 被拒）、非 sqlite 的 import。
    """
    samples = {
        "bad_import.py": "import sqlite3\n",
        "bad_connect.py": "import sqlite3\nsqlite3.connect(':memory:')\n",
        "bad_engine.py": "from sqlalchemy import create_engine\ncreate_engine('sqlite:///:memory:')\n",
        # ⚠️ SQLAlchemy 的 dialect+driver 形态（async sqlite 都是这个写法）
        # ⇒ 只判 `sqlite:` 前缀会漏
        "bad_async_engine.py": (
            "from sqlalchemy.ext.asyncio import create_async_engine\n"
            "create_async_engine('sqlite+aiosqlite:///:memory:')\n"
        ),
        # ⚠️ 本仓自己的 camelCase 建库入口（scripts/db_snapshot_guard.buildSessionFactory）
        # ⇒ 穷举函数名必漏 ⇒ 判据必须是**模式**
        "bad_session_factory.py": (
            "def buildSessionFactory(databaseUrl: str):\n"
            "    return create_async_engine(databaseUrl)\n"
            "\n"
            "buildSessionFactory('sqlite:///x.db')\n"
        ),
        # ⚠️ 限定名调用（`sqlalchemy.create_engine`）⇒ 根名是模块名
        "bad_qualified.py": (
            "import sqlalchemy\n"
            "sqlalchemy.create_engine('sqlite:///:memory:')\n"
        ),
        # ⚠️ **关键字参数**（2026-12-12 评审发现）：SQLAlchemy 第一个形参就叫
        # `url` ⇒ `create_engine(url="sqlite://…")` 是最自然的写法
        "bad_kwarg.py": (
            "from sqlalchemy import create_engine\n"
            "create_engine(url='sqlite:///:memory:')\n"
        ),
        # ⚠️ **DSN 存在变量里**（评审发现）：仓内 DB 入口本身就是
        # `buildSessionFactory(databaseUrl)` 这种「收 URL 参数」的形状
        "bad_variable_dsn.py": (
            "from sqlalchemy import create_engine\n"
            "SQLITE_URL = 'sqlite:///:memory:'\n"
            "create_engine(SQLITE_URL)\n"
        ),
        # ⚠️ **f-string** DSN（路径是变量）
        "bad_fstring_dsn.py": (
            "from sqlalchemy import create_engine\n"
            "create_engine(f'sqlite:///{path}')\n"
        ),
        # ⚠️ **sqlalchemy.orm.Session** 也是真建库入口
        "bad_orm_session.py": (
            "from sqlalchemy.orm import Session\n"
            "Session('sqlite:///:memory:')\n"
        ),
        # ⚠️ **sessionmaker(bind=…)**
        "bad_sessionmaker.py": (
            "from sqlalchemy.orm import sessionmaker\n"
            "sessionmaker(bind='sqlite:///:memory:')\n"
        ),
        "ok_docstring.py": '"""禁止 sqlite 内存库：真实 PG only。"""\n',
        "ok_negative.py": (
            "def test_rejects():\n"
            "    with pytest.raises(SystemExit):\n"
            "        pg_dump('sqlite:///x.db', 't', path)\n"
        ),
        # ⚠️ 「拿 DSN 传给外部命令」不是建库 ⇒ 不该被误伤
        "ok_pg_dump_module.py": (
            "import db_snapshot_guard\n"
            "db_snapshot_guard.pgDump('sqlite:///x.db', 't', path)\n"
        ),
        "ok_other_import.py": "import json\n",
        "ok_other_dsn.py": (
            "from sqlalchemy.ext.asyncio import create_async_engine\n"
            "create_async_engine('postgresql+asyncpg://x')\n"
        ),
        # ⚠️ 「非 sqlite 的变量 DSN」不该被误伤
        "ok_pg_variable.py": (
            "from sqlalchemy import create_engine\n"
            "PG_URL = 'postgresql+asyncpg://x'\n"
            "create_engine(PG_URL)\n"
        ),
    }
    for name, content in samples.items():
        (tmp_path / name).write_text(content, encoding="utf-8")

    findings = _sqliteUsageInTree(tmp_path)
    foundFiles = {Path(f.split(":")[0]).name for f in findings}
    assert foundFiles == {
        "bad_import.py",
        "bad_connect.py",
        "bad_engine.py",
        "bad_async_engine.py",
        "bad_session_factory.py",
        "bad_qualified.py",
        "bad_kwarg.py",
        "bad_variable_dsn.py",
        "bad_fstring_dsn.py",
        "bad_orm_session.py",
        "bad_sessionmaker.py",
    }, findings
    assert len(findings) >= 11, findings


if __name__ == "__main__":
    sys.exit(0)
