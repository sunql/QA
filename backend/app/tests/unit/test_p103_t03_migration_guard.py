"""0210 迁移守卫（P1-03.T03 完成判据）。

完成判据：*迁移可重复在空库与旧副本验证，旧读者保持兼容，**失败不会发布无来源
关键结论***。

第三条的落点：迁移**只允许**加列 / 建索引 / 建唯一键，**禁止任何数据写入**
（`INSERT` / `UPDATE` / `DELETE` / `op.execute`）。

为什么这条守卫是**实质**的，而不是形式主义：给存量行补一个「按当前策略算出的
`policy_fingerprint`」看起来能立刻把 unknown 变成 complete，但那是**把当前规则
伪装成当时的指纹**（P1-03 判据 A 明令禁止）⇒ 存量行会永远「一致」⇒ J03 收窄
判定永远不触发 ⇒ 整条证据链失效而**没有任何一行代码报错**。

⇒ 存量行只能是 unknown（不可证）—— 靠**标记**，不靠**回填**。

守卫方式：**AST**（不靠正则扫源码文本），对迁移文件逐个 ``op.*`` 调用判定。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[3]
_MIGRATIONS = _BACKEND / "alembic" / "versions"
_TARGET = "0210_evidence_execution_link.py"

#: upgrade() 允许的操作（纯结构变更）。
_ALLOWED_UPGRADE_OPS = frozenset(
    {
        "add_column",
        "create_index",
        "create_unique_constraint",
        "create_foreign_key",
    }
)

#: downgrade() 允许的操作（纯结构回退）。
_ALLOWED_DOWNGRADE_OPS = frozenset(
    {
        "drop_column",
        "drop_index",
        "drop_constraint",
        "drop_foreign_key",
    }
)


def _migrationPath() -> Path:
    path = _MIGRATIONS / _TARGET
    assert path.is_file(), f"迁移文件缺失：{path}"
    return path


def _opsOf(functionName: str) -> list[str]:
    """取出函数体里所有 ``op.xxx(...)`` 的操作名。"""
    tree = ast.parse(_migrationPath().read_text(encoding="utf-8"))
    function = next(
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name == functionName
    )
    ops: list[str] = []
    for node in ast.walk(function):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "op"
        ):
            ops.append(func.attr)
    return ops


def _rawSqlCalls() -> list[str]:
    """迁移里所有 ``op.execute(...)`` 的 SQL 文本（应为空）。"""
    tree = ast.parse(_migrationPath().read_text(encoding="utf-8"))
    sqls: list[str] = []
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and isinstance(node.func.value, ast.Name)
            and node.func.value.id == "op"
            and node.func.attr == "execute"
        ):
            for arg in node.args:
                if isinstance(arg, ast.Constant) and isinstance(arg.value, str):
                    sqls.append(arg.value)
    return sqls


def test_upgrade_only_changes_structure() -> None:
    """upgrade() 只做结构变更（加列 / 建索引 / 建唯一键）。"""
    ops = _opsOf("upgrade")
    illegal = [op for op in ops if op not in _ALLOWED_UPGRADE_OPS]
    assert illegal == [], f"upgrade() 出现非结构变更操作：{illegal}（{ops}）"


def test_downgrade_only_undoes_structure() -> None:
    """downgrade() 只撤销结构变更。"""
    ops = _opsOf("downgrade")
    illegal = [op for op in ops if op not in _ALLOWED_DOWNGRADE_OPS]
    assert illegal == [], f"downgrade() 出现非结构回退操作：{illegal}（{ops}）"


def test_migration_writes_no_data() -> None:
    """迁移**不写任何数据**（不得回填「当前策略算出的指纹」）。"""
    assert _rawSqlCalls() == [], (
        f"迁移里不得有 op.execute 数据写入：{_rawSqlCalls()}"
    )
    source = _migrationPath().read_text(encoding="utf-8")
    for keyword in ("INSERT INTO", "UPDATE ", "DELETE FROM"):
        assert keyword not in source.upper(), (
            f"迁移里不得出现数据写入语句：{keyword}"
        )


@pytest.mark.parametrize(
    ("column", "table"),
    [
        ("execution_id", "session_message"),
        ("execution_id", "evidence"),
        ("policy_fingerprint", "session_query_state"),
        ("last_execution_id", "session_query_state"),
    ],
)
def test_new_columns_are_nullable(column: str, table: str) -> None:
    """新列必须**可空** ⇒ 旧读者零影响、存量行不受约束影响。"""
    tree = ast.parse(_migrationPath().read_text(encoding="utf-8"))
    found = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (
            isinstance(func, ast.Attribute)
            and isinstance(func.value, ast.Name)
            and func.value.id == "op"
            and func.attr == "add_column"
        ):
            continue
        # op.add_column(<table>, sa.Column(<name>, ..., nullable=...)) —— 列是**位置参数**
        if len(node.args) < 2:
            continue
        columnArg = node.args[1]
        if not (isinstance(columnArg, ast.Call) and columnArg.args):
            continue
        nameArg = columnArg.args[0]
        if not (isinstance(nameArg, ast.Constant) and nameArg.value == column):
            continue
        found = True
        nullable = [
            kw.value for kw in columnArg.keywords if kw.arg == "nullable"
        ]
        assert nullable, f"{table}.{column} 必须显式声明 nullable"
        assert isinstance(nullable[0], ast.Constant) and nullable[0].value is True, (
            f"{table}.{column} 必须可空（存量行 / 旧读者兼容）"
        )
    assert found, f"迁移里没找到 {table}.{column} 的加列语句"
