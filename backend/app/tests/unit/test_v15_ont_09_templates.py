"""ONT-09 · 行业模板与导入预检（校验器 / Excel 读写）单测。

纯逻辑用例（不触库）：放在 ``unit/``（CI 按路径 sha256 哈希分片，无需重算基线）。
覆盖验收矩阵：
- C01 未知版本 / 缺必填列 / 重复编码 / 约束错误：明确文件、行列、字段与修复提示
- C02 乱序父子可解析；缺引用 / 循环继承定位到原行
- 模板目录：采购 / 供应商 / 物料三套自包含模板全部通过校验
- Excel ⇄ JSON 规范结构等价
"""

from __future__ import annotations

from copy import deepcopy
from io import BytesIO

from openpyxl import Workbook, load_workbook

from app.services.ontology_template_catalog import (
    getBuiltinTemplate,
    listBuiltinTemplateSummaries,
    templateCodes,
)
from app.services.ontology_template_excel import (
    CLASS_SHEET,
    CLASS_HEADERS,
    META_SHEET,
    PROPERTY_HEADERS,
    PROPERTY_SHEET,
    buildTemplateWorkbook,
    parseExcelTemplate,
)
from app.services.ontology_template_common import TEMPLATE_SCHEMA_VERSION
from app.services.ontology_template_json import parseJsonTemplate

# ---------------------------------------------------------------------------
# 辅助构造
# ---------------------------------------------------------------------------


def _minimalTemplate(**overrides):
    payload = {
        "schemaVersion": TEMPLATE_SCHEMA_VERSION,
        "templateCode": "mini",
        "templateName": "最小模板",
        "templateVersion": "1.0.0",
        "description": "测试用",
        "classes": [
            {
                "code": "PARENT",
                "alias": "父类",
                "sourceTable": "PARENT",
                "objectType": "Master",
                "responsibleDepartment": "dept_a",
            },
            {
                "code": "CHILD",
                "alias": "子类",
                "sourceTable": "CHILD",
                "objectType": "Transaction",
                "parentCode": "PARENT",
                "responsibleDepartment": "dept_a",
                "responsibleUser": "u1",
            },
        ],
        "properties": [
            {
                "classCode": "PARENT",
                "code": "P_ID",
                "alias": "主键",
                "dataType": "STRING",
                "isPrimaryKey": True,
                "sourceColumn": "P_ID",
                "constraints": {"notNull": True},
            },
            {
                "classCode": "CHILD",
                "code": "C_PARENT_ID",
                "alias": "父键",
                "dataType": "STRING",
                "isForeignKey": True,
                "refClassCode": "PARENT",
                "sourceColumn": "C_PARENT_ID",
            },
        ],
        "joins": [
            {
                "code": "CHILD_TO_PARENT",
                "sourceClassCode": "CHILD",
                "sourceColumns": ["C_PARENT_ID"],
                "targetClassCode": "PARENT",
                "targetColumns": ["P_ID"],
                "joinType": "INNER",
                "relationType": "foreign_key",
            }
        ],
        "relations": [
            {
                "code": "PARENT_CONTAINS_CHILD",
                "sourceClassCode": "PARENT",
                "targetClassCode": "CHILD",
                "relationType": "CONTAINS",
                "description": "父包含子",
            }
        ],
    }
    payload.update(overrides)
    return payload


def _issueCodes(parsed) -> set[str]:
    return {i.code for i in parsed.issues}


# ---------------------------------------------------------------------------
# 内置模板目录（采购 / 供应商 / 物料）
# ---------------------------------------------------------------------------


def test_builtin_templates_cover_three_domains_and_validate() -> None:
    assert templateCodes() == ("procurement", "supplier", "material")
    for code in templateCodes():
        tpl = getBuiltinTemplate(code)
        assert tpl is not None
        assert tpl.schema_version == TEMPLATE_SCHEMA_VERSION
        assert tpl.template_version
        assert tpl.classes and tpl.properties and tpl.joins and tpl.relations
        assert all(c.responsible_department for c in tpl.classes)
        assert all(p.source_column for p in tpl.properties)
        parsed = parseJsonTemplate(tpl.model_dump(by_alias=True))
        assert not parsed.hasErrors, [(i.code, i.message) for i in parsed.issues]
        assert parsed.template is not None
        # 模板必须自包含（空环境引用可解析）
        unresolved = [
            i for i in parsed.issues if i.code == "MISSING_REFERENCE"
        ]
        assert unresolved == []


def test_builtin_templates_have_parent_child_relationships() -> None:
    expected = {
        "procurement": ("PROCUREMENT_DOCUMENT", "PURCHASE_ORDER"),
        "supplier": ("SUPPLIER_ENTITY", "SUPPLIER"),
        "material": ("MATERIAL_CATEGORY", "MATERIAL_SUBCATEGORY"),
    }
    for code, (parent, child) in expected.items():
        tpl = getBuiltinTemplate(code)
        assert tpl is not None
        byCode = {c.code: c for c in tpl.classes}
        assert parent in byCode and child in byCode
        assert byCode[child].parent_code == parent


def test_builtin_templates_summaries_match_actual_counts() -> None:
    summaries = listBuiltinTemplateSummaries()
    assert [s.template_code for s in summaries] == list(templateCodes())
    for summary in summaries:
        tpl = getBuiltinTemplate(summary.template_code)
        assert tpl is not None
        assert summary.class_count == len(tpl.classes)
        assert summary.property_count == len(tpl.properties)
        assert summary.join_count == len(tpl.joins)
        assert summary.relation_count == len(tpl.relations)


def test_builtin_templates_excel_json_roundtrip_equivalent() -> None:
    for code in templateCodes():
        tpl = getBuiltinTemplate(code)
        assert tpl is not None
        jsonParsed = parseJsonTemplate(tpl.model_dump(by_alias=True))
        excelBytes = buildTemplateWorkbook(tpl)
        excelParsed = parseExcelTemplate(excelBytes)
        assert not jsonParsed.hasErrors
        assert not excelParsed.hasErrors, [(i.code, i.message) for i in excelParsed.issues]
        assert jsonParsed.template is not None and excelParsed.template is not None
        assert (
            jsonParsed.template.model_dump(by_alias=True)
            == excelParsed.template.model_dump(by_alias=True)
        )


# ---------------------------------------------------------------------------
# C01：未知版本 / 缺必填列 / 重复编码 / 约束
# ---------------------------------------------------------------------------


def test_unknown_template_version_rejected_with_fix_hint() -> None:
    payload = _minimalTemplate(schemaVersion="ont-template/v99")
    parsed = parseJsonTemplate(payload, file_name="tpl.json")
    assert parsed.template is None
    assert parsed.hasErrors
    issue = next(i for i in parsed.issues if i.code == "UNKNOWN_VERSION")
    assert issue.file == "tpl.json"
    assert issue.path == "schemaVersion"
    assert issue.field == "schemaVersion"
    assert issue.value == "ont-template/v99"
    assert issue.fix_hint and TEMPLATE_SCHEMA_VERSION in issue.fix_hint


def test_missing_meta_required_fields() -> None:
    payload = _minimalTemplate()
    del payload["templateCode"]
    del payload["templateVersion"]
    parsed = parseJsonTemplate(payload)
    missing = {i.field for i in parsed.issues if i.code == "MISSING_REQUIRED_FIELD"}
    assert {"templateCode", "templateVersion"} <= missing
    assert all(i.fix_hint for i in parsed.issues if i.code == "MISSING_REQUIRED_FIELD")


def test_duplicate_class_code_reports_row_and_first_occurrence() -> None:
    payload = _minimalTemplate()
    payload["classes"].append(
        {"code": "PARENT", "alias": "重复父类", "responsibleDepartment": "dept_a"}
    )
    parsed = parseJsonTemplate(payload)
    assert parsed.hasErrors
    dup = next(i for i in parsed.issues if i.code == "DUPLICATE_CODE")
    assert dup.field == "code"
    assert dup.path == "classes[2].code"
    assert dup.value == "PARENT"
    assert "classes[0]" in dup.message
    assert dup.fix_hint


def test_duplicate_property_join_relation_codes() -> None:
    payload = _minimalTemplate()
    payload["properties"].append(deepcopy(payload["properties"][0]))
    payload["joins"].append(deepcopy(payload["joins"][0]))
    payload["relations"].append(deepcopy(payload["relations"][0]))
    parsed = parseJsonTemplate(payload)
    dups = [i for i in parsed.issues if i.code == "DUPLICATE_CODE"]
    assert len(dups) == 3
    paths = sorted(i.path or "" for i in dups)
    assert any(p.startswith("properties[2]") for p in paths)
    assert any(p.startswith("joins[1]") for p in paths)
    assert any(p.startswith("relations[1]") for p in paths)


def test_excel_missing_required_column_reports_sheet_column_hint() -> None:
    tpl = getBuiltinTemplate("material")
    assert tpl is not None
    wb = load_workbook(BytesIO(buildTemplateWorkbook(tpl)))
    ws = wb[PROPERTY_SHEET]
    # 破坏必填列的列名
    headerCells = list(ws.iter_rows(min_row=1, max_row=1))[0]
    for cell in headerCells:
        if cell.value == "dataType":
            cell.value = "dataTypeX"
    out = BytesIO()
    wb.save(out)
    parsed = parseExcelTemplate(out.getvalue(), file_name="broken.xlsx")
    assert parsed.hasErrors
    issue = next(i for i in parsed.issues if i.code == "MISSING_REQUIRED_COLUMN")
    assert issue.file == "broken.xlsx"
    assert issue.sheet == PROPERTY_SHEET
    assert issue.column == "dataType"
    assert issue.row == 1
    assert issue.fix_hint and "dataType" in issue.fix_hint


def test_excel_missing_required_field_reports_row_column() -> None:
    wb = Workbook()
    wb.remove(wb.active)
    meta = wb.create_sheet(META_SHEET)
    meta.append(["key", "value"])
    meta.append(["schemaVersion", TEMPLATE_SCHEMA_VERSION])
    meta.append(["templateCode", "mini"])
    meta.append(["templateVersion", "1.0.0"])
    classes = wb.create_sheet(CLASS_SHEET)
    classes.append(list(CLASS_HEADERS))
    classes.append(["", "缺编码的类"])  # 第 2 行 code 为空
    props = wb.create_sheet(PROPERTY_SHEET)
    props.append(list(PROPERTY_HEADERS))
    out = BytesIO()
    wb.save(out)
    parsed = parseExcelTemplate(out.getvalue(), file_name="rowerr.xlsx")
    issue = next(
        i for i in parsed.issues
        if i.code == "MISSING_REQUIRED_FIELD" and i.field == "code"
    )
    assert issue.file == "rowerr.xlsx"
    assert issue.sheet == CLASS_SHEET
    assert issue.row == 2
    assert issue.column == "code"
    assert issue.fix_hint


def test_duplicate_code_in_excel_locates_second_row() -> None:
    wb = Workbook()
    wb.remove(wb.active)
    meta = wb.create_sheet(META_SHEET)
    meta.append(["key", "value"])
    meta.append(["schemaVersion", TEMPLATE_SCHEMA_VERSION])
    meta.append(["templateCode", "dup"])
    meta.append(["templateVersion", "1.0.0"])
    classes = wb.create_sheet(CLASS_SHEET)
    classes.append(list(CLASS_HEADERS))
    classes.append(["DUP_CLASS", "一"])
    classes.append(["DUP_CLASS", "二"])
    props = wb.create_sheet(PROPERTY_SHEET)
    props.append(list(PROPERTY_HEADERS))
    out = BytesIO()
    wb.save(out)
    parsed = parseExcelTemplate(out.getvalue(), file_name="dup.xlsx")
    dup = next(i for i in parsed.issues if i.code == "DUPLICATE_CODE")
    assert dup.sheet == CLASS_SHEET
    assert dup.row == 3
    assert dup.column == "code"
    assert dup.value == "DUP_CLASS"
    assert "第 2 行" in dup.message


def test_invalid_data_type_regex_allowed_values_and_minmax() -> None:
    payload = _minimalTemplate()
    payload["properties"][0]["dataType"] = "TEXT"
    parsed = parseJsonTemplate(payload)
    badType = next(i for i in parsed.issues if i.code == "INVALID_DATA_TYPE")
    assert badType.path == "properties[0].dataType"
    assert badType.fix_hint and "STRING" in badType.fix_hint

    payload2 = _minimalTemplate()
    payload2["properties"][0]["constraints"] = {
        "pattern": "[unclosed",
        "allowedValues": ["A", "B'C"],
        "min": "10",
        "max": "1",
    }
    parsed2 = parseJsonTemplate(payload2)
    constraintIssues = [i for i in parsed2.issues if i.code == "INVALID_CONSTRAINT"]
    fields = {i.field for i in constraintIssues}
    assert "constraints.pattern" in fields
    assert "constraints.allowedValues" in fields
    assert "constraints.min" in fields
    assert all(i.fix_hint for i in constraintIssues)


def test_field_too_long_and_self_relation() -> None:
    payload = _minimalTemplate()
    payload["classes"][0]["alias"] = "字" * 101
    payload["relations"][0]["targetClassCode"] = "PARENT"
    parsed = parseJsonTemplate(payload)
    assert "FIELD_TOO_LONG" in _issueCodes(parsed)
    assert "SELF_RELATION" in _issueCodes(parsed)
    selfIssue = next(i for i in parsed.issues if i.code == "SELF_RELATION")
    assert selfIssue.field == "targetClassCode"
    assert selfIssue.fix_hint


# ---------------------------------------------------------------------------
# C02：乱序父子 / 缺引用 / 循环继承
# ---------------------------------------------------------------------------


def test_out_of_order_parent_child_resolves_parent_first() -> None:
    payload = _minimalTemplate()
    payload["classes"] = [payload["classes"][1], payload["classes"][0]]
    parsed = parseJsonTemplate(payload)
    assert not parsed.hasErrors, [(i.code, i.message) for i in parsed.issues]
    assert parsed.resolved_order.index("PARENT") < parsed.resolved_order.index("CHILD")


def test_out_of_order_parent_child_in_excel_resolves() -> None:
    wb = Workbook()
    wb.remove(wb.active)
    meta = wb.create_sheet(META_SHEET)
    meta.append(["key", "value"])
    meta.append(["schemaVersion", TEMPLATE_SCHEMA_VERSION])
    meta.append(["templateCode", "ooo"])
    meta.append(["templateVersion", "1.0.0"])
    classes = wb.create_sheet(CLASS_SHEET)
    classes.append(list(CLASS_HEADERS))
    classes.append(["CHILD", "子类", "", "CHILD", "Transaction", "PARENT"])
    classes.append(["PARENT", "父类", "", "PARENT", "Master", ""])
    props = wb.create_sheet(PROPERTY_SHEET)
    props.append(list(PROPERTY_HEADERS))
    out = BytesIO()
    wb.save(out)
    parsed = parseExcelTemplate(out.getvalue())
    assert not parsed.hasErrors, [(i.code, i.message) for i in parsed.issues]
    assert parsed.resolved_order == ["PARENT", "CHILD"]


def test_missing_references_report_field_and_dependency_reason() -> None:
    payload = _minimalTemplate()
    payload["classes"][1]["parentCode"] = "GHOST_PARENT"
    payload["properties"][1]["refClassCode"] = "GHOST_REF"
    payload["properties"].append(
        {"classCode": "GHOST_CLASS", "code": "X", "dataType": "STRING"}
    )
    payload["joins"][0]["targetClassCode"] = "GHOST_JOIN"
    payload["relations"][0]["targetClassCode"] = "GHOST_REL"
    parsed = parseJsonTemplate(payload)
    missing = [i for i in parsed.issues if i.code == "MISSING_REFERENCE"]
    fields = {(i.field, i.value) for i in missing}
    assert ("parentCode", "GHOST_PARENT") in fields
    assert ("refClassCode", "GHOST_REF") in fields
    assert ("classCode", "GHOST_CLASS") in fields
    assert ("targetClassCode", "GHOST_JOIN") in fields
    assert ("targetClassCode", "GHOST_REL") in fields
    assert all("依赖原因" in i.message for i in missing)
    assert all(i.fix_hint for i in missing)


def test_cycle_inheritance_detected_and_located() -> None:
    payload = _minimalTemplate()
    payload["classes"] = [
        {"code": "A", "parentCode": "C", "responsibleDepartment": "d"},
        {"code": "B", "parentCode": "A", "responsibleDepartment": "d"},
        {"code": "C", "parentCode": "B", "responsibleDepartment": "d"},
    ]
    # 去掉依赖 A/B/C 的属性/连接/关系，聚焦循环继承
    payload["properties"] = []
    payload["joins"] = []
    payload["relations"] = []
    parsed = parseJsonTemplate(payload)
    cycle = next(i for i in parsed.issues if i.code == "CYCLIC_INHERITANCE")
    assert cycle.field == "parentCode"
    assert "→" in cycle.message
    assert cycle.path and cycle.path.endswith(".parentCode")
    assert cycle.fix_hint and "父类" in cycle.fix_hint


def test_cycle_combining_existing_parent_edge_is_detected() -> None:
    payload = _minimalTemplate(classes=[{"code": "NEW_A", "parentCode": "LEGACY_B"}],
                               properties=[], joins=[], relations=[])
    parsed = parseJsonTemplate(
        payload,
        existing_class_names={"LEGACY_B"},
        existing_parent_by_code={"LEGACY_B": "NEW_A"},
    )
    assert "CYCLIC_INHERITANCE" in _issueCodes(parsed)


def test_existing_ontology_classes_satisfy_references() -> None:
    payload = _minimalTemplate()
    payload["classes"] = [payload["classes"][1]]  # 只保留 CHILD（parentCode=PARENT 不在模板）
    payload["properties"] = [payload["properties"][1]]
    payload["joins"] = []
    payload["relations"] = []
    withoutExisting = parseJsonTemplate(payload)
    assert "MISSING_REFERENCE" in _issueCodes(withoutExisting)
    withExisting = parseJsonTemplate(
        payload,
        existing_class_names={"PARENT"},
        existing_parent_by_code={"PARENT": None},
    )
    assert not withExisting.hasErrors


def test_join_column_undeclared_is_warning_not_error() -> None:
    payload = _minimalTemplate()
    payload["joins"][0]["sourceColumns"] = ["C_PARENT_ID", "EXTRA_COL"]
    payload["joins"][0]["targetColumns"] = ["P_ID", "P_ID"]
    parsed = parseJsonTemplate(payload)
    assert not parsed.hasErrors
    warning = next(i for i in parsed.issues if i.code == "WARN_JOIN_COLUMN_UNDECLARED")
    assert warning.severity == "warning"
    assert warning.value == "EXTRA_COL"
    assert parsed.warningCount == 1


def test_invalid_excel_bytes_reported_not_raised() -> None:
    parsed = parseExcelTemplate(b"not-a-xlsx", file_name="bad.xlsx")
    assert parsed.template is None
    issue = next(i for i in parsed.issues if i.code == "EXCEL_INVALID")
    assert issue.file == "bad.xlsx"
    assert issue.fix_hint


# ---------------------------------------------------------------------------
# V1.5.2 C3 · 导入确认摘要与草稿计划（纯逻辑，无 IO）
# ---------------------------------------------------------------------------


def test_input_digest_same_for_json_and_excel() -> None:
    from app.services.ontology_template_digest import templateInputDigest

    payload = _minimalTemplate()
    parsedJson = parseJsonTemplate(payload)
    parsedExcel = parseExcelTemplate(buildTemplateWorkbook(parsedJson.template))
    assert parsedJson.template is not None and parsedExcel.template is not None
    assert templateInputDigest(parsedJson.template) == templateInputDigest(
        parsedExcel.template
    )


def test_preview_digest_binds_baseline_input_and_diff() -> None:
    from app.services.ontology_template_digest import previewDigestOf
    from app.services.ontology_template_service import (
        LiveSnapshot,
        OntologyTemplateService,
    )

    snapshot = LiveSnapshot(
        liveClasses=(), classesByName={}, classNamesById={}, parentNamesById={},
        tombstoneNames=frozenset(), propertiesByKey={}, joinsByKey={},
        liveJoinKeys=frozenset(), relationsByTriple={}, existingParentByCode={},
    )
    service = OntologyTemplateService()
    parsed = parseJsonTemplate(_minimalTemplate())
    preview = service.buildPreview(parsed, snapshot, baseReleaseId=3)
    assert preview.input_digest and preview.preview_digest
    assert previewDigestOf(
        preview, baseReleaseId=3, inputDigest=preview.input_digest
    ) == preview.preview_digest
    assert previewDigestOf(
        preview, baseReleaseId=4, inputDigest=preview.input_digest
    ) != preview.preview_digest
    assert previewDigestOf(
        preview, baseReleaseId=3, inputDigest="0" * 64
    ) != preview.preview_digest


def test_build_draft_plan_maps_create_update_and_unsupported() -> None:
    from types import SimpleNamespace

    from app.services.ontology_template_import_plan import buildDraftPlan
    from app.services.ontology_template_service import (
        LiveSnapshot,
        OntologyTemplateService,
    )

    existingClass = SimpleNamespace(
        id=11, class_name="A", class_alias="旧别名", description=None,
        source_table=None, object_type=None, parent_class_id=None,
        responsible_department=None, responsible_user=None, valid_to=None,
    )
    existingProp = SimpleNamespace(
        id=22, class_id=11, property_name="p1", property_alias="旧属性",
        description=None, data_type="STRING", is_primary_key=False,
        is_foreign_key=False, ref_class_id=None, source_column=None,
        unit=None, business_aliases=None, is_not_null=None, min_value=None,
        max_value=None, regex_pattern=None, allowed_values=None,
    )
    existingClassB = SimpleNamespace(
        id=12, class_name="B", class_alias="B", description=None,
        source_table=None, object_type=None, parent_class_id=None,
        responsible_department=None, responsible_user=None, valid_to=None,
    )
    existingRel = SimpleNamespace(id=33, description="旧说明")
    snapshot = LiveSnapshot(
        liveClasses=(existingClass, existingClassB),
        classesByName={"A": existingClass, "B": existingClassB},
        classNamesById={11: "A", 12: "B"},
        parentNamesById={11: None, 12: None},
        tombstoneNames=frozenset(),
        propertiesByKey={("A", "p1"): existingProp},
        joinsByKey={},
        liveJoinKeys=frozenset(),
        relationsByTriple={("A", "B", "CONTAINS"): existingRel},
        existingParentByCode={"A": None, "B": None},
    )
    payload = {
        "schemaVersion": TEMPLATE_SCHEMA_VERSION,
        "templateCode": "plan",
        "templateVersion": "1.0.0",
        "classes": [{"code": "A", "alias": "新别名"}, {"code": "NEW_C", "alias": "新类"}],
        "properties": [
            {"classCode": "A", "code": "p1", "dataType": "STRING", "description": "新描述"},
            {"classCode": "A", "code": "p2", "dataType": "INT"},
        ],
        "joins": [
            {
                "sourceClassCode": "A",
                "sourceColumns": ["p1"],
                "targetClassCode": "NEW_C",
                "targetColumns": ["p2"],
            }
        ],
        "relations": [
            {
                "sourceClassCode": "A",
                "targetClassCode": "B",
                "relationType": "CONTAINS",
                "description": "新说明",
            }
        ],
    }
    parsed = parseJsonTemplate(payload, existing_class_names={"A", "B"})
    assert not parsed.hasErrors, parsed.issues
    service = OntologyTemplateService()
    preview = service.buildPreview(parsed, snapshot, baseReleaseId=1)
    plan = buildDraftPlan(parsed, preview, snapshot)
    itemsByCode = {(i.kind, i.operation, i.entityCode): i for i in plan.items}
    assert itemsByCode[("CLASS", "UPDATE", "A")].targetId == 11
    assert itemsByCode[("CLASS", "UPDATE", "A")].payload == {"classAlias": "新别名"}
    assert itemsByCode[("CLASS", "CREATE", "NEW_C")].payload["className"] == "NEW_C"
    assert itemsByCode[("PROPERTY", "UPDATE", "A.p1")].targetId == 22
    assert itemsByCode[("PROPERTY", "UPDATE", "A.p1")].payload == {
        "description": "新描述"
    }
    assert itemsByCode[("PROPERTY", "CREATE", "A.p2")].payload["propertyName"] == "p2"
    assert itemsByCode[("SEMANTIC_RELATION", "UPDATE", "A-[CONTAINS]->B")].targetId == 33
    assert itemsByCode[("SEMANTIC_RELATION", "UPDATE", "A-[CONTAINS]->B")].payload == {
        "description": "新说明"
    }
    assert [u.code for u in plan.unsupported] == ["ONT09_JOIN_NOT_DRAFTABLE"]
