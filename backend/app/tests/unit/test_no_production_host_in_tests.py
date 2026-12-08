"""守卫：**集成测试不得直连生产 Oracle；脚本不得硬编码生产连接账号**。

事故背景（2026-12-08 08:22–08:29 本地时间）：
`backend/app/tests/integration/test_datasource_api.py` 的 CREATE_PAYLOAD 写的是
**生产 Oracle 主机 + 生产账号 + 假密码**。每次 ``POST/PUT /api/v1/datasources``
都会触发 service 层的 ``_probeServerVersion``（best-effort 版本探测）⇒ **真去连一次
生产库** ⇒ 假密码 ⇒ 连续 28 次失败登录 ⇒ 触发 Oracle 默认策略把生产账号锁死，
业务全线 ORA-28000。

三条防线，任何一条破了都不会再出这种事故：

1. **测试侧**：``backend/app/tests/`` 下不得出现生产主机 IP 字面量（AST 级，不靠正则——
   正则会被注释和文档字符串里的说明文字命中）。
2. **脚本侧**：仓内脚本不得硬编码生产连接账号（``{"username": "ZJTH"}`` 形态）；
   连接参数必须从 ``data_source`` 行取（单一事实源，不会过期）。
3. **探测侧**：``_probeServerVersion`` 失败只记 warning、不阻断 ⇒ 测试**照常全绿**，
   所以前两条防线是唯一能暴露问题的手段。

为什么用 AST 而不是正则：仓库既有约定「源码级守卫用 AST 别用正则」——正则会被**自己写的
注释**命中（假红），而字面量不出现时又可能空集假绿。
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

#: 生产 THBI Oracle 主机 IP。守卫文件自身用拼接构造，避免自我命中。
_PRODUCTION_HOST = "192.168.205." + "70"
#: 生产连接账号（schema owner 同名，但作为**账号**使用时禁止硬编码）。
_PRODUCTION_ACCOUNT = "ZJ" + "TH"

_BACKEND_ROOT = Path(__file__).resolve().parents[3]
_TESTS_ROOT = _BACKEND_ROOT / "app" / "tests"
_SCRIPTS_ROOT = _BACKEND_ROOT / "scripts"
#: 守卫文件自身（它必然含这些字面量的拼接形态与说明文字）。
_GUARD_FILES = {Path(__file__).name}


def _pyFiles(root: Path) -> list[Path]:
    return sorted(p for p in root.rglob("*.py") if p.name not in _GUARD_FILES)


def _stringConstants(tree: ast.AST) -> list[str]:
    return [
        node.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Constant) and isinstance(node.value, str)
    ]


def test_no_test_file_hardcodes_production_oracle_host() -> None:
    """集成/单测里不得出现生产 Oracle 主机 IP。

    命中即失败：测试连生产库 ⇒ 版本探测用假密码真登录 ⇒ 撞库锁账号。
    """
    offenders: list[str] = []
    for path in _pyFiles(_TESTS_ROOT):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        if any(c == _PRODUCTION_HOST for c in _stringConstants(tree)):
            offenders.append(str(path.relative_to(_BACKEND_ROOT)))
    assert offenders == [], (
        "以下测试文件硬编码了生产 Oracle 主机，测试会真连生产库（假密码 ⇒ 撞库锁账号）："
        f"{offenders}。请改用假主机（如 192.0.2.70 保留网段）。"
    )


def test_no_script_hardcodes_production_account_as_username() -> None:
    """脚本不得把生产连接账号写死成 dict 字面量（``{"username": "ZJTH"}``）。

    连接参数必须从 ``data_source`` 行取 —— 那是单一事实源；写死会在账号轮换后
    变成"用旧账号 + 旧密码"的定时炸弹。
    """
    offenders: list[str] = []
    for path in _pyFiles(_SCRIPTS_ROOT):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Dict):
                continue
            for key, value in zip(node.keys, node.values, strict=True):
                if (
                    isinstance(key, ast.Constant)
                    and key.value == "username"
                    and isinstance(value, ast.Constant)
                    and value.value == _PRODUCTION_ACCOUNT
                ):
                    offenders.append(f"{path.relative_to(_BACKEND_ROOT)}:{node.lineno}")
    assert offenders == [], (
        "以下脚本硬编码了生产连接账号，请改为从 data_source 行取连接参数："
        f"{offenders}。"
    )


def test_guard_actually_detects_violations(tmp_path: Path) -> None:
    """守卫自身必须能抓到违规（防空集假绿）。

    造两个违规样例：测试文件里的生产 IP、脚本里的硬编码账号，断言都被识别。
    """
    badTest = tmp_path / "test_bad.py"
    badTest.write_text(f'HOST = "{_PRODUCTION_HOST}"\n', encoding="utf-8")
    badScript = tmp_path / "bad_script.py"
    badScript.write_text(
        f'PAYLOAD = {{"name": "x", "username": "{_PRODUCTION_ACCOUNT}"}}\n',
        encoding="utf-8",
    )

    tree = ast.parse(badTest.read_text(encoding="utf-8"))
    assert any(c == _PRODUCTION_HOST for c in _stringConstants(tree)), "IP 违规未被识别"

    tree = ast.parse(badScript.read_text(encoding="utf-8"))
    hit = False
    for node in ast.walk(tree):
        if not isinstance(node, ast.Dict):
            continue
        for key, value in zip(node.keys, node.values, strict=True):
            if (
                isinstance(key, ast.Constant)
                and key.value == "username"
                and isinstance(value, ast.Constant)
                and value.value == _PRODUCTION_ACCOUNT
            ):
                hit = True
    assert hit, "硬编码账号违规未被识别"


@pytest.mark.parametrize("rootName", ["app/tests", "scripts"])
def test_guard_roots_exist(rootName: str) -> None:
    """守卫扫描的目录必须存在（路径写错 ⇒ 扫描空集 ⇒ 假绿）。"""
    assert (_BACKEND_ROOT / rootName).is_dir()
