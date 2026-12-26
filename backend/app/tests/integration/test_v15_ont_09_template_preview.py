"""ONT-09 · 模板导入预检与导出集成测试（真实 PostgreSQL + 完整 API 链路）。

覆盖：
- 模板目录（采购/供应商/物料）JSON / Excel 下载 + 空环境预检新增计数，零写入
- 未知版本 / 缺必填列 / 重复编码 / 缺引用 / 循环继承：定位到行/列/字段 + 零写入
- 导出 → 既有 admin API 在空环境重建 → 再导出：业务结构等价、重复预检新增为 0
- Excel 与 JSON 预检结果一致；缺行不删除既有对象
- 导出排除密钥（URL userinfo / 裸密钥）与无权资源（他部门 owner、墓碑）
- 权限不足（非 admin apply → 403）、依赖不可用（admin apply → 409 待 INT-02）
- 中断（坏文件）不污染生效版
"""

from __future__ import annotations

from copy import deepcopy
from io import BytesIO

import pytest
from httpx import AsyncClient
from openpyxl import load_workbook
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.models import (
    AuditLog,
    OntologyClass,
    OntologyJoin,
    OntologyProperty,
    OntologyRelation,
)
from app.services.ontology_template_catalog import (
    getBuiltinTemplate,
    listBuiltinTemplateSummaries,
    templateCodes,
)
from app.services.ontology_template_excel import (
    CLASS_SHEET,
    META_SHEET,
    PROPERTY_HEADERS,
    PROPERTY_SHEET,
    buildTemplateWorkbook,
)

pytestmark = pytest.mark.asyncio


def _adminHeaders(department: str | None = "dept-a") -> dict[str, str]:
    headers = {"X-User-Id": "ont09-admin", "X-User-Roles": "admin"}
    if department:
        headers["X-User-Departments"] = department
    return headers


def _userHeaders(userId: str, department: str) -> dict[str, str]:
    return {
        "X-User-Id": userId,
        "X-User-Roles": "user",
        "X-User-Departments": department,
    }


def _roundtripTemplate() -> dict:
    return {
        "schemaVersion": "ont-template/v1",
        "templateCode": "roundtrip",
        "templateName": "往返测试模板",
        "templateVersion": "1.0.0",
        "description": "用于 Excel/JSON 导出往返",
        "classes": [
            {
                "code": "RT_PARENT",
                "alias": "父类",
                "description": "父类描述",
                "sourceTable": "RT_PARENT",
                "objectType": "Master",
                "responsibleDepartment": "dept-a",
                "responsibleUser": "owner1",
            },
            {
                "code": "RT_CHILD",
                "alias": "子类",
                "sourceTable": "RT_CHILD",
                "objectType": "Transaction",
                "parentCode": "RT_PARENT",
                "responsibleDepartment": "dept-a",
            },
        ],
        "properties": [
            {
                "classCode": "RT_PARENT",
                "code": "PARENT_ID",
                "alias": "主键",
                "description": "主键列",
                "dataType": "STRING",
                "isPrimaryKey": True,
                "isForeignKey": False,
                "sourceColumn": "PARENT_ID",
                "businessAliases": ["编号", "ID"],
                "constraints": {
                    "notNull": True,
                    "pattern": "^[A-Z0-9]+$",
                    "allowedValues": ["A", "B"],
                },
            },
            {
                "classCode": "RT_CHILD",
                "code": "CHILD_PARENT_ID",
                "alias": "父键",
                "dataType": "STRING",
                "isPrimaryKey": False,
                "isForeignKey": True,
                "refClassCode": "RT_PARENT",
                "sourceColumn": "CHILD_PARENT_ID",
                "unit": "件",
                "constraints": {"min": "0", "max": "100"},
            },
        ],
        "joins": [
            {
                "code": "RT_CHILD_TO_PARENT",
                "sourceClassCode": "RT_CHILD",
                "sourceColumns": ["CHILD_PARENT_ID"],
                "targetClassCode": "RT_PARENT",
                "targetColumns": ["PARENT_ID"],
                "joinType": "LEFT",
                "relationType": "foreign_key",
                "description": "子→父",
            }
        ],
        "relations": [
            {
                "code": "RT_PARENT_CONTAINS_CHILD",
                "sourceClassCode": "RT_PARENT",
                "targetClassCode": "RT_CHILD",
                "relationType": "CONTAINS",
                "description": "父包含子",
            }
        ],
    }


async def _tableCounts(dbSession: AsyncSession) -> dict[str, int]:
    models = {
        "classes": OntologyClass,
        "properties": OntologyProperty,
        "joins": OntologyJoin,
        "relations": OntologyRelation,
        "audit": AuditLog,
    }
    counts: dict[str, int] = {}
    for name, model in models.items():
        counts[name] = (
            await dbSession.execute(select(func.count()).select_from(model))
        ).scalar_one()
    return counts


async def _previewJson(client: AsyncClient, payload: dict, headers: dict | None = None):
    return await client.post(
        "/api/v1/ontology/import/preview",
        json=payload,
        headers=headers or _adminHeaders(),
    )


async def _previewXlsx(
    client: AsyncClient, data: bytes, filename: str = "template.xlsx", headers: dict | None = None
):
    return await client.post(
        "/api/v1/ontology/import/preview-xlsx",
        files={
            "file": (
                filename,
                data,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        },
        headers=headers or _adminHeaders(),
    )


async def _seedTemplateViaExistingAdminApis(
    client: AsyncClient, template: dict, headers: dict
) -> None:
    """测试夹具：用既有 admin 写 API 把模板落成生效版（模拟 INT-02 合入后的批量落库）。

    仅测试夹具，不暴露为生产写入路径；按预览返回的父先序创建类。
    """
    previewResp = await _previewJson(client, template, headers)
    assert previewResp.status_code == 200, previewResp.text
    order = previewResp.json()["resolvedOrder"]
    classesByCode = {c["code"]: c for c in template.get("classes", [])}
    classIds: dict[str, int] = {}
    for code in order:
        cls = classesByCode[code]
        body = {
            "className": cls["code"],
            "classAlias": cls.get("alias"),
            "description": cls.get("description"),
            "sourceTable": cls.get("sourceTable"),
            "objectType": cls.get("objectType"),
            "responsibleDepartment": cls.get("responsibleDepartment"),
            "responsibleUser": cls.get("responsibleUser"),
            "parentClassId": classIds.get(cls.get("parentCode") or ""),
        }
        resp = await client.post("/api/v1/ontology/classes", json=body, headers=headers)
        assert resp.status_code == 201, resp.text
        classIds[code] = resp.json()["id"]

    propertyIds: dict[tuple[str, str], int] = {}
    for prop in template.get("properties", []):
        body = {
            "classId": classIds[prop["classCode"]],
            "propertyName": prop["code"],
            "propertyAlias": prop.get("alias"),
            "description": prop.get("description"),
            "dataType": prop["dataType"],
            "isPrimaryKey": bool(prop.get("isPrimaryKey")),
            "isForeignKey": bool(prop.get("isForeignKey")),
            "refClassId": classIds.get(prop.get("refClassCode") or ""),
            "sourceColumn": prop.get("sourceColumn"),
            "unit": prop.get("unit"),
            "businessAliases": prop.get("businessAliases"),
        }
        resp = await client.post(
            "/api/v1/ontology/properties", json=body, headers=headers
        )
        assert resp.status_code == 201, resp.text
        propId = resp.json()["id"]
        propertyIds[(prop["classCode"], prop["code"])] = propId
        constraints = prop.get("constraints") or {}
        update: dict = {}
        if "notNull" in constraints:
            update["isNotNull"] = constraints["notNull"]
        if constraints.get("min") is not None:
            update["minValue"] = constraints["min"]
        if constraints.get("max") is not None:
            update["maxValue"] = constraints["max"]
        if constraints.get("pattern") is not None:
            update["regexPattern"] = constraints["pattern"]
        if constraints.get("allowedValues") is not None:
            update["allowedValues"] = constraints["allowedValues"]
        if update:
            resp = await client.put(
                f"/api/v1/ontology/properties/{propId}", json=update, headers=headers
            )
            assert resp.status_code == 200, resp.text

    for join in template.get("joins", []):
        resp = await client.post(
            "/api/v1/ontology/joins",
            json={
                "sourceClassId": classIds[join["sourceClassCode"]],
                "sourceColumns": join["sourceColumns"],
                "targetClassId": classIds[join["targetClassCode"]],
                "targetColumns": join["targetColumns"],
                "joinType": join.get("joinType") or "INNER",
                "relationType": join.get("relationType") or "foreign_key",
                "description": join.get("description"),
            },
            headers=headers,
        )
        assert resp.status_code == 201, resp.text

    for rel in template.get("relations", []):
        resp = await client.post(
            "/api/v1/ontology/relations",
            json={
                "sourceClassId": classIds[rel["sourceClassCode"]],
                "targetClassId": classIds[rel["targetClassCode"]],
                "relationType": rel["relationType"],
                "description": rel.get("description"),
            },
            headers=headers,
        )
        assert resp.status_code == 201, resp.text


# ---------------------------------------------------------------------------
# 模板目录与空环境预检
# ---------------------------------------------------------------------------


class TestTemplateCatalogAndEmptyPreview:
    async def test_catalog_lists_three_domains(self, client: AsyncClient) -> None:
        resp = await client.get("/api/v1/ontology/templates", headers=_adminHeaders())
        assert resp.status_code == 200, resp.text
        payload = resp.json()
        assert [item["templateCode"] for item in payload] == list(templateCodes())
        assert {item["templateCode"] for item in payload} == {
            "procurement", "supplier", "material"
        }
        for item in payload:
            assert item["schemaVersion"] == "ont-template/v1"
            assert item["classCount"] > 0 and item["propertyCount"] > 0

    async def test_template_download_json_and_xlsx(self, client: AsyncClient) -> None:
        for code in templateCodes():
            jsonResp = await client.get(
                f"/api/v1/ontology/templates/{code}", headers=_adminHeaders()
            )
            assert jsonResp.status_code == 200, jsonResp.text
            body = jsonResp.json()
            assert body["schemaVersion"] == "ont-template/v1"
            assert body["templateCode"] == code
            assert body["classes"] and body["properties"]

            xlsxResp = await client.get(
                f"/api/v1/ontology/templates/{code}",
                params={"format": "xlsx"},
                headers=_adminHeaders(),
            )
            assert xlsxResp.status_code == 200
            assert "spreadsheetml" in xlsxResp.headers["content-type"]
            wb = load_workbook(BytesIO(xlsxResp.content))
            assert set(wb.sheetnames) >= {META_SHEET, CLASS_SHEET, PROPERTY_SHEET}
            assert wb[CLASS_SHEET].max_row == len(body["classes"]) + 1

        missing = await client.get(
            "/api/v1/ontology/templates/not-exist", headers=_adminHeaders()
        )
        assert missing.status_code == 404

    async def test_empty_environment_preview_reports_added_and_zero_writes(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        before = await _tableCounts(dbSession)
        summaries = {s.template_code: s for s in listBuiltinTemplateSummaries()}
        for code in templateCodes():
            template = getBuiltinTemplate(code)
            assert template is not None
            payload = template.model_dump(by_alias=True)
            resp = await _previewJson(client, payload)
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["hasErrors"] is False
            assert body["diffSkipped"] is False
            assert body["writesPerformed"] == 0
            assert body["errorCount"] == 0
            summary = body["summary"]
            assert summary["classes"]["added"] == summaries[code].class_count
            assert summary["properties"]["added"] == summaries[code].property_count
            assert summary["joins"]["added"] == summaries[code].join_count
            assert summary["relations"]["added"] == summaries[code].relation_count
            assert body["apply"] == {
                "available": False,
                "target": "draft",
                "blocker": "ENABLE_KNOWLEDGE_DRAFT",
                "message": body["apply"]["message"],
            }
            assert body["apply"]["message"]
            assert body["protocolVersion"] == "v152-int02/1.0"
            assert body["baseReleaseId"] is None
            assert len(body["inputDigest"]) == 64
            assert len(body["previewDigest"]) == 64
            assert body["deletion"]["policy"] == "none"
            assert body["deletion"]["wouldDelete"] == 0

            xlsxBytes = buildTemplateWorkbook(template)
            xlsxResp = await _previewXlsx(client, xlsxBytes, f"{code}.xlsx")
            assert xlsxResp.status_code == 200, xlsxResp.text
            xlsxBody = xlsxResp.json()
            assert xlsxBody["hasErrors"] is False, xlsxBody["issues"]
            assert xlsxBody["summary"] == summary
        after = await _tableCounts(dbSession)
        assert after == before  # 预检零写入（含集成夹具预种 header 类）


# ---------------------------------------------------------------------------
# 错误输入：未知版本 / 缺必填列 / 重复编码 / 缺引用 / 循环继承（零写入）
# ---------------------------------------------------------------------------


class TestPreviewValidationErrors:
    async def test_unknown_version_returns_located_issue(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        before = await _tableCounts(dbSession)
        payload = _roundtripTemplate()
        payload["schemaVersion"] = "ont-template/v9"
        resp = await _previewJson(client, payload)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["hasErrors"] is True
        assert body["diffSkipped"] is True
        assert body["writesPerformed"] == 0
        issue = next(i for i in body["issues"] if i["code"] == "UNKNOWN_VERSION")
        assert issue["field"] == "schemaVersion"
        assert issue["path"] == "schemaVersion"
        assert issue["fixHint"] and "ont-template/v1" in issue["fixHint"]
        assert body["summary"]["classes"]["total"] == 0
        assert (await _tableCounts(dbSession)) == before

    async def test_duplicate_missing_ref_and_cycle_errors_located(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        before = await _tableCounts(dbSession)
        payload = _roundtripTemplate()
        # 重复类编码
        payload["classes"].append(deepcopy(payload["classes"][0]))
        # 缺引用（join 端点）
        payload["joins"][0]["targetClassCode"] = "GHOST_CLASS"
        # 循环继承
        payload["classes"].extend([
            {"code": "CYC_A", "parentCode": "CYC_C", "responsibleDepartment": "dept-a"},
            {"code": "CYC_B", "parentCode": "CYC_A", "responsibleDepartment": "dept-a"},
            {"code": "CYC_C", "parentCode": "CYC_B", "responsibleDepartment": "dept-a"},
        ])
        resp = await _previewJson(client, payload)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["hasErrors"] is True
        codes = {i["code"] for i in body["issues"]}
        assert {"DUPLICATE_CODE", "MISSING_REFERENCE", "CYCLIC_INHERITANCE"} <= codes
        dup = next(i for i in body["issues"] if i["code"] == "DUPLICATE_CODE")
        assert dup["path"] == "classes[2].code"
        ref = next(i for i in body["issues"] if i["code"] == "MISSING_REFERENCE")
        assert ref["field"] == "targetClassCode" and ref["value"] == "GHOST_CLASS"
        assert ref["fixHint"] and "依赖原因" in ref["message"]
        cycle = next(i for i in body["issues"] if i["code"] == "CYCLIC_INHERITANCE")
        assert cycle["field"] == "parentCode" and cycle["path"].endswith(".parentCode")
        assert "→" in cycle["message"] and cycle["fixHint"]
        assert (await _tableCounts(dbSession)) == before

    async def test_excel_missing_required_column_reports_sheet_row_column(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        before = await _tableCounts(dbSession)
        template = getBuiltinTemplate("procurement")
        assert template is not None
        wb = load_workbook(BytesIO(buildTemplateWorkbook(template)))
        ws = wb[PROPERTY_SHEET]
        for cell in list(ws.iter_rows(min_row=1, max_row=1))[0]:
            if cell.value == "classCode":
                cell.value = "classCodeX"
        buf = BytesIO()
        wb.save(buf)
        resp = await _previewXlsx(client, buf.getvalue(), "missing-col.xlsx")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["hasErrors"] is True
        issue = next(
            i for i in body["issues"] if i["code"] == "MISSING_REQUIRED_COLUMN"
        )
        assert issue["file"] == "missing-col.xlsx"
        assert issue["sheet"] == PROPERTY_SHEET
        assert issue["row"] == 1
        assert issue["column"] == "classCode"
        assert issue["fixHint"]
        assert (await _tableCounts(dbSession)) == before

    async def test_interrupted_corrupt_excel_does_not_pollute(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        before = await _tableCounts(dbSession)
        resp = await _previewXlsx(client, b"PK\x03\x04-truncated", "broken.xlsx")
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert body["hasErrors"] is True
        assert body["writesPerformed"] == 0
        issue = next(i for i in body["issues"] if i["code"] == "EXCEL_INVALID")
        assert issue["file"] == "broken.xlsx" and issue["fixHint"]
        assert (await _tableCounts(dbSession)) == before


# ---------------------------------------------------------------------------
# 预览对比 / 幂等回读 / 缺行不删 / 往返等价
# ---------------------------------------------------------------------------


class TestPreviewDiffAndRoundtrip:
    async def test_export_json_and_xlsx_roundtrip_and_idempotent_repreview(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        template = _roundtripTemplate()
        # 空环境预检：全部新增
        emptyResp = await _previewJson(client, template)
        body = emptyResp.json()
        assert body["hasErrors"] is False
        assert body["summary"]["classes"]["added"] == 2
        assert body["summary"]["properties"]["added"] == 2
        assert body["summary"]["joins"]["added"] == 1
        assert body["summary"]["relations"]["added"] == 1

        # 用既有 admin 写 API 在空环境重建（草稿写入待 INT-02，此处为测试夹具）
        await _seedTemplateViaExistingAdminApis(client, template, _adminHeaders())
        beforePreview = await _tableCounts(dbSession)

        exportJsonResp = await client.get(
            "/api/v1/ontology/export", params={"format": "json"}, headers=_adminHeaders()
        )
        assert exportJsonResp.status_code == 200, exportJsonResp.text
        exported = exportJsonResp.json()
        assert exported["schemaVersion"] == "ont-template/v1"

        # 业务结构等价（类/属性/连接/关系按稳定编码与字段比对；连接/关系 code 由系统生成）
        expClass = {c["code"]: c for c in exported["classes"]}
        assert {"RT_CHILD", "RT_PARENT"} <= set(expClass)
        assert [c["code"] for c in exported["classes"]] == sorted(expClass)
        assert expClass["RT_CHILD"]["parentCode"] == "RT_PARENT"
        assert expClass["RT_PARENT"]["responsibleDepartment"] == "dept-a"
        assert expClass["RT_PARENT"]["responsibleUser"] == "owner1"
        expProps = {(p["classCode"], p["code"]): p for p in exported["properties"]}
        parentProp = expProps[("RT_PARENT", "PARENT_ID")]
        assert parentProp["constraints"] == {
            "notNull": True,
            "min": None,
            "max": None,
            "pattern": "^[A-Z0-9]+$",
            "allowedValues": ["A", "B"],
        }
        assert parentProp["businessAliases"] == ["编号", "ID"]
        childProp = expProps[("RT_CHILD", "CHILD_PARENT_ID")]
        assert childProp["refClassCode"] == "RT_PARENT"
        assert childProp["isForeignKey"] is True and childProp["unit"] == "件"
        assert childProp["constraints"]["min"] == "0"
        assert childProp["constraints"]["max"] == "100"
        assert exported["joins"][0]["sourceClassCode"] == "RT_CHILD"
        assert exported["joins"][0]["targetClassCode"] == "RT_PARENT"
        assert exported["joins"][0]["joinType"] == "LEFT"
        assert exported["joins"][0]["relationType"] == "foreign_key"
        assert exported["relations"][0]["sourceClassCode"] == "RT_PARENT"
        assert exported["relations"][0]["targetClassCode"] == "RT_CHILD"
        assert exported["relations"][0]["relationType"] == "CONTAINS"
        assert "objectOwner" not in str(exported)

        # 同一导出再预检两次：新增为 0、全部无变化（幂等回读）
        preview1 = (await _previewJson(client, exported)).json()
        preview2 = (await _previewJson(client, exported)).json()
        assert preview1["hasErrors"] is False
        totalClasses = len(exported["classes"])
        assert preview1["summary"]["classes"] == {
            "added": 0, "modified": 0, "conflict": 0,
            "unchanged": totalClasses, "total": totalClasses,
        }
        assert preview1["summary"]["properties"]["unchanged"] == 2
        assert preview1["summary"]["properties"]["added"] == 0
        assert preview1["summary"]["joins"]["unchanged"] == 1
        assert preview1["summary"]["joins"]["added"] == 0
        assert preview1["summary"]["relations"]["unchanged"] == 1
        assert preview1["summary"]["relations"]["added"] == 0
        assert preview2["summary"] == preview1["summary"]
        # 导出覆盖当前生效版全部对象 ⇒ 缺行统计全 0，wouldDelete=0
        assert preview1["deletion"]["wouldDelete"] == 0
        assert all(v == 0 for v in preview1["deletion"]["existingNotInTemplate"].values())

        # Excel 导出 → 预检结果与 JSON 一致
        exportXlsxResp = await client.get(
            "/api/v1/ontology/export", params={"format": "xlsx"}, headers=_adminHeaders()
        )
        assert exportXlsxResp.status_code == 200
        assert "spreadsheetml" in exportXlsxResp.headers["content-type"]
        xlsxPreview = (
            await _previewXlsx(client, exportXlsxResp.content, "export.xlsx")
        ).json()
        assert xlsxPreview["hasErrors"] is False, xlsxPreview["issues"]
        assert xlsxPreview["summary"] == preview1["summary"]

        # 再导出结构等价（无写入发生，导出确定）
        exportAgainResp = await client.get(
            "/api/v1/ontology/export", params={"format": "json"}, headers=_adminHeaders()
        )
        assert exportAgainResp.json() == exported
        assert (await _tableCounts(dbSession)) == beforePreview

    async def test_modified_and_unchanged_and_added_counts(
        self, client: AsyncClient
    ) -> None:
        template = _roundtripTemplate()
        await _seedTemplateViaExistingAdminApis(client, template, _adminHeaders())
        changed = _roundtripTemplate()
        changed["classes"][0]["alias"] = "父类改名"
        changed["classes"].append(
            {
                "code": "RT_NEW",
                "alias": "新增类",
                "sourceTable": "RT_NEW",
                "objectType": "Reference",
                "responsibleDepartment": "dept-a",
            }
        )
        changed["properties"][0]["description"] = "新的主键描述"
        resp = await _previewJson(client, changed)
        body = resp.json()
        assert body["hasErrors"] is False, body["issues"]
        assert body["summary"]["classes"]["modified"] == 1
        assert body["summary"]["classes"]["added"] == 1
        assert body["summary"]["classes"]["unchanged"] == 1
        assert body["summary"]["properties"]["modified"] == 1
        assert body["summary"]["properties"]["unchanged"] == 1

        byTypeCode = {
            (item["entityType"], item["code"]): item for item in body["changes"]
        }
        modifiedClass = byTypeCode[("class", "RT_PARENT")]
        assert modifiedClass["status"] == "modified"
        assert modifiedClass["fields"] == [
            {"field": "alias", "before": "父类", "after": "父类改名"}
        ]
        addedClass = byTypeCode[("class", "RT_NEW")]
        assert addedClass["status"] == "added"
        modifiedProp = byTypeCode[("property", "RT_PARENT.PARENT_ID")]
        assert modifiedProp["fields"] == [
            {"field": "description", "before": "主键列", "after": "新的主键描述"}
        ]
        assert byTypeCode[("class", "RT_CHILD")]["status"] == "unchanged"

    async def test_tombstoned_class_is_conflict_and_missing_rows_never_deleted(
        self, client: AsyncClient
    ) -> None:
        # 先建再删一个类 → 墓碑
        create = await client.post(
            "/api/v1/ontology/classes",
            json={"className": "RT_TOMB", "sourceTable": "RT_TOMB"},
            headers=_adminHeaders(),
        )
        assert create.status_code == 201, create.text
        tombId = create.json()["id"]
        delete = await client.delete(
            f"/api/v1/ontology/classes/{tombId}", headers=_adminHeaders()
        )
        assert delete.status_code == 204, delete.text

        payload = {
            "schemaVersion": "ont-template/v1",
            "templateCode": "tomb",
            "templateVersion": "1.0.0",
            "classes": [
                {"code": "RT_TOMB", "responsibleDepartment": "dept-a"},
            ],
            "properties": [],
            "joins": [],
            "relations": [],
        }
        resp = await _previewJson(client, payload)
        body = resp.json()
        assert body["hasErrors"] is False
        assert body["summary"]["classes"]["conflict"] == 1
        item = body["changes"][0]
        assert item["status"] == "conflict"
        assert "墓碑" in item["reason"]
        assert item["fixHint"]

        # 再建两个活类，用只含其一的模板预览 ⇒ 缺行不删除、wouldDelete=0
        liveIds = []
        for name in ("RT_KEEP", "RT_EXTRA"):
            r = await client.post(
                "/api/v1/ontology/classes",
                json={"className": name, "sourceTable": name},
                headers=_adminHeaders(),
            )
            assert r.status_code == 201, r.text
            liveIds.append(r.json()["id"])
        partial = {
            "schemaVersion": "ont-template/v1",
            "templateCode": "partial",
            "templateVersion": "1.0.0",
            "classes": [{"code": "RT_KEEP", "responsibleDepartment": "dept-a"}],
            "properties": [],
            "joins": [],
            "relations": [],
        }
        partialResp = await _previewJson(client, partial)
        partialBody = partialResp.json()
        assert partialBody["hasErrors"] is False
        assert partialBody["deletion"]["policy"] == "none"
        assert partialBody["deletion"]["wouldDelete"] == 0
        assert partialBody["deletion"]["existingNotInTemplate"]["classes"] >= 1
        # 既有对象仍在
        listed = await client.get("/api/v1/ontology/classes", headers=_adminHeaders())
        names = {c["className"] for c in listed.json()}
        assert {"RT_KEEP", "RT_EXTRA"} <= names


# ---------------------------------------------------------------------------
# 导出脱敏 / 权限收窄 / apply 门禁
# ---------------------------------------------------------------------------


class TestExportSanitizationAndPermissions:
    async def test_export_excludes_secrets_unauthorized_and_tombstones(
        self, client: AsyncClient
    ) -> None:
        secretDesc = (
            "连接 postgresql://svc:secretpw@db.internal/qa 与 key sk-SECRET12345678"
        )
        classA = await client.post(
            "/api/v1/ontology/classes",
            json={
                "className": "SECRET_OWNED",
                "description": secretDesc,
                "sourceTable": "SECRET_OWNED",
            },
            headers=_adminHeaders("dept-a"),
        )
        assert classA.status_code == 201, classA.text
        classB = await client.post(
            "/api/v1/ontology/classes",
            json={"className": "OTHER_OWNED", "sourceTable": "OTHER_OWNED"},
            headers=_adminHeaders("dept-b"),
        )
        assert classB.status_code == 201, classB.text
        tomb = await client.post(
            "/api/v1/ontology/classes",
            json={"className": "TOMB_OWNED", "sourceTable": "TOMB_OWNED"},
            headers=_adminHeaders("dept-a"),
        )
        assert tomb.status_code == 201, tomb.text
        delete = await client.delete(
            f"/api/v1/ontology/classes/{tomb.json()['id']}", headers=_adminHeaders("dept-a")
        )
        assert delete.status_code == 204, delete.text
        # 给 A 类挂一个属性，验证属性也随权限收窄
        await client.post(
            "/api/v1/ontology/properties",
            json={
                "classId": classA.json()["id"],
                "propertyName": "P1",
                "dataType": "STRING",
                "sourceColumn": "P1",
            },
            headers=_adminHeaders("dept-a"),
        )

        # 非 admin（dept-a）：只导出自己部门 owner 的类；排除他部门与墓碑
        userResp = await client.get(
            "/api/v1/ontology/export",
            params={"format": "json"},
            headers=_userHeaders("ont09-user-a", "dept-a"),
        )
        assert userResp.status_code == 200, userResp.text
        userBody = userResp.json()
        userCodes = {c["code"] for c in userBody["classes"]}
        assert userCodes == {"SECRET_OWNED"}
        assert "OTHER_OWNED" not in str(userBody)
        assert "TOMB_OWNED" not in str(userBody)
        assert len(userBody["properties"]) == 1
        assert userBody["properties"][0]["classCode"] == "SECRET_OWNED"
        # 密钥脱敏
        dumped = str(userBody)
        assert "secretpw" not in dumped
        assert "sk-SECRET12345678" not in dumped
        assert "***" in userBody["classes"][0]["description"]

        # 非 admin（dept-b）：只看到 OTHER_OWNED
        bResp = await client.get(
            "/api/v1/ontology/export",
            params={"format": "json"},
            headers=_userHeaders("ont09-user-b", "dept-b"),
        )
        assert {c["code"] for c in bResp.json()["classes"]} == {"OTHER_OWNED"}

        # admin：导出全部活类（含夹具预种 header 类；不含墓碑），仍脱敏
        adminResp = await client.get(
            "/api/v1/ontology/export", params={"format": "json"}, headers=_adminHeaders()
        )
        adminCodes = {c["code"] for c in adminResp.json()["classes"]}
        assert {"SECRET_OWNED", "OTHER_OWNED"} <= adminCodes
        assert "TOMB_OWNED" not in adminCodes
        assert "TOMB_OWNED" not in str(adminResp.json())
        assert "secretpw" not in str(adminResp.json())

        # xlsx 导出同样脱敏且收窄（非 admin）
        xlsxResp = await client.get(
            "/api/v1/ontology/export",
            params={"format": "xlsx"},
            headers=_userHeaders("ont09-user-a", "dept-a"),
        )
        assert xlsxResp.status_code == 200
        wb = load_workbook(BytesIO(xlsxResp.content))
        allCells = " ".join(
            str(value)
            for ws in wb.worksheets
            for row in ws.iter_rows(values_only=True)
            for value in row
            if value is not None
        )
        assert "SECRET_OWNED" in allCells
        assert "OTHER_OWNED" not in allCells
        assert "secretpw" not in allCells and "sk-SECRET12345678" not in allCells

    async def test_apply_requires_admin_and_draft_layer_disabled_is_zero_write(
        self, client: AsyncClient, dbSession: AsyncSession
    ) -> None:
        before = await _tableCounts(dbSession)
        payload = {
            "template": {},
            "inputDigest": "0" * 64,
            "previewDigest": "0" * 64,
            "baseReleaseId": None,
        }
        denied = await client.post(
            "/api/v1/ontology/import/apply",
            json=payload,
            headers=_userHeaders("ont09-user-a", "dept-a"),
        )
        assert denied.status_code == 403, denied.text

        # 默认 ENABLE_KNOWLEDGE_DRAFT=false ⇒ 依赖不可用：明确拒绝，零写入，不当作成功
        conflict = await client.post(
            "/api/v1/ontology/import/apply",
            json=payload,
            headers=_adminHeaders(),
        )
        assert conflict.status_code == 409, conflict.text
        body = conflict.json()
        assert body["details"]["code"] == "ONT09_DRAFT_DISABLED"
        assert body["details"]["blocker"] == "ENABLE_KNOWLEDGE_DRAFT"
        assert body["details"]["target"] == "draft"
        assert body["details"]["writesPerformed"] == 0
        assert body.get("detail") or body.get("error")
        assert (await _tableCounts(dbSession)) == before