"""P1-05 · 安全评审回归（纯函数 / 无 DB）。

覆盖安全评审落地的纯判定与导出面约束：

- **H1**：判定「实体类型是否可见 / 是否业务对象」查**注册表**，不靠写死枚举；
- **M1 / L-P105-1**：授权口径的 fail-closed 与注册表为空的口径（已登记）；
- **L3**：关系报告导出文件以 0600 写出（产物含业务元数据）。

⚠️ 本文件在 ``unit/`` ⇒ CI unit 分片是路径 sha256 哈希 ⇒ **不需重算 CI 基线**。
"""

from __future__ import annotations

from typing import Any

from app.services.knowledge.document_search import _narrowByEntityType
from app.services.knowledge.relation_access import RelationAccessScope


def _registryScope(
    *, visible: frozenset[str], registry: frozenset[str]
) -> RelationAccessScope:
    return RelationAccessScope(
        visibleEntityTypes=visible,
        maxSecurityLevel="L1",
        isAdmin=False,
        registryLoaded=True,
        registryEntityTypes=registry,
    )


def test_h1_scope_checks_registry_not_hardcoded_enum() -> None:
    """H1：运行时新建的业务对象码（QUOT）在注册表里 ⇒ 必须按白名单收窄。"""
    scope = _registryScope(
        visible=frozenset({"SUPPLIER"}), registry=frozenset({"SUPPLIER", "QUOT"})
    )
    assert scope.allowsEntityType("SUPPLIER") is True
    assert scope.allowsEntityType("QUOT") is False, (
        "枚举外业务对象码不得无条件放行"
    )
    assert scope.allowsEntityType("ONTOLOGY_CLASS") is True, "知识对象域放行"
    assert scope.allowsEntityType("NOT_IN_REGISTRY") is False, "未注册类型 fail-closed"


def test_h1_search_narrowing_uses_registry_scope() -> None:
    """H1：文档检索收敛同样走 RelationAccessScope（不依赖硬编码类型枚举）。"""
    scope = _registryScope(
        visible=frozenset({"SUPPLIER"}), registry=frozenset({"SUPPLIER", "QUOT"})
    )
    narrowed = _narrowByEntityType(
        {
            "DOC-1": {
                ("SUPPLIER", "SUP-1"),
                ("QUOT", "QUOT-1"),
                ("ONTOLOGY_CLASS", "DIM_PO"),
            }
        },
        scope,
    )
    assert narrowed == {
        "DOC-1": {("SUPPLIER", "SUP-1"), ("ONTOLOGY_CLASS", "DIM_PO")}
    }, "注册表内的不可见业务类型必须被收窄；知识对象域保留"


def test_l_p105_1_empty_registry_is_unjudgeable_not_fail_open_enum() -> None:
    """L-P105-1（已登记）：注册表为空 ⇒ 口径不可判定 ⇒ 不收窄（管理面/空库）。"""
    empty = RelationAccessScope(
        visibleEntityTypes=frozenset(),
        maxSecurityLevel="L1",
        isAdmin=False,
        registryLoaded=False,
    )
    assert empty.allowsEntityType("SUPPLIER") is True
    assert empty.allowedEntityTypes() is None


def test_m1_unknown_security_level_fail_closed() -> None:
    """M1：未知密级 ⇒ 不可见（与既有 clause_evidence fail-closed 同口径）。"""
    from app.services.knowledge.relation_access import isLevelVisible

    assert isLevelVisible("unknown", "L3") is False
    assert isLevelVisible(" L2 ", "L2") is True


def test_l3_report_csv_is_written_0600(tmp_path: Any) -> None:
    """L3：关系报告产物含业务元数据 ⇒ 文件权限必须收紧为 0600。"""
    import stat

    from scripts.p105_relation_report import _writeCsv

    out = tmp_path / "relation-map.csv"
    _writeCsv(out, ("documentId", "entityKey"), [{"documentId": "DOC", "entityKey": "K1"}])
    assert stat.S_IMODE(out.stat().st_mode) == 0o600
    assert "K1" in out.read_text(encoding="utf-8")
