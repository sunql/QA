"""执行时指纹写入点守卫（P1-03.T02，判据 A 的第二半）。

任务书判据：**旧消息不得将当前规则伪造为当时指纹。**

这句话有两半，测试各守一半：

1. **消费侧**——交付路径必须带上执行时指纹做比对（见
   ``test_p103_t02_legacy_baseline.py``：导出 / 单条导出 / 会话列表）；
2. **写入侧**——``session_message.policy_fingerprint`` 只能来自**两种**可证来源**：
   - ``execution-snapshot``：执行那一刻的判定快照（``peekPolicyDecision``）；
   - ``inherit-from-row``：从**既有行**原样复制（fork 副本没重新执行过）。

   **绝不能**来自「按当前策略重算一遍」。

第 2 半若被打破，后果是：给一条旧消息补上「当前规则算出来的指纹」⇒
它在 J03 比对里永远「一致」⇒ 明明范围已收窄却照样展示 —— 正是判据禁止的
「把当前规则伪装成当时的指纹」。

守卫方式：**AST**（不靠正则扫源码文本，避免注释/文档串误判），扫**生产代码**
（``backend/app`` / ``backend/scripts`` / ``backend/alembic`` / ``backend/*.py``，
**不含** ``app/tests/`` —— 测试有权手工种指纹）。

检出的写入形态（每一种都要有合法来源）：

- ``dict`` 字面量里出现 ``"policy_fingerprint"`` 键；
- **任何**调用的 ``policy_fingerprint=`` 关键字（含 ``SessionMessage(...)``、
  ``update().values(...)``、``insert().values(...)``）；
- ``setattr(obj, "policy_fingerprint", ...)``；
- 下标赋值 ``obj["policy_fingerprint"] = ...``；
- 原始 SQL 真的在写该列（``SET policy_fingerprint`` / ``INSERT (... policy_fingerprint``）。

**已知边界（AST 守卫够不到的地方，明写出来而不是默默放过）**：

- **动态 SQL**：``text(f"UPDATE session_message SET {col} = :fp")`` 这类列名/
  语句在运行时拼出来的写法，静态 AST 看不见 ⇒ 本守卫**不覆盖**。
  兜底是「本仓没有任何原始 SQL 写这一列」+ 代码评审。
- **动态列名**：``cols["policy_" + "fingerprint"] = fp`` 同理不覆盖。
- 二者都属于「刻意绕过」，不是无意写法；守卫负责拦住**惯用写法**，
  刻意绕过靠评审与审计日志。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[3]
_SCAN_ROOTS = (
    _BACKEND / "app",
    _BACKEND / "scripts",
    _BACKEND / "alembic",
)
_TESTS_DIR = _BACKEND / "app" / "tests"

#: 执行时快照的三个列（任一列被写入都受本守卫管）。
_SNAPSHOT_COLUMNS = frozenset(
    {"policy_fingerprint", "policy_version", "policy_assets"}
)

#: 允许的写入来源。
PROVENANCE_EXECUTION_SNAPSHOT = "execution-snapshot"
PROVENANCE_INHERIT_FROM_ROW = "inherit-from-row"
PROVENANCE_UNKNOWN = "unknown"

_ALLOWED_PROVENANCE = frozenset(
    {PROVENANCE_EXECUTION_SNAPSHOT, PROVENANCE_INHERIT_FROM_ROW}
)

#: 「按当前策略重算」的函数 —— 出现在写入点附近即视为伪造。
_CURRENT_POLICY_CALLS = frozenset(
    {"computeCurrentFingerprint", "computePolicyVersion"}
)

#: ORM 行构造的调用名（``SessionMessage(...)`` = 写一行）。
_ORM_ROW_CALLS = frozenset({"SessionMessage"})

#: SQLAlchemy Core 的写入口（``insert(...)`` / ``update(...)`` / ``.values(...)``）。
_ORM_CORE_CALLS = frozenset({"insert", "update"})

#: 原始 SQL 里「真的在写这一列」的形态（其余提及一律不算）。
_RAW_SQL_PATTERNS = (
    re.compile(r"\bset\s+policy_fingerprint\b", re.IGNORECASE),
    re.compile(r"\bpolicy_fingerprint\s*=", re.IGNORECASE),
    re.compile(r"\binsert\s+into\s+\S+\s*\([^)]*policy_fingerprint", re.IGNORECASE),
)


def _pyFiles() -> list[Path]:
    """生产代码里的全部 .py（排除测试目录与缓存）。"""
    files: list[Path] = []
    for root in _SCAN_ROOTS:
        if not root.is_dir():
            continue
        files.extend(
            path
            for path in sorted(root.rglob("*.py"))
            if _TESTS_DIR not in path.parents
            and path != _TESTS_DIR
            and "__pycache__" not in path.parts
        )
    # backend/ 顶层的 seed 脚本等（回填脚本最可能落在这里）
    files.extend(sorted(path for path in _BACKEND.glob("*.py")))
    return files


def _functionScopes(tree: ast.AST) -> dict[int, str]:
    """节点 id → 所在最内层函数名（模块级不在其中）。"""
    scopes: dict[int, str] = {}

    def walk(node: ast.AST, current: str | None) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            current = node.name
        scopes[id(node)] = current or ""
        for child in ast.iter_child_nodes(node):
            walk(child, current)

    walk(tree, None)
    return scopes


def _calledNames(node: ast.AST) -> set[str]:
    return {
        getattr(call.func, "id", None) or getattr(call.func, "attr", None)
        for call in ast.walk(node)
        if isinstance(call, ast.Call)
    }


def _hasCall(node: ast.AST) -> bool:
    return any(isinstance(child, ast.Call) for child in ast.walk(node))


def _provenanceOf(valueExpr: ast.AST | None, scopeCalls: set[str]) -> str:
    """判定一个写入值的来源。

    - 直接取既有行的同一列（``row.policy_fingerprint``，中间没有函数调用）
      ⇒ ``inherit-from-row``（复制，不重新计算）；
    - 所在函数读了执行时快照（``peekPolicyDecision``）⇒ ``execution-snapshot``；
    - 其余 ⇒ ``unknown``（必须被守卫拦下）。
    """
    if (
        valueExpr is not None
        and isinstance(valueExpr, ast.Attribute)
        and valueExpr.attr in _SNAPSHOT_COLUMNS
        and not _hasCall(valueExpr)
    ):
        return PROVENANCE_INHERIT_FROM_ROW
    if "peekPolicyDecision" in scopeCalls:
        return PROVENANCE_EXECUTION_SNAPSHOT
    return PROVENANCE_UNKNOWN


def _isOrmWriteCall(node: ast.Call) -> bool:
    """这个调用是「写库」吗？（DTO 构造不算 —— 那是读出，不是写列。）

    - ``SessionMessage(...)``：ORM 行构造 ⇒ 写；
    - ``insert(...)`` / ``update(...)``：SQLAlchemy Core ⇒ 写；
    - ``<任意>.values(...)``：Core 的 ``values()`` ⇒ 写。
    """
    func = node.func
    if isinstance(func, ast.Name):
        return func.id in _ORM_ROW_CALLS or func.id in _ORM_CORE_CALLS
    if isinstance(func, ast.Attribute):
        return func.attr == "values"
    return False


def _writeSites() -> list[dict]:
    """所有「可能写入执行时快照列」的位置。"""
    sites: list[dict] = []
    for path in _pyFiles():
        relative = path.relative_to(_BACKEND).as_posix()
        source = path.read_text(encoding="utf-8")
        try:
            tree = ast.parse(source, filename=str(path))
        except SyntaxError:  # pragma: no cover —— 源码坏了由别的测试拦
            continue
        sites.extend(_sitesInTree(tree, relative))
    return sites


def _sitesInTree(tree: ast.AST, relative: str) -> list[dict]:
    """给定 AST，返回其中所有写入点。"""
    sites: list[dict] = []
    scopes = _functionScopes(tree)
    # 每个函数作用域的「调用集合」：用于判 provenance
    scopeCalls: dict[str, set[str]] = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scopeCalls[node.name] = _calledNames(node)

    for node in ast.walk(tree):
        scope = scopes.get(id(node), "")
        calls = scopeCalls.get(scope, set())

        def record(
            kind: str,
            valueExpr: ast.AST | None,
            line: int,
            *,
            file: str = relative,
            scopeName: str = scope,
            scopeCallNames: set[str] = calls,
        ) -> None:
            sites.append({
                "file": file,
                "line": line,
                "kind": kind,
                "scope": scopeName,
                "provenance": _provenanceOf(valueExpr, scopeCallNames),
                "recomputed": bool(scopeCallNames & _CURRENT_POLICY_CALLS),
            })

        # ① dict 字面量 {"policy_fingerprint": ...}
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=False):
                if (
                    isinstance(key, ast.Constant)
                    and isinstance(key.value, str)
                    and key.value in _SNAPSHOT_COLUMNS
                ):
                    record("dict-key", value, node.lineno)
        # ② 写库调用里的 policy_fingerprint= 关键字（DTO 构造不算）
        if isinstance(node, ast.Call):
            if _isOrmWriteCall(node):
                for keyword in node.keywords:
                    if keyword.arg in _SNAPSHOT_COLUMNS:
                        record("kwarg", keyword.value, node.lineno)
            # setattr(obj, "policy_fingerprint", value)
            funcName = getattr(node.func, "id", None)
            if funcName == "setattr" and len(node.args) >= 3:
                column = node.args[1]
                if (
                    isinstance(column, ast.Constant)
                    and isinstance(column.value, str)
                    and column.value in _SNAPSHOT_COLUMNS
                ):
                    record("setattr", node.args[2], node.lineno)
        # ③ 下标赋值 obj["policy_fingerprint"] = value
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if (
                    isinstance(target, ast.Subscript)
                    and isinstance(target.slice, ast.Constant)
                    and isinstance(target.slice.value, str)
                    and target.slice.value in _SNAPSHOT_COLUMNS
                ):
                    record("subscript", node.value, node.lineno)
        # ④ 原始 SQL 真的在写该列
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and any(pattern.search(node.value) for pattern in _RAW_SQL_PATTERNS)
        ):
            record("raw-sql", None, node.lineno)
    return sites
@pytest.fixture(scope="module")
def sites() -> list[dict]:
    return _writeSites()


def _describe(site: dict) -> str:
    return (
        f"{site['file']}:{site['line']} "
        f"({site['kind']} in {site['scope'] or '<module>'}, "
        f"provenance={site['provenance']})"
    )


def test_every_write_site_has_a_legitimate_provenance(sites: list[dict]) -> None:
    """每个写入点都要能说清「值从哪来」。"""
    illegal = [site for site in sites if site["provenance"] not in _ALLOWED_PROVENANCE]
    assert illegal == [], "写入点来源不明或非法：\n" + "\n".join(
        _describe(site) for site in illegal
    )


def test_no_write_site_recomputes_under_current_policy(sites: list[dict]) -> None:
    """写入点所在函数不得调用「按当前策略重算」的函数（那就是伪造当时指纹）。"""
    forged = [site for site in sites if site["recomputed"]]
    assert forged == [], "写入点不得按当前策略重算：\n" + "\n".join(
        _describe(site) for site in forged
    )


def test_no_raw_sql_backfill(sites: list[dict]) -> None:
    """不得有脚本/迁移用原始 SQL 回填该列（那正是「伪造当时指纹」的入口）。"""
    rawSql = [site for site in sites if site["kind"] == "raw-sql"]
    assert rawSql == [], "不得用原始 SQL 写执行时快照列：\n" + "\n".join(
        _describe(site) for site in rawSql
    )


def test_expected_write_sites_are_present(sites: list[dict]) -> None:
    """写入点集合符合预期：执行时快照 3 列 + 复制既有行 3 列（fork）。

    ★ 这条同时是**守卫自身的有效性**检查：若有人再加一个写入点，
    必须显式改这里（并说明来源），而不是悄悄放行。
    """
    byScope = sorted(
        (site["file"], site["scope"], site["provenance"]) for site in sites
    )
    expected = sorted(
        [
            (
                "app/services/chat_context.py",
                "_policySnapshotColumns",
                PROVENANCE_EXECUTION_SNAPSHOT,
            )
        ]
        * len(_SNAPSHOT_COLUMNS)
        + [
            (
                "app/services/session_fork_service.py",
                "forkSessionCopy",
                PROVENANCE_INHERIT_FROM_ROW,
            )
        ]
        * len(_SNAPSHOT_COLUMNS)
    )
    assert byScope == expected, f"写入点集合与预期不符：{byScope}"


# ---------------------------------------------------------------------------
# 守卫自身的有效性：它必须**真的能抓住**各种伪造写法（否则就是空集假绿）
# ---------------------------------------------------------------------------

#: 伪造写法 → 必须被守卫抓到（来源不明 / 来源非法）。
_FORGERY_SNIPPETS = {
    "orm-row-constructor": (
        "def forge(session, fp):\n"
        "    return SessionMessage(session_id='s', policy_fingerprint=fp)\n"
    ),
    "core-update-values": (
        "def forge(session, fp):\n"
        "    return session.execute(\n"
        "        update(SessionMessage).values(policy_fingerprint=fp)\n"
        "    )\n"
    ),
    "core-insert-values": (
        "def forge(session, fp):\n"
        "    return session.execute(\n"
        "        insert(SessionMessage).values(policy_fingerprint=fp)\n"
        "    )\n"
    ),
    "setattr": (
        "def forge(row, fp):\n"
        "    setattr(row, 'policy_fingerprint', fp)\n"
    ),
    "subscript-assign": (
        "def forge(row, fp):\n"
        "    row['policy_fingerprint'] = fp\n"
    ),
    "raw-sql": (
        "def forge(session):\n"
        "    session.execute(text('UPDATE session_message SET policy_fingerprint = :fp'))\n"
    ),
    "recomputed-under-current-policy": (
        "def forge(session, ds, sql):\n"
        "    fp = computeCurrentFingerprint(session, ds, sql)\n"
        "    return SessionMessage(session_id='s', policy_fingerprint=fp)\n"
    ),
}


@pytest.mark.parametrize("case", sorted(_FORGERY_SNIPPETS))
def test_guard_detects_forgery_forms(case: str) -> None:
    """每种伪造写法都必须被抓到（来源不明 / 来源非法 / 按当前策略重算）。"""
    tree = ast.parse(_FORGERY_SNIPPETS[case])
    found = _sitesInTree(tree, "<forgery>")
    assert found, f"{case}：守卫没能检出任何写入点（空集假绿）"
    illegal = [
        site
        for site in found
        if site["provenance"] not in _ALLOWED_PROVENANCE or site["recomputed"]
    ]
    assert illegal, (
        f"{case}：守卫检出了写入点，但没判为非法：{found}"
    )


def test_guard_does_not_flag_dto_reads() -> None:
    """DTO 构造（读出指纹放进响应）不是写列 ⇒ 不得被当成写入点。"""
    tree = ast.parse(
        "def read(row):\n"
        "    return ChatMessageRead(id=row.id, policy_fingerprint=row.policy_fingerprint)\n"
    )
    assert _sitesInTree(tree, "<dto>") == []
