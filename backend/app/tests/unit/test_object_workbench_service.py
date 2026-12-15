"""ONT-02 对象工作台的**纯逻辑**单测（作用域/共享判定/版本摘要/建模查重）。

为什么是单测而不是集成测试：``app.services.object_workbench_service`` 的核心
判定都是纯函数（作用域计算、共享判定、版本摘要、查重建议），用同步单测覆盖
既快又能给出**可信的覆盖率读数**（SQLAlchemy async 的 greenlet 切换会让
集成测试下的行覆盖读数失真，见本仓既有服务同样失真的现象）。

真实 PostgreSQL + 完整 API 链路的验收在
``app/tests/integration/test_ont_02_acceptance.py``。
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.domain.models import (
    BusinessObject,
    OntologyClass,
    OntologyJoin,
    OntologyMetric,
    OntologyMetricSource,
    OntologyProperty,
    OntologyRelation,
)
from app.services.object_workbench_access import (
    REASON_IDENTITY_UNKNOWN,
    REASON_NO_BINDING,
    REASON_NO_SOURCE_TABLE,
    resolveObjectTableAccess,
    splitSourceTable,
)
from app.services.object_workbench_service import (
    ROLE_HEADER,
    ROLE_RELATED,
    ObjectWorkbenchService,
    _fieldRevision,
    _objectRevision,
)

pytestmark = pytest.mark.asyncio


def _class(name: str, classId: int = 1, sourceTable: str | None = None):
    return OntologyClass(
        id=classId,
        class_name=name,
        source_table=sourceTable,
        version=1,
        created_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
        updated_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
    )


def _prop(classId: int, name: str, propId: int = 1, **kwargs):
    return OntologyProperty(
        id=propId,
        class_id=classId,
        property_name=name,
        data_type=kwargs.pop("data_type", "STRING"),
        is_primary_key=False,
        is_foreign_key=False,
        created_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
        updated_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
        **kwargs,
    )


def _object(code: str, headerClassId: int | None):
    return BusinessObject(
        code=code,
        name=code,
        header_class_id=headerClassId,
        primary_domain_id="PROCUREMENT",
        created_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
        updated_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
    )


def _otherDomainObject():
    """不同域且未绑类的对象 ⇒ 不进 PO 的同域导航。"""
    return BusinessObject(
        code="NCR",
        name="NCR",
        header_class_id=None,
        primary_domain_id="QUALITY",
        created_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
        updated_time=datetime(2026, 12, 15, tzinfo=timezone.utc),
    )


class TestRevisionDigest:
    def test_revision_is_stable_for_same_content(self) -> None:
        prop = _prop(1, "AMT", property_alias="金额", unit="元")
        assert _fieldRevision(prop) == _fieldRevision(prop)

    def test_revision_changes_when_content_changes(self) -> None:
        prop = _prop(1, "AMT", property_alias="金额")
        before = _fieldRevision(prop)
        prop.property_alias = "订单金额"
        assert _fieldRevision(prop) != before

    def test_revision_changes_when_updated_time_changes(self) -> None:
        prop = _prop(1, "AMT")
        before = _fieldRevision(prop)
        prop.updated_time = datetime(2026, 12, 16, tzinfo=timezone.utc)
        assert _fieldRevision(prop) != before

    def test_object_revision_depends_on_header_and_fields(self) -> None:
        assert _objectRevision(1, ["a", "b"]) == _objectRevision(1, ["b", "a"])
        assert _objectRevision(1, ["a"]) != _objectRevision(2, ["a"])
        assert _objectRevision(1, ["a"]) == _objectRevision(1, ["a"])


class TestScopeComputation:
    def test_scope_contains_header_and_one_hop_related_classes(self) -> None:
        objects = (_object("PO", 1), _object("PO_LINE", 2))
        joins = (
            OntologyJoin(
                id=1,
                source_class_id=1,
                source_columns=["A"],
                target_class_id=2,
                target_columns=["A"],
                join_type="INNER",
                relation_type="foreign_key",
                join_key="k1",
            ),
        )
        scopes = ObjectWorkbenchService._computeScopes(objects, joins, (), ())
        assert scopes["PO"] == frozenset({1, 2})
        assert scopes["PO_LINE"] == frozenset({1, 2})

    def test_unbound_object_has_empty_scope(self) -> None:
        scopes = ObjectWorkbenchService._computeScopes((_object("NCR", None),), (), (), ())
        assert scopes["NCR"] == frozenset()

    def test_reference_property_links_classes(self) -> None:
        objects = (_object("PO", 1),)
        props = (_prop(1, "SUPPLIER_ID", ref_class_id=9),)
        scopes = ObjectWorkbenchService._computeScopes(objects, (), (), props)
        assert scopes["PO"] == frozenset({1, 9})

    def test_owners_reflect_shared_classes(self) -> None:
        scopes = {"PO": frozenset({1, 2}), "PO_LINE": frozenset({2})}
        owners = ObjectWorkbenchService._computeOwners(scopes)
        assert owners[1] == frozenset({"PO"})
        assert owners[2] == frozenset({"PO", "PO_LINE"})


class TestModelingCheck:
    async def test_suggests_free_code_when_duplicated(self) -> None:
        assert ObjectWorkbenchService._suggestCode("PO", {"PO"}) == "PO_2"
        assert ObjectWorkbenchService._suggestCode("PO", {"PO", "PO_2"}) == "PO_3"
        assert ObjectWorkbenchService._suggestCode("PO", set()) == "PO"
        assert ObjectWorkbenchService._suggestCode(None, set()) is None


class TestAccessDecision:
    async def test_unbound_object_is_not_queryable(self) -> None:
        decision = await resolveObjectTableAccess(
            None,  # type: ignore[arg-type] - 未绑定分支不触库
            headerClass=None,
            userId=1,
        )
        assert decision.allowed is False
        assert decision.reason == REASON_NO_BINDING

    async def test_class_without_source_table_is_not_queryable(self) -> None:
        decision = await resolveObjectTableAccess(
            None,  # type: ignore[arg-type] - 无源表分支不触库
            headerClass=_class("NoSource"),
            userId=1,
        )
        assert decision.allowed is False
        assert decision.reason == REASON_NO_SOURCE_TABLE

    async def test_unknown_identity_is_rejected(self) -> None:
        decision = await resolveObjectTableAccess(
            None,  # type: ignore[arg-type] - 身份未知分支不触库
            headerClass=_class("HasSource", sourceTable="PURCHASE.T"),
            userId=None,
        )
        assert decision.allowed is False
        assert decision.reason == REASON_IDENTITY_UNKNOWN

    def test_split_source_table(self) -> None:
        assert splitSourceTable("PURCHASE.PURCHASE_ORDER") == (
            "PURCHASE",
            "PURCHASE_ORDER",
        )
        assert splitSourceTable("PURCHASE_ORDER") == (None, "PURCHASE_ORDER")
        assert splitSourceTable(None) == (None, None)
        assert splitSourceTable("") == (None, None)


class TestGraphParts:
    def _graph(self):
        classes = {
            1: _class("Header", 1, "PURCHASE.H"),
            2: _class("Line", 2, "PURCHASE.L"),
        }
        props = (
            _prop(1, "AMT", 10, property_alias="金额", unit="元", source_column="AMT"),
            _prop(2, "QTY", 11),
        )
        joins = (
            OntologyJoin(
                id=5,
                source_class_id=1,
                source_columns=["A"],
                target_class_id=2,
                target_columns=["A"],
                join_type="INNER",
                relation_type="foreign_key",
                join_key="k1",
            ),
        )
        relations = (
            OntologyRelation(
                id=6,
                source_class_id=1,
                target_class_id=2,
                relation_type="RELATED_TO",
            ),
        )
        metrics = (
            OntologyMetric(
                id=7,
                metric_name="M1",
                formula="SUM(AMT)",
                agg_function="SUM",
                target_class_id=1,
                status="DRAFT",
            ),
        )
        metricSources = (OntologyMetricSource(id=1, metric_id=7, class_id=2, role="BASE"),)
        return classes, props, joins, relations, metrics, metricSources

    def test_build_classes_marks_shared_and_role(self) -> None:
        classes, _, _, _, _, _ = self._graph()
        scopes = {"PO": frozenset({1, 2}), "PO_LINE": frozenset({2})}
        owners = ObjectWorkbenchService._computeOwners(scopes)
        from app.services.object_workbench_service import _ObjectGraph

        graph = _ObjectGraph(
            objects=(),
            classes=classes,
            properties=(),
            joins=(),
            relations=(),
            metrics=(),
            metricSources=(),
            attachedDomains={},
            scopes=scopes,
            owners=owners,
        )
        built = ObjectWorkbenchService()._buildClasses(graph, frozenset({1, 2}), classes[1])
        assert built[0].role == ROLE_HEADER
        assert built[1].role == ROLE_RELATED
        assert built[0].shared is False
        assert built[1].shared is True
        assert built[1].impact_object_codes == ["PO", "PO_LINE"]

    def test_build_relations_marks_missing_executable_join(self) -> None:
        classes, props, joins, relations, metrics, metricSources = self._graph()
        from app.services.object_workbench_service import _ObjectGraph

        graph = _ObjectGraph(
            objects=(),
            classes=classes,
            properties=props,
            joins=joins,
            relations=relations,
            metrics=metrics,
            metricSources=metricSources,
            attachedDomains={},
            scopes={"PO": frozenset({1, 2})},
            owners={},
        )
        scope = frozenset({1, 2})
        builtJoins = ObjectWorkbenchService._buildJoins(graph, scope)
        builtRelations = ObjectWorkbenchService._buildRelations(
            graph, scope, builtJoins
        )
        assert len(builtJoins) == 1
        assert builtRelations[0].has_executable_join is True

        graphNoJoin = _ObjectGraph(
            objects=(),
            classes=classes,
            properties=props,
            joins=(),
            relations=relations,
            metrics=metrics,
            metricSources=metricSources,
            attachedDomains={},
            scopes={"PO": frozenset({1, 2})},
            owners={},
        )
        emptyJoins = ObjectWorkbenchService._buildJoins(graphNoJoin, scope)
        emptyRelations = ObjectWorkbenchService._buildRelations(
            graphNoJoin, scope, emptyJoins
        )
        assert emptyJoins == []
        assert emptyRelations[0].has_executable_join is False

    def test_build_metrics_includes_source_class_metrics(self) -> None:
        classes, props, joins, relations, metrics, metricSources = self._graph()
        from app.services.object_workbench_service import _ObjectGraph

        graph = _ObjectGraph(
            objects=(),
            classes=classes,
            properties=props,
            joins=joins,
            relations=relations,
            metrics=metrics,
            metricSources=metricSources,
            attachedDomains={},
            scopes={"PO": frozenset({1, 2})},
            owners={},
        )
        built = ObjectWorkbenchService._buildMetrics(graph, frozenset({2}))
        assert [m.metric_name for m in built] == ["M1"]

    def test_build_fields_marks_shared_fields_not_editable(self) -> None:
        classes, props, _, _, _, _ = self._graph()
        from app.services.object_workbench_service import _ObjectGraph

        graph = _ObjectGraph(
            objects=(),
            classes=classes,
            properties=props,
            joins=(),
            relations=(),
            metrics=(),
            metricSources=(),
            attachedDomains={},
            scopes={"PO": frozenset({1, 2})},
            owners={1: frozenset({"PO"}), 2: frozenset({"PO", "PO_LINE"})},
        )
        fields = ObjectWorkbenchService()._buildFields(
            graph, frozenset({1, 2}), canMaintain=True
        )
        byId = {f.id: f for f in fields}
        assert byId[10].editable is True
        assert byId[10].impact_object_codes == []
        assert byId[10].source == "PURCHASE.H.AMT"
        assert byId[11].editable is False
        assert byId[11].impact_object_codes == ["PO", "PO_LINE"]

    def test_build_siblings_lists_same_domain_and_shared_class(self) -> None:
        classes, props, joins, relations, metrics, metricSources = self._graph()
        from app.services.object_workbench_service import _ObjectGraph

        graph = _ObjectGraph(
            objects=(_object("PO", 1), _object("PO_LINE", 2), _otherDomainObject()),
            classes=classes,
            properties=props,
            joins=joins,
            relations=relations,
            metrics=metrics,
            metricSources=metricSources,
            attachedDomains={},
            scopes={"PO": frozenset({1, 2}), "PO_LINE": frozenset({2})},
            owners={},
        )
        siblings = ObjectWorkbenchService._buildSiblings(
            graph, "PO", frozenset({1, 2})
        )
        codes = {s.code: s for s in siblings}
        # 当前对象自己**不在**同域导航里（页头已展示；重复出现会被读成「对象重合」）
        assert "PO" not in codes
        assert codes["PO_LINE"].relation == "RELATED"
        # 不同域且无共享类 ⇒ 不进同域导航
        assert "NCR" not in codes
