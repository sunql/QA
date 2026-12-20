"""D10 · V35 「Schema 指纹算法」与「L3 指标桶」证据固化。

**背景（V35）**：
1. ``schema_introspection_service`` 的**模块 docstring** 写「按 (datasource_id,
   schema_name) 唯一 + **MD5** 版本」，而实现 ``_schemaVersion`` 用的是
   **sha256**（64 位十六进制）⇒ 注释撒谎（代码行为本身正确 ⇒ 属 P2 文档漂移）。
2. ``routing_metrics_service._ROUTING_LAYERS`` 仍含 ``"L3"``，
   但**生产写路径从不写 ``routing_layer="L3"``**（只写 L1 / L1C / L2 / L4）
   ⇒ L3 桶恒为空；前端已删除 L3（``frontend/src/types/routingMetrics.ts``）。

**本用例的作用**：把「注释与实现一致」和「L3 桶恒空」两件事**变成可执行的证据**，
供 D10 的对照表引用；**不改产品行为**（L3 常量是否从聚合层删除属
chat/routing 模块作者的处置，见差异清单）。
"""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

import pytest

from app.services.schema_introspection_service import _schemaVersion

_APP_ROOT = Path(__file__).resolve().parents[2]

#: 生产写路径允许出现的 routing_layer 取值（与 chat_constants 的常量表一致）。
_EXPECTED_ROUTING_LAYER_VALUES = {"L1", "L1C", "L1B", "L2", "L4"}


class TestSchemaVersionHash:
    def test_schema_version_is_sha256_hex_of_canonical_json(self) -> None:
        """版本指纹 = 规范化 JSON 的 sha256（64 位十六进制），不是 MD5（32 位）。"""
        schemaData = [{"table": "T1", "columns": [{"name": "C1"}]}]
        canonical = json.dumps(
            schemaData, sort_keys=True, ensure_ascii=False, separators=(",", ":")
        )
        expected = hashlib.sha256(canonical.encode("utf-8")).hexdigest()

        version = _schemaVersion(schemaData)
        assert version == expected, "schema 版本指纹与 sha256(规范化 JSON) 不一致"
        assert len(version) == 64, f"schema 版本指纹应为 64 位十六进制，实际 {len(version)} 位"
        assert hashlib.md5(canonical.encode("utf-8")).hexdigest() != version, (
            "schema 版本指纹退化成了 MD5"
        )

    def test_schema_version_is_stable_and_key_order_independent(self) -> None:
        """键序不同的等价结构必须得到同一指纹（sort_keys 生效）。"""
        first = _schemaVersion([{"a": 1, "b": 2}])
        second = _schemaVersion([{"b": 2, "a": 1}])
        assert first == second


def _collectRoutingLayerLiterals() -> set[str]:
    """AST 扫描生产代码里 ``routing_layer=`` 赋值的字面量/常量引用取值。"""
    constants: dict[str, str] = {}
    literals: set[str] = set()

    for path in sorted(_APP_ROOT.rglob("*.py")):
        if "tests" in path.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if (
                        isinstance(target, ast.Name)
                        and isinstance(node.value, ast.Constant)
                        and isinstance(node.value.value, str)
                    ):
                        constants[target.id] = node.value.value
            if isinstance(node, ast.Call):
                for keyword in node.keywords:
                    if keyword.arg != "routing_layer":
                        continue
                    if isinstance(keyword.value, ast.Constant) and isinstance(
                        keyword.value.value, str
                    ):
                        literals.add(keyword.value.value)
                    elif isinstance(keyword.value, ast.Name):
                        resolved = constants.get(keyword.value.id)
                        if resolved is not None:
                            literals.add(resolved)
    return literals


class TestRoutingMetricsL3Bucket:
    def test_production_never_writes_routing_layer_l3(self) -> None:
        """生产写路径不产生 "L3" ⇒ routing_metrics 的 L3 桶恒为空（前端已删 L3）。"""
        literals = _collectRoutingLayerLiterals()
        assert literals, "未扫到任何 routing_layer 赋值（扫描口径失效，需修用例）"
        assert "L3" not in literals, (
            f"生产代码出现了 routing_layer=\"L3\"（实测取值：{sorted(literals)}）"
        )

    def test_written_routing_layers_are_known_values(self) -> None:
        """生产写路径只应出现已知层取值（L1 / L1C / L1B / L2 / L4）。"""
        literals = _collectRoutingLayerLiterals()
        unknown = literals - _EXPECTED_ROUTING_LAYER_VALUES
        assert not unknown, f"出现未知 routing_layer 取值：{sorted(unknown)}"


class TestSchemaIntrospectionDocstring:
    def test_module_docstring_does_not_claim_md5(self) -> None:
        """模块 docstring 不得再写「MD5 版本」（实现是 sha256）。"""
        source = (
            _APP_ROOT / "services" / "schema_introspection_service.py"
        ).read_text(encoding="utf-8")
        moduleDoc = ast.get_docstring(ast.parse(source)) or ""
        assert "MD5" not in moduleDoc and "md5" not in moduleDoc, (
            "模块 docstring 仍宣称 MD5（实现是 sha256）"
        )


@pytest.mark.parametrize("moduleName", ["app.services.schema_introspection_service"])
def test_schema_version_helper_is_importable(moduleName: str) -> None:
    """指纹函数可从服务模块导入（文档引用的符号名要真实存在）。"""
    module = __import__(moduleName, fromlist=["_schemaVersion"])
    assert callable(module._schemaVersion)
