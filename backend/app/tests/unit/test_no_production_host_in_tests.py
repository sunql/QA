"""守卫：**测试与脚本不得直连生产 Oracle；不得硬编码生产连接账号**。

事故背景（2026-12-08 08:22–08:29 本地时间）：
``backend/app/tests/integration/test_datasource_api.py`` 的 CREATE_PAYLOAD 写的是
**生产 Oracle 主机 + 生产账号 + 假密码**。每次 ``POST/PUT /api/v1/datasources``
都会触发 service 层的 ``_probeServerVersion``（best-effort 版本探测）⇒ **真去连一次
生产库** ⇒ 假密码 ⇒ 连续 28 次失败登录 ⇒ 触发 Oracle 默认策略把生产账号锁死，
业务全线 ORA-28000。

三道防线，任何一条破了都不会再出这种事故：

1. **全局连接禁令**（``app/tests/conftest.py::forbidRealOracleConnections``）——
   session 级 monkeypatch ``oracledb.connect`` / ``connect_async`` ⇒ **任何**测试
   都连不出去（覆盖所有连接路径，不只是 datasource 那一条）。
2. **本守卫**：源码层面禁止出现生产主机 IP / 生产账号字面量（防止有人在测试里
   写生产地址、在脚本里写死账号）。
3. **探测侧**：``_probeServerVersion`` 失败只记 warning、不阻断 ⇒ **测试照常全绿**，
   所以前两条是唯一暴露问题的手段 ⇒ 守卫必须进 CI。

为什么用 AST 而不是正则：仓库既有约定「源码级守卫用 AST 别用正则」——正则会被**自己写的
注释/文档字符串**命中（假红），而字面量不出现时又可能空集假绿。

⚠️ **匹配口径必须覆盖多种书写形态**（2026-12-08 首版守卫漏了一整类，见下）：
- IP：``{"host": "192.168.205.70"}`` / ``DSN = "192.168.205.70:1521/X"`` /
  ``"192.168.205." + "70"`` / ``f"192.168.205.{x}"`` / ``b"192.168.205.70"``
  ⇒ 统一按「抽 IP token 再比对」判定。
- 账号：``USER = "ZJTH"`` / ``DataSource(username="ZJTH")`` /
  ``{"username": "ZJTH"}`` / ``{"username": ("ZJTH",)}`` / ``"zjth"``（大小写）
  ⇒ 统一按「任意字符串常量等于生产账号」判定。
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

import pytest

#: 生产 THBI Oracle 主机 IP。守卫文件自身用拼接构造，避免自我命中。
_PRODUCTION_HOST = "192.168.205." + "70"
#: 生产连接账号集合（schema owner 同名，但作为**账号/主机**使用时禁止硬编码）。
_PRODUCTION_ACCOUNTS = frozenset({"ZJ" + "TH", "TH" + "BI"})
#: IP token 抽取（对 AST 里的**字符串常量**做 token 抽取，不是对源码做行匹配）。
_IP_TOKEN = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_TESTS_ROOT = _BACKEND_ROOT / "app" / "tests"
_SCRIPTS_ROOT = _BACKEND_ROOT / "scripts"
#: 守卫文件自身（它必然含这些字面量的拼接形态与说明文字）。
_GUARD_FILES = {Path(__file__).name}

#: **显式白名单**：允许出现生产主机 IP 的文件（必须是有意为之，且带注释说明理由）。
#: 比「扫不到所以看不见」更可控 —— 新增白名单条目时会被评审看到。
_HOST_ALLOWLIST: dict[str, str] = {
    "scripts/rebind_ontology_thbi.py": (
        "有意为之：该脚本专门把生产 THBI Oracle 数据源注册进库，"
        "必须写真实主机与账号；口令仍走 data_source 解密。"
    ),
}

#: 允许硬编码生产**账号**的文件（同样必须写明理由）。
_ACCOUNT_ALLOWLIST: dict[str, str] = {
    "scripts/rebind_ontology_thbi.py": (
        "同上：注册生产数据源时必须指定它自己的账号（THBI），"
        "否则注册出来的数据源连不上生产库。"
    ),
}


def _pyFiles(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if p.name not in _GUARD_FILES)


def _relPath(path: Path) -> str:
    try:
        return str(path.relative_to(_BACKEND_ROOT))
    except ValueError:
        return str(path)


def _stringConstants(tree: ast.AST) -> list[str]:
    """收集所有字符串常量（含拼接、f-string 片段、常量折叠）。

    - ``ast.Constant``：普通字符串
    - ``ast.JoinedStr``（f-string）：逐个取其 ``FormattedValue`` 之间的字面量片段
      ⇒ ``f"192.168.205.{x}"`` 的 ``"192.168.205."`` 片段也会被看到；
    - ``ast.BinOp(op=Add)``：两个字符串常量**折叠**后再看
      ⇒ ``"192.168.205." + "70"`` 会被还原成完整地址。
    """
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            out.append(node.value)
        elif isinstance(node, ast.Constant) and isinstance(node.value, bytes):
            # bytes 字面量（b"192.168.205.70"）—— latin-1 是字节↔字符的一一映射，
            # ASCII 地址在其中可逆还原，不会丢信息。
            out.append(node.value.decode("latin-1"))
        elif isinstance(node, ast.JoinedStr):
            for part in node.values:
                if isinstance(part, ast.Constant) and isinstance(part.value, str):
                    out.append(part.value)
        elif (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Add)
            and isinstance(node.left, ast.Constant)
            and isinstance(node.left.value, str)
            and isinstance(node.right, ast.Constant)
            and isinstance(node.right.value, str)
        ):
            out.append(node.left.value + node.right.value)
    return out


#: 生产 IP 的**前缀**（前三段）——用于抓 f-string 等无法完整拼出的形态。
_PRODUCTION_HOST_PREFIX = _PRODUCTION_HOST.rsplit(".", 1)[0] + "."


def _findHostViolations(tree: ast.AST) -> list[str]:
    """返回含生产主机 IP 的字符串常量。

    判定两种形态：
    1. 完整 IP token 相等（覆盖 ``"192.168.205.70"`` / ``"192.168.205.70:1521/X"``）；
    2. 含生产 IP 的**网段前缀**（覆盖 ``f"192.168.205.{x}"`` 这类拼不出来完整地址的写法）。
    """
    hits: list[str] = []
    for const in _stringConstants(tree):
        if any(token == _PRODUCTION_HOST for token in _IP_TOKEN.findall(const)) or _PRODUCTION_HOST_PREFIX in const:
            hits.append(const)
    return hits


#: 作为「账号」使用的键名（dict key / kwargs 参数名）。
_ACCOUNT_KEYS = frozenset({"username", "user", "oracle_user", "db_user", "ds_user"})
#: 变量名里出现这些片段 ⇒ 该值是 **schema 名**而不是账号（如 schemaName="THBI"）。
_SCHEMA_NAME_HINTS = ("schema", "owner")


def _isProductionAccount(value: str) -> bool:
    return value.strip().upper() in _PRODUCTION_ACCOUNTS


def _targetName(target: ast.AST) -> str | None:
    """赋值目标的"名字"（供 schema/owner 豁免判断）。

    - ``ast.Name`` → 变量名（``USER``）
    - ``ast.Attribute`` → 属性名（``self.username`` ⇒ ``username``）
    - ``ast.Subscript`` → 下标里的字符串键（``cfg["username"]`` ⇒ ``username``）
    """
    if isinstance(target, ast.Name):
        return target.id
    if isinstance(target, ast.Attribute):
        return target.attr
    if isinstance(target, ast.Subscript):
        keys = _stringValues(target.slice)
        return keys[0] if keys else None
    return None


def _findAccountViolations(tree: ast.AST) -> list[str]:
    """返回**作为账号使用**的生产账号字面量。

    ⚠️ 不能简单判「任意字符串常量 == 生产账号」：``schemaName="THBI"`` 是 **schema 名**
    （同一库里 THBI/ZJTH 都是 owner），不是连接账号 ⇒ 那样判会误报。

    判定两类位置：
    1. dict key / kwargs 名为「账号类」（username/user/…）时的值（含 tuple/list 元素）；
    2. 变量赋值的值，且**变量名不含** schema/owner 片段（如 ``USER = "ZJTH"``）。
    """
    hits: list[str] = []

    for node in ast.walk(tree):
        # (1) dict 字面量：key 是账号类
        if isinstance(node, ast.Dict):
            for key, value in zip(node.keys, node.values, strict=True):
                if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
                    continue
                if key.value.lower() not in _ACCOUNT_KEYS:
                    continue
                for element in _stringValues(value):
                    if _isProductionAccount(element):
                        hits.append(element)
        # (1b) 调用参数：DataSource(username="ZJTH")
        elif isinstance(node, ast.Call):
            for keyword in node.keywords:
                if keyword.arg is None or keyword.arg.lower() not in _ACCOUNT_KEYS:
                    continue
                for element in _stringValues(keyword.value):
                    if _isProductionAccount(element):
                        hits.append(element)
            # 位置参数第 1 位通常是 user（oracledb.connect(user, password, dsn=)）
            funcName = getattr(node.func, "attr", None) or getattr(node.func, "id", None)
            if funcName == "connect" and node.args:
                for element in _stringValues(node.args[0]):
                    if _isProductionAccount(element):
                        hits.append(element)
        # (2) 变量赋值：USER = "ZJTH"（变量名不含 schema/owner ⇒ 是账号）
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                name = _targetName(target)
                if name is None:
                    continue
                if any(hint in name.lower() for hint in _SCHEMA_NAME_HINTS):
                    continue
                for element in _stringValues(node.value):
                    if _isProductionAccount(element):
                        hits.append(element)
        elif isinstance(node, ast.AnnAssign):
            name = _targetName(node.target)
            if name is not None and not any(
                hint in name.lower() for hint in _SCHEMA_NAME_HINTS
            ):
                for element in _stringValues(node.value):
                    if _isProductionAccount(element):
                        hits.append(element)

    return hits


def _stringValues(node: ast.AST) -> list[str]:
    """取节点里的字符串字面量（tuple/list 展开；变量间接无法静态求值 ⇒ 跳过）。"""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [node.value]
    if isinstance(node, (ast.Tuple, ast.List, ast.Set)):
        out: list[str] = []
        for element in node.elts:
            out.extend(_stringValues(element))
        return out
    if isinstance(node, ast.JoinedStr):
        out = []
        for part in node.values:
            if isinstance(part, ast.Constant) and isinstance(part.value, str):
                out.append(part.value)
        return out
    return []


def test_no_test_file_hardcodes_production_oracle_host() -> None:
    """集成/单测里不得出现生产 Oracle 主机 IP。

    命中即失败：测试连生产库 ⇒ 版本探测用假密码真登录 ⇒ 撞库锁账号。
    """
    offenders: list[str] = []
    for path in _pyFiles(_TESTS_ROOT):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if _findHostViolations(tree):
            offenders.append(_relPath(path))
    assert offenders == [], (
        "以下测试文件硬编码了生产 Oracle 主机，测试会真连生产库（假密码 ⇒ 撞库锁账号）："
        f"{offenders}。请改用保留测试网段（192.0.2.0/24）。"
    )


def test_no_script_hardcodes_production_host() -> None:
    """脚本里出现生产主机 IP 必须在**显式白名单**里并写明理由。

    白名单化比「扫不到所以看不见」更可控：新增条目会进 diff、被评审看到。
    """
    offenders: list[str] = []
    for path in _pyFiles(_SCRIPTS_ROOT):
        rel = _relPath(path)
        if rel in _HOST_ALLOWLIST:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if _findHostViolations(tree):
            offenders.append(rel)
    assert offenders == [], (
        "以下脚本硬编码了生产 Oracle 主机。若确有必要，请加入 "
        "test_no_production_host_in_tests._HOST_ALLOWLIST 并写明理由："
        f"{offenders}。"
    )


def test_no_script_hardcodes_production_account() -> None:
    """脚本不得硬编码生产连接账号。

    连接参数必须从 ``data_source`` 行取 —— 那是单一事实源；写死会在账号轮换后
    变成「用旧账号 + 旧口令」的定时炸弹。
    """
    offenders: list[str] = []
    for path in _pyFiles(_SCRIPTS_ROOT):
        rel = _relPath(path)
        if rel in _ACCOUNT_ALLOWLIST:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        accounts = _findAccountViolations(tree)
        if accounts:
            offenders.append(f"{rel}:{sorted(set(accounts))}")
    assert offenders == [], (
        "以下脚本硬编码了生产连接账号，请改为从 data_source 行取连接参数："
        f"{offenders}。"
    )


def test_production_host_constant_is_not_drifted() -> None:
    """守卫用的生产 IP 常量必须是**独立 oracle** 断言，不能自指。

    若自检用例直接拿 ``_PRODUCTION_HOST`` 造违规样本，则把常量改成别的 IP 时
    自检照样全绿 ⇒ 守卫静默失效（复审实测：12 项变异里唯一逃逸的就是常量本身）。
    ⇒ 这里用**字面量**独立断言。
    ⚠️ 本文件按文件名被排除在自扫描之外 ⇒ 字面量不会自命中。
    """
    assert _PRODUCTION_HOST == "192.168.205.70"
    assert "ZJTH" in _PRODUCTION_ACCOUNTS
    assert "THBI" in _PRODUCTION_ACCOUNTS


def test_guard_actually_detects_violations() -> None:
    """守卫自身必须能抓到各种书写形态（防空集假绿）。

    ⚠️ 这里**调用守卫自己的实现**（``_findHostViolations`` / ``_findAccountViolations``），
    而不是把匹配逻辑再抄一遍 —— 抄一遍的话，重构时守卫失效而自检仍绿 ⇒ 假绿。
    """
    hostForms = [
        f'HOST = "{_PRODUCTION_HOST}"',
        f'DSN = "{_PRODUCTION_HOST}:1521/X3V71ORA"',
        f'HOST = "{_PRODUCTION_HOST[:-2]}" + "{_PRODUCTION_HOST[-2:]}"',
        f'HOST = f"{_PRODUCTION_HOST.rsplit(".", 1)[0]}.{{x}}"',
        f'HOST = b"{_PRODUCTION_HOST}"',
    ]
    for form in hostForms:
        tree = ast.parse(form)
        assert _findHostViolations(tree), f"IP 违规未被识别：{form}"

    acct = "ZJ" + "TH"
    accountForms = [
        f'USER = "{acct}"',
        f'DataSource(username="{acct}")',
        f'D = {{"username": "{acct}"}}',
        f'D = {{"username": ("{acct}",)}}',
        'USER = "zjth"',
        f'USER: str = "{acct}"',                       # AnnAssign
        f'self.username = "{acct}"',                    # 属性赋值
        f'cfg["username"] = "{acct}"',                  # 下标赋值
        f'USER = f"{acct}"',                            # f-string
        f'oracledb.connect("{acct}", pw, dsn=dsn)',      # 位置参数
    ]
    for form in accountForms:
        tree = ast.parse(form)
        assert _findAccountViolations(tree), f"账号违规未被识别：{form}"

    # 反向：干净代码 / schema 名不得被误报
    assert not _findHostViolations(ast.parse('HOST = "192.0.2.70"'))
    assert not _findAccountViolations(ast.parse('USER = "probe-user"'))
    assert not _findAccountViolations(ast.parse(f'D = {{"schemaName": "{acct}"}}'))
    assert not _findAccountViolations(ast.parse('SCHEMA_NAME = "ZJTH"'))


def test_guard_scan_sets_are_not_empty() -> None:
    """扫描集合必须非空（目录写错 ⇒ 扫空集 ⇒ 全部假绿）。"""
    testFiles = _pyFiles(_TESTS_ROOT)
    scriptFiles = _pyFiles(_SCRIPTS_ROOT)
    assert len(testFiles) > 50, f"测试扫描集异常小：{len(testFiles)}"
    assert len(scriptFiles) > 10, f"脚本扫描集异常小：{len(scriptFiles)}"


@pytest.mark.parametrize("rootName", ["app/tests", "scripts"])
def test_guard_roots_exist(rootName: str) -> None:
    """守卫扫描的目录必须存在。"""
    assert (_BACKEND_ROOT / rootName).is_dir()


def test_allowlist_entries_still_exist() -> None:
    """白名单里的文件不能被删/改名（否则白名单条目失效且无人察觉）。"""
    for rel in set(_HOST_ALLOWLIST) | set(_ACCOUNT_ALLOWLIST):
        assert (_BACKEND_ROOT / rel).is_file(), f"白名单条目失效：{rel}"
    # 白名单不得为空壳（有白名单却没条目 ⇒ 等于没防护）
    assert _HOST_ALLOWLIST, "主机白名单不应为空"
    for rel, reason in _HOST_ALLOWLIST.items():
        assert reason.strip(), f"白名单条目必须写明理由：{rel}"
    for rel, reason in _ACCOUNT_ALLOWLIST.items():
        assert reason.strip(), f"白名单条目必须写明理由：{rel}"
