"""P1-04 · V1.4「运行态语义编译」C4 契约单测（纯逻辑，不连库）。

覆盖验收矩阵：
- C01 合法语义输入 → 契约字段齐全（粒度 / 时间 / 语义版本 / 来源 / 指标单位）
- C02 非法关联 / 非法输入 → fail-closed + 稳定原因码（不返回猜测结果）
- C03 越权组织 / 未知主体 → fail-closed（组织不可扩权）
- C04 同一输入重复编译 → 确定性（queryHash 与输出逐字一致，不含易变时间）
- C05 未发布 / 已失效语义版本 → 不进入运行态编译

C06 / C07 见同目录 ``test_v14_p104_runtime.py``。
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pydantic
import pytest

from app.domain.controlled_query_schemas import (
    C4_CONTRACT_VERSION,
    C4_REASON_CONDITION_INVALID,
    C4_REASON_CONDITION_VALUE_INVALID,
    C4_REASON_DIMENSION_INVALID,
    C4_REASON_GRAIN_PROPERTY_INVALID,
    C4_REASON_GRAIN_UNSUPPORTED,
    C4_REASON_INSTANCE_KEY_AMBIGUOUS,
    C4_REASON_INSTANCE_KEY_INCOMPLETE,
    C4_REASON_METRIC_CLASS_MISMATCH,
    C4_REASON_METRIC_NOT_FOUND,
    C4_REASON_OBJECT_NOT_FOUND,
    C4_REASON_OBJECT_NOT_QUERYABLE,
    C4_REASON_ORG_FORBIDDEN,
    C4_REASON_PAGINATION_INVALID,
    C4_REASON_PROPERTY_NOT_BOUND,
    C4_REASON_PROPERTY_NOT_IN_CLASS,
    C4_REASON_RELEASE_DOMAIN_MISMATCH,
    C4_REASON_RELEASE_INACTIVE,
    C4_REASON_SOURCE_NOT_ALLOWED,
    C4_REASON_SOURCE_NOT_BOUND,
    C4_REASON_SUBJECT_UNRESOLVED,
    C4_REASON_TIME_PROPERTY_INVALID,
    C4_REASON_TIME_WINDOW_INVALID,
    ControlledQueryConflictError,
    ControlledQueryForbiddenError,
    ControlledQueryInvalidError,
    ControlledQueryRequest,
)
from app.domain.semantic_manifest_schema import validateManifest
from app.domain.semantic_version import SemanticVersionRef
from app.services.controlled_query_compiler import compileControlledQueryPlan
from app.tests._v14_p104_support import (
    DATASOURCE_NAME,
    HEADER_CLASS,
    OBJECT_CODE,
    UNRELATED_OBJECT,
    adminActor,
    sampleControlledManifest,
    userActor,
)

_TODAY = date(2026, 12, 20)


def _release(**overrides) -> SemanticVersionRef:
    base = dict(
        releaseId=7,
        version="2026.12.20-1",
        manifestHash="a" * 64,
        schemaVersion="v2",
        domainCode="PROCUREMENT",
        status="ACTIVE",
        baseReleaseId=5,
    )
    base.update(overrides)
    return SemanticVersionRef(**base)


def _request(**overrides) -> ControlledQueryRequest:
    body = {
        "objectCode": OBJECT_CODE,
        "conditions": [
            {"property": "line_status", "operator": "EQ", "value": "OPEN"},
            {"property": "region", "operator": "IN", "values": ["EAST"]},
        ],
        "dimensions": ["supplier_code"],
        "metrics": ["overdue_open_qty"],
        "grain": {"timeUnit": "MONTH", "timeProperty": "order_date"},
        "timeWindow": {"dateFrom": "2026-01-01", "dateTo": "2026-04-01"},
        "pagination": {"limit": 10, "offset": 20},
        "orgCodes": ["A"],
    }
    body.update(overrides)
    return ControlledQueryRequest.model_validate(body)


def _compile(
    request: ControlledQueryRequest | None = None,
    *,
    manifest: dict | None = None,
    release: SemanticVersionRef | None = None,
    actor=None,
    today: date = _TODAY,
):
    return compileControlledQueryPlan(
        request or _request(),
        manifest if manifest is not None else sampleControlledManifest(),
        release=release or _release(),
        actor=actor or userActor(departments=("A", "B")),
        today=today,
    )


# ---------------------------------------------------------------------------
# C01：合法输入 → 契约字段齐全
# ---------------------------------------------------------------------------


def test_c01_manifest_sample_is_valid_v2() -> None:
    validateManifest(sampleControlledManifest())


def test_c01_valid_input_compiles_all_contract_fields() -> None:
    compiled = _compile()
    plan = compiled.plan

    assert plan.contract_version == C4_CONTRACT_VERSION
    assert plan.object_code == OBJECT_CODE
    assert plan.object_name == "采购订单行"
    assert plan.header_class_name == HEADER_CLASS
    # 语义版本标识（复用 ONT-03 发布版本）
    assert plan.semantic_version == "2026.12.20-1"
    assert plan.semantic_release_id == 7
    assert plan.semantic_manifest_hash == "a" * 64
    assert plan.semantic_schema_version == "v2"
    assert plan.semantic_release_domain == "PROCUREMENT"
    assert plan.semantic_release_status == "ACTIVE"
    assert plan.semantic_base_release_id == 5
    # 来源由服务端解析（来自发布绑定）
    assert plan.source.datasource_name == DATASOURCE_NAME
    assert plan.source.binding_role == "BASE"
    assert plan.source.source_key == f"{DATASOURCE_NAME}:THBI.DWD_PURCHASE_ORDER_DTL"
    # 语义字段
    assert plan.dimensions == ["supplier_code"]
    assert [item.metric_name for item in plan.metrics] == ["overdue_open_qty"]
    metric = plan.metrics[0]
    assert metric.unit == "件"
    assert metric.kpi_codes == ["KPI_OVERDUE_QTY"]
    assert metric.grain_keys == ["order_date"]
    assert plan.unit == "件"
    assert [item.model_dump() for item in plan.filters] == [
        {
            "property": "line_status",
            "operator": "EQ",
            "value": "OPEN",
            "values": [],
        },
        {
            "property": "region",
            "operator": "IN",
            "value": None,
            "values": ["EAST"],
        },
    ]
    assert plan.effective_org_codes == ["A"]
    assert plan.grain.time_unit == "MONTH"
    assert plan.grain.time_property == "order_date"
    assert plan.time_window is not None
    assert plan.time_window.date_from == "2026-01-01"
    assert plan.time_window.date_to == "2026-04-01"
    assert plan.time_window.boundary == "LEFT_CLOSED_RIGHT_OPEN"
    assert plan.pagination.limit == 10
    assert plan.pagination.offset == 20
    assert plan.pagination.next_offset == 30
    assert plan.pagination.order_by == [
        "supplier_code",
        "org_code",
        "po_no",
        "po_line",
    ]
    assert plan.instance_key_contract.org_property == "org_code"
    assert plan.instance_key_contract.key_properties == [
        "org_code",
        "po_no",
        "po_line",
    ]
    assert len(plan.query_hash) == 64
    assert plan.rows == []
    assert plan.total is None
    # 同一份语义事实不输出物理列 / SQL 文本
    dumped = plan.model_dump_json(by_alias=True)
    assert "OPEN_QTY" not in dumped
    assert "ORDER_AMT" not in dumped
    assert "SELECT " not in dumped


def test_c01_inherited_property_and_instance_ref_row_key() -> None:
    manifest = sampleControlledManifest()
    # 给头类加父类：父类属性应在子类可解析（含继承链）
    manifest["classes"].append(
        {
            "className": "BaseOrder",
            "classAlias": "订单基类",
            "description": None,
            "sourceTable": None,
            "objectType": "Transaction",
            "objectOwner": None,
            "parentClassName": None,
            "properties": [
                {
                    "propertyName": "po_no",
                    "propertyAlias": "订单号",
                    "businessAliases": [],
                    "description": None,
                    "dataType": "STRING",
                    "isPrimaryKey": False,
                    "isForeignKey": False,
                    "refClassName": None,
                    "sourceColumn": "PO_NO",
                    "unit": None,
                    "allowedValues": [],
                    "isNotNull": None,
                    "minValue": None,
                    "maxValue": None,
                    "regexPattern": None,
                }
            ],
        }
    )
    manifest["classes"][0]["parentClassName"] = "BaseOrder"
    request = _request(
        dimensions=["po_no"],
        conditions=[],
        metrics=[],
        grain={"timeUnit": "NONE"},
        timeWindow=None,
        instanceRef={
            "orgCode": "A",
            "key": {"po_no": "PO01", "po_line": "10"},
        },
    )
    plan = _compile(request, manifest=manifest).plan

    assert plan.dimensions == ["po_no"]
    assert plan.instance_ref is not None
    assert plan.instance_ref.org_code == "A"
    assert plan.instance_ref.key == {
        "org_code": "A",
        "po_line": "10",
        "po_no": "PO01",
    }
    assert plan.instance_ref.row_key == (
        f"{plan.source.source_key}|org=A|po_no=PO01|po_line=10"
    )
    assert plan.unit is None


def test_c01_months_back_uses_left_closed_right_open_window() -> None:
    request = _request(
        timeWindow={"monthsBack": 6},
        grain={"timeUnit": "MONTH", "timeProperty": "order_date"},
    )
    plan = _compile(request, today=date(2026, 12, 20)).plan

    # monthsBackWindow(2026-12-20, 6) = [2026-06-20, 2026-12-20)
    assert plan.time_window.date_from == "2026-06-20"
    assert plan.time_window.date_to == "2026-12-20"
    assert plan.time_window.boundary == "LEFT_CLOSED_RIGHT_OPEN"


# ---------------------------------------------------------------------------
# C02：非法关联 / 输入 → fail-closed + 稳定原因码
# ---------------------------------------------------------------------------


def _expect_invalid(code: str, request: ControlledQueryRequest, **kwargs) -> None:
    with pytest.raises(ControlledQueryInvalidError) as caught:
        _compile(request, **kwargs)
    assert caught.value.code == code
    assert caught.value.details["code"] == code


def test_c02_object_not_found() -> None:
    _expect_invalid(
        C4_REASON_OBJECT_NOT_FOUND,
        _request(objectCode="NO_SUCH_OBJECT"),
    )


def test_c02_object_not_queryable_when_domain_disabled_or_no_source_table() -> None:
    manifest = sampleControlledManifest()
    manifest["domains"][0]["enabled"] = False
    _expect_invalid(
        C4_REASON_OBJECT_NOT_QUERYABLE, _request(), manifest=manifest
    )
    manifest2 = sampleControlledManifest()
    manifest2["classes"][0]["sourceTable"] = None
    _expect_invalid(
        C4_REASON_OBJECT_NOT_QUERYABLE, _request(), manifest=manifest2
    )


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"dimensions": ["no_such_prop"]}, C4_REASON_PROPERTY_NOT_IN_CLASS),
        (
            {
                "conditions": [
                    {"property": "no_such_prop", "operator": "EQ", "value": "x"}
                ]
            },
            C4_REASON_PROPERTY_NOT_IN_CLASS,
        ),
        ({"dimensions": ["supplier_code", "supplier_code"]}, C4_REASON_DIMENSION_INVALID),
        ({"dimensions": [""]}, C4_REASON_DIMENSION_INVALID),
        ({"metrics": ["no_such_metric"]}, C4_REASON_METRIC_NOT_FOUND),
        ({"metrics": ["unrelated_metric"]}, C4_REASON_METRIC_CLASS_MISMATCH),
        (
            {
                "conditions": [
                    {"property": "line_status", "operator": "EQ", "value": "BAD"}
                ]
            },
            C4_REASON_CONDITION_VALUE_INVALID,
        ),
        (
            {
                "conditions": [
                    {"property": "ordered_qty", "operator": "EQ", "value": -1}
                ]
            },
            C4_REASON_CONDITION_VALUE_INVALID,
        ),
        (
            {
                "conditions": [
                    {"property": "ordered_qty", "operator": "EQ", "value": "abc"}
                ]
            },
            C4_REASON_CONDITION_VALUE_INVALID,
        ),
        (
            {
                "conditions": [
                    {"property": "line_status", "operator": "DROP", "value": "A"}
                ]
            },
            C4_REASON_CONDITION_INVALID,
        ),
        (
            {
                "conditions": [
                    {"property": "line_status", "operator": "IN", "values": []}
                ]
            },
            C4_REASON_CONDITION_INVALID,
        ),
        (
            {
                "conditions": [
                    {"property": "line_status", "operator": "IS_NULL", "value": "x"}
                ]
            },
            C4_REASON_CONDITION_INVALID,
        ),
        (
            {
                "conditions": [
                    {"property": "ordered_qty", "operator": "BETWEEN", "values": [10, 1]}
                ]
            },
            C4_REASON_CONDITION_VALUE_INVALID,
        ),
        (
            {"timeWindow": {"dateFrom": "2026-01-01", "dateTo": "2026-01-01"}},
            C4_REASON_TIME_WINDOW_INVALID,
        ),
        (
            {
                "timeWindow": {
                    "dateFrom": "2026-01-01",
                    "dateTo": "2026-02-01",
                    "monthsBack": 3,
                }
            },
            C4_REASON_TIME_WINDOW_INVALID,
        ),
        (
            {"timeWindow": {"monthsBack": 99}},
            C4_REASON_TIME_WINDOW_INVALID,
        ),
        (
            {
                "timeWindow": {
                    "property": "supplier_code",
                    "dateFrom": "2026-01-01",
                    "dateTo": "2026-02-01",
                }
            },
            C4_REASON_TIME_PROPERTY_INVALID,
        ),
        ({"grain": {"timeUnit": "FORTNIGHT"}}, C4_REASON_GRAIN_UNSUPPORTED),
        (
            {"grain": {"timeUnit": "MONTH", "timeProperty": "supplier_code"}},
            C4_REASON_GRAIN_PROPERTY_INVALID,
        ),
        (
            {"grain": {"timeUnit": "MONTH", "timeProperty": None}},
            C4_REASON_GRAIN_PROPERTY_INVALID,
        ),
        ({"pagination": {"limit": 0, "offset": 0}}, C4_REASON_PAGINATION_INVALID),
        ({"pagination": {"limit": 201, "offset": 0}}, C4_REASON_PAGINATION_INVALID),
        ({"pagination": {"limit": 10, "offset": -1}}, C4_REASON_PAGINATION_INVALID),
        ({"source": "OTHER_DS:TABLE"}, C4_REASON_SOURCE_NOT_ALLOWED),
        (
            {"instanceRef": {"orgCode": "A", "key": {}}},
            C4_REASON_INSTANCE_KEY_INCOMPLETE,
        ),
        (
            {
                "instanceRef": {
                    "orgCode": "A",
                    "key": {"po_no": "PO01", "po_line": "10", "org_code": "B"},
                }
            },
            C4_REASON_INSTANCE_KEY_INCOMPLETE,
        ),
        (
            {"instanceRef": {"orgCode": "A", "key": {"po_no": "PO01"}}},
            C4_REASON_INSTANCE_KEY_INCOMPLETE,
        ),
    ],
)
def test_c02_illegal_association_and_input_fail_closed(
    overrides: dict, code: str
) -> None:
    _expect_invalid(code, _request(**overrides))


def test_c02_property_not_bound_when_missing_from_source_binding() -> None:
    manifest = sampleControlledManifest()
    binding = manifest["sourceBindings"][0]
    binding["properties"] = [
        item for item in binding["properties"] if item["propertyName"] != "amount"
    ]
    _expect_invalid(
        C4_REASON_PROPERTY_NOT_BOUND,
        _request(dimensions=["amount"]),
        manifest=manifest,
    )


def test_c02_instance_key_ambiguous_when_binding_lacks_org_key() -> None:
    manifest = sampleControlledManifest()
    binding = manifest["sourceBindings"][0]
    binding["properties"] = [
        item for item in binding["properties"] if item["propertyName"] != "org_code"
    ]
    _expect_invalid(
        C4_REASON_INSTANCE_KEY_AMBIGUOUS,
        _request(instanceRef={"orgCode": "A", "key": {"po_no": "PO01", "po_line": "10"}}),
        manifest=manifest,
    )


def test_c02_source_not_bound_when_no_binding() -> None:
    manifest = sampleControlledManifest()
    manifest["sourceBindings"] = [
        item for item in manifest["sourceBindings"] if item["className"] != HEADER_CLASS
    ]
    _expect_invalid(C4_REASON_SOURCE_NOT_BOUND, _request(), manifest=manifest)


def test_c02_request_dto_rejects_arbitrary_sql_and_forged_authority_fields() -> None:
    base = {"objectCode": OBJECT_CODE}
    for forbiddenField, value in (
        ("sql", "SELECT * FROM secret"),
        ("rawSql", "DELETE FROM x"),
        ("where", "1=1"),
        ("datasourceId", 9),
        ("roles", ["admin"]),
        ("userId", 1),
    ):
        with pytest.raises(pydantic.ValidationError):
            ControlledQueryRequest.model_validate({**base, forbiddenField: value})


def test_c02_source_narrowing_accepts_server_allowed_source_and_normalizes() -> None:
    plan = _compile(
        _request(source=f"{DATASOURCE_NAME}:THBI.DWD_PURCHASE_ORDER_DTL")
    ).plan
    assert plan.source.datasource_name == DATASOURCE_NAME
    assert plan.source.source_key == f"{DATASOURCE_NAME}:THBI.DWD_PURCHASE_ORDER_DTL"


def test_c02_unrelated_object_allowed_for_its_own_metric() -> None:
    # 对照组：unrelated_metric 只对 UNRELATED_OBJ 是合法关联（不是一刀切拒绝）
    plan = _compile(
        _request(
            objectCode=UNRELATED_OBJECT,
            conditions=[],
            dimensions=["other_id"],
            metrics=["unrelated_metric"],
            grain={"timeUnit": "NONE"},
            timeWindow=None,
            orgCodes=[],
        ),
        actor=adminActor(),
    ).plan
    assert plan.object_code == UNRELATED_OBJECT
    assert [m.metric_name for m in plan.metrics] == ["unrelated_metric"]
    assert plan.effective_org_codes is None


# ---------------------------------------------------------------------------
# C03：越权组织 / 未知主体 fail-closed
# ---------------------------------------------------------------------------


def test_c03_org_outside_actor_departments_is_forbidden() -> None:
    with pytest.raises(ControlledQueryForbiddenError) as caught:
        _compile(
            _request(orgCodes=["B"]),
            actor=userActor(departments=("A",)),
        )
    assert caught.value.code == C4_REASON_ORG_FORBIDDEN
    assert caught.value.details == {"code": C4_REASON_ORG_FORBIDDEN}


def test_c03_actor_without_departments_is_forbidden() -> None:
    with pytest.raises(ControlledQueryForbiddenError) as caught:
        _compile(
            _request(orgCodes=[]),
            actor=userActor(departments=()),
        )
    assert caught.value.code == C4_REASON_ORG_FORBIDDEN


def test_c03_instance_ref_org_outside_actor_scope_is_forbidden() -> None:
    with pytest.raises(ControlledQueryForbiddenError) as caught:
        _compile(
            _request(
                instanceRef={
                    "orgCode": "B",
                    "key": {"po_no": "PO01", "po_line": "10"},
                },
                orgCodes=["A", "B"],
            ),
            actor=userActor(departments=("A",)),
        )
    assert caught.value.code == C4_REASON_ORG_FORBIDDEN


def test_c03_subject_without_user_id_is_rejected() -> None:
    actor = SimpleNamespace(
        subject="ghost",
        userId=None,
        roleCodes=("admin",),
        departmentCodes=(),
        isAdmin=True,
    )
    with pytest.raises(ControlledQueryForbiddenError) as caught:
        _compile(actor=actor)
    assert caught.value.code == C4_REASON_SUBJECT_UNRESOLVED


def test_c03_admin_can_narrow_to_any_org_but_request_is_echoed() -> None:
    plan = _compile(
        _request(orgCodes=["D5"]),
        actor=adminActor(),
    ).plan
    assert plan.effective_org_codes == ["D5"]


def test_c03_role_override_in_request_never_changes_scope() -> None:
    # 请求 DTO 根本没有 roles/userId/org 授权字段（extra=forbid 在 DTO 边界拒）。
    with pytest.raises(pydantic.ValidationError):
        _request(roles=["admin"])
    # 非管理员传自己组织 → 仍按服务端可见组织（交集）执行。
    plan = _compile(
        _request(orgCodes=["A"]),
        actor=userActor(departments=("A",)),
    ).plan
    assert plan.effective_org_codes == ["A"]


# ---------------------------------------------------------------------------
# C04：确定性
# ---------------------------------------------------------------------------


def test_c04_same_input_compiles_identically() -> None:
    request = _request()
    first = _compile(request)
    second = _compile(request)

    assert first.plan.query_hash == second.plan.query_hash
    assert first.plan.model_dump(by_alias=True) == second.plan.model_dump(by_alias=True)


def test_c04_explicit_window_hash_independent_of_today() -> None:
    request = _request()
    early = _compile(request, today=date(2020, 1, 1))
    late = _compile(request, today=date(2030, 12, 31))

    assert early.plan.query_hash == late.plan.query_hash
    assert early.plan.time_window == late.plan.time_window


def test_c04_semantic_change_changes_query_hash() -> None:
    base = _compile(_request()).plan
    changed = _compile(_request(pagination={"limit": 11, "offset": 20})).plan

    assert base.query_hash != changed.query_hash


# ---------------------------------------------------------------------------
# C05：发布版本裁决（纯核心侧纵深）
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("status", ["DRAFT", "VALIDATED", "ARCHIVED"])
def test_c05_inactive_release_refused(status: str) -> None:
    with pytest.raises(ControlledQueryConflictError) as caught:
        _compile(release=_release(status=status))
    assert caught.value.code == C4_REASON_RELEASE_INACTIVE


def test_c05_release_domain_mismatch_refused() -> None:
    with pytest.raises(ControlledQueryConflictError) as caught:
        _compile(release=_release(domainCode="QUALITY"))
    assert caught.value.code == C4_REASON_RELEASE_DOMAIN_MISMATCH


def test_c05_global_release_serves_any_domain() -> None:
    plan = _compile(release=_release(domainCode=None)).plan
    assert plan.semantic_release_domain is None
    assert plan.semantic_release_status == "ACTIVE"


# ---------------------------------------------------------------------------
