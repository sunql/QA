"""D05 · L2.04 第12行：把已批准规则（PROCUREMENT_LINE_JUDGEMENT v1）绑定到隔离应用并核边界样本。

- 隔离库内种 D1–D7 固定样本数据集 / 知识快照 / 指标（真实 PG 行）；
- 通过真实 API 建应用、授权、建版本（含/不含规则引用）、校验、发布、查询；
- 对比有规则/无规则应用：D2 当天不逾期、D1 逾期、对照样本不变。
"""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import q4d05_env as E

sys.path.insert(0, str(E.BACKEND))

BASE = "/api/v1/ai-applications"
APP_RULE = "q4d05-isolated-procurement"
APP_NORULE = "q4d05-isolated-procurement-norule"
RULE_CODE = "PROCUREMENT_LINE_JUDGEMENT"
RULE_VERSION = 1
DATASET = "procurement_demo_v1"
SNAPSHOT_ID = "ont06-policy-v1"
METRIC = "PROCUREMENT_OVERDUE_LINES"
MODEL_ID = 1
MODEL_NAME = "deepseek-chat"


async def seedData() -> dict:
    """向隔离库种入样本数据（幂等；仅写 5434）。"""
    from app.domain.ai_application_models import (
        AiApplicationDatasetRow,
        AiKnowledgeSnapshot,
    )
    from app.domain.models import KpiCatalog
    from app.infrastructure import database as dbModule
    from app.models.rbac import Organization, User, UserOrganization
    from app.services.ai_application_manifest import knowledgeSnapshotDigest
    from app.tests.integration._v14_p108_support import (
        PROCUREMENT_ORDERS,
    )
    from sqlalchemy import select

    factory = dbModule.getSessionFactory()
    async with factory() as session:
        orgs: dict[str, Organization] = {}
        for code in ("A", "B"):
            org = (await session.execute(
                select(Organization).where(Organization.code == code)
            )).scalars().first()
            if org is None:
                org = Organization(code=code, name=f"组织{code}")
                session.add(org)
                await session.flush()
            orgs[code] = org
        user = (await session.execute(
            select(User).where(User.username == "demo_procurement")
        )).scalars().first()
        existing = (await session.execute(
            select(UserOrganization).where(
                UserOrganization.user_id == user.id,
                UserOrganization.organization_id == orgs["A"].id,
            )
        )).scalars().first()
        if existing is None:
            session.add(UserOrganization(user_id=user.id, organization_id=orgs["A"].id))

        kpi = (await session.execute(
            select(KpiCatalog).where(KpiCatalog.kpi_code == METRIC,
                                     KpiCatalog.version == "v1.0")
        )).scalars().first()
        if kpi is None:
            session.add(KpiCatalog(
                kpi_code=METRIC, kpi_name="采购逾期未交行数", version="v1.0",
                status="PUBLISHED", created_by="admin", numerator="逾期未交行数",
                denominator="有效未关闭行数", unit="件",
            ))

        snapRows = (await session.execute(
            select(AiKnowledgeSnapshot).where(AiKnowledgeSnapshot.snapshot_id == SNAPSHOT_ID)
        )).scalars().all()
        if not snapRows:
            snapRows = [
                AiKnowledgeSnapshot(
                    snapshot_id=SNAPSHOT_ID, item_key="policy-v1-art2",
                    document_id="ont06_policy_v1.pdf", version_id="v1",
                    locator="page:1;section:第二条",
                    text="承诺到货日期早于工厂当地当天，且未交数量大于 0 的订单行，判定为逾期。",
                    status="VALID", created_by="admin",
                ),
                AiKnowledgeSnapshot(
                    snapshot_id=SNAPSHOT_ID, item_key="appendix-v1-overdue",
                    document_id="ont06_appendix_v1.xlsx", version_id="v1",
                    locator="sheet:逾期明细;cell:B2",
                    text="A / PO01-10 / 2026-12-13 / 30",
                    status="VALID", created_by="admin",
                ),
            ]
            session.add_all(snapRows)
            await session.flush()
            snapRows = (await session.execute(
                select(AiKnowledgeSnapshot).where(
                    AiKnowledgeSnapshot.snapshot_id == SNAPSHOT_ID
                )
            )).scalars().all()

        for order in PROCUREMENT_ORDERS:
            rowKey = f"{order['org']}:{order['poNo']}:{order['poLine']}"
            ex = (await session.execute(
                select(AiApplicationDatasetRow).where(
                    AiApplicationDatasetRow.dataset_key == DATASET,
                    AiApplicationDatasetRow.org_code == str(order["org"]),
                    AiApplicationDatasetRow.row_key == rowKey,
                )
            )).scalars().first()
            if ex is None:
                session.add(AiApplicationDatasetRow(
                    dataset_key=DATASET, org_code=str(order["org"]), row_key=rowKey,
                    payload={
                        "sample": order["sample"], "orgCode": order["org"],
                        "poNo": order["poNo"], "poLine": order["poLine"],
                        "supplierCode": order["supplierCode"],
                        "expectedDate": order["expectedDate"],
                        "orderQty": order["orderQty"], "orderStatus": order["orderStatus"],
                        "unit": order["unit"], "siteCode": order["siteCode"],
                        "receipts": order["receipts"],
                    },
                    created_by="admin",
                ))
        await session.commit()
        snapDigest = knowledgeSnapshotDigest(list(snapRows))
    return {"snapshotDigest": snapDigest, "orgA": orgs["A"].id}


async def main() -> int:
    seeded = await seedData()
    out: dict = {"seeded": seeded}
    from app.tests.integration._v14_p108_support import buildProcurementManifest

    async with E.apiClient() as ac:
        # 现取 ACTIVE 语义发布（当前全局 ACTIVE=26）+ 已批准规则清单
        act = await E.req(ac, "GET", "/api/v1/semantic/releases/active",
                          identity="admin", label="L2.04-12.active-release")
        actJson = act.json()
        rel_item = {
            "releaseId": actJson["id"], "version": actJson["version"],
            "manifestHash": actJson["manifestHash"],
        }
        approved = await E.req(ac, "GET", "/api/v1/business-rules/approved",
                               identity="admin", label="L2.04-12.approved-list")
        approvedRules = approved.json()
        parsed = [r for r in approvedRules
                  if r.get("code") == RULE_CODE and r.get("version") == RULE_VERSION]
        out["rule"] = {
            "approvedRules": [{k: r.get(k) for k in (
                "code", "version", "status", "approvedBy", "publishedBy",
                "effectiveFrom", "effectiveTo", "digest", "hitReasons")}
                for r in approvedRules],
            "targetRule": parsed[0] if parsed else None,
        }

        # 设计器目录：规则只列 PUBLISHED/ARCHIVED（APPROVED 的 Q4D05_ORDER_CHECK 不可选）
        cat = await E.req(ac, "GET", f"{BASE}/designer/catalog", identity="admin",
                          label="L2.04-12.designer-catalog")
        catJson = cat.json() if cat.status_code == 200 else {}
        out["catalogRules"] = [
            {"code": r.get("code"), "version": r.get("version"),
             "status": r.get("status"), "retired": r.get("retired"),
             "expired": r.get("expired"), "notYetEffective": r.get("notYetEffective")}
            for r in (catJson.get("rules") or [])
        ]
        out["catalogStatus"] = cat.status_code

        def manifestFor(appKey: str, withRule: bool) -> dict:
            m = buildProcurementManifest(
                releaseItem=rel_item,
                snapshotDigest=seeded["snapshotDigest"],
                modelId=MODEL_ID,
                reportId=None,
                appKey=appKey,
            )
            m["modelConfigs"] = {"items": [{"modelConfigId": MODEL_ID,
                                            "modelName": MODEL_NAME}], "emptyReason": None}
            m["rolePolicy"] = {"allowedRoles": ["user"], "deniedRoles": []}
            if withRule:
                m["rules"] = {"items": [{"code": RULE_CODE, "version": RULE_VERSION}]}
            return m

        async def setup(appKey: str, withRule: bool, name: str) -> dict:
            created = await E.req(ac, "POST", BASE, identity="admin",
                                  label=f"L2.04-12.create-{appKey}",
                                  json={"appKey": appKey, "name": name,
                                        "organizationScope": None, "owner": "admin"})
            res = {"create": {"status": created.status_code, "body": created.json()}}
            grant = await E.req(ac, "POST", f"{BASE}/{appKey}/grants", identity="admin",
                                label=f"L2.04-12.grant-{appKey}",
                                json={"subjectType": "ROLE", "subjectKey": "user",
                                      "permission": "READ"})
            res["grant"] = {"status": grant.status_code, "body": grant.json()}
            manifest = manifestFor(appKey, withRule)
            ver = await E.req(ac, "POST", f"{BASE}/{appKey}/versions", identity="admin",
                              label=f"L2.04-12.version-{appKey}",
                              json={"manifest": manifest, "changeReason": "D05 隔离应用绑定"})
            res["version"] = {"status": ver.status_code, "body": ver.json()}
            if ver.status_code != 201:
                return res
            vno = ver.json()["versionNo"]
            val = await E.req(ac, "POST", f"{BASE}/{appKey}/versions/{vno}/validate",
                              identity="admin", label=f"L2.04-12.validate-{appKey}")
            res["validate"] = {"status": val.status_code, "body": val.json()}
            if val.status_code != 200 or not val.json().get("valid"):
                return res
            app = await E.req(ac, "GET", f"{BASE}/{appKey}", identity="admin",
                              label=f"L2.04-12.get-app-{appKey}")
            pub = await E.req(ac, "POST", f"{BASE}/{appKey}/versions/{vno}/publish",
                              identity="admin", label=f"L2.04-12.publish-{appKey}",
                              json={"expectedRevision": app.json().get("revision")})
            res["publish"] = {"status": pub.status_code, "body": pub.json()}
            return res

        r12: dict = {}
        r12["ruleApp"] = await setup(APP_RULE, True, "Q4-D05 隔离采购只读（绑定已批准规则）")
        r12["noRuleApp"] = await setup(APP_NORULE, False, "Q4-D05 隔离采购只读（无规则对照）")
        # 查询（均以普通用户 demo_procurement 执行）
        qbody = {"question": "A 组织当前逾期未交行",
                 "filters": {"organizationCodes": ["A"]}}
        qrule = await E.req(ac, "POST", f"{BASE}/{APP_RULE}/query", identity="ordinary",
                            label="L2.04-12.query-rule-app", json=qbody)
        qnorule = await E.req(ac, "POST", f"{BASE}/{APP_NORULE}/query", identity="ordinary",
                              label="L2.04-12.query-norule-app", json=qbody)
        r12["queryRuleApp"] = {"status": qrule.status_code, "body": qrule.json()}
        r12["queryNoRuleApp"] = {"status": qnorule.status_code, "body": qnorule.json()}
        out["L2_04_row12_app"] = r12
        E.writeEvidence("l2_04_app_binding.json", out)

        def _summ(resp) -> dict:
            if resp.status_code != 200:
                return {"status": resp.status_code, "body": resp.json()}
            result = resp.json().get("result") or {}
            return {
                "status": resp.status_code,
                "overdueQty": result.get("overdueQty"),
                "overdueLines": result.get("overdueLines"),
                "ruleCode": result.get("ruleCode"),
                "ruleVersion": result.get("ruleVersion"),
                "rowSamples": [r.get("sample") for r in (result.get("rows") or [])],
                "rowsRuleFields": [
                    {k: r.get(k) for k in ("sample", "rowKey", "openQty",
                                           "ruleConclusion", "ruleHitRowId")}
                    for r in (result.get("rows") or [])
                ],
                "ruleEvaluationConclusions": [
                    {k: c.get(k) for k in ("rowKey", "conclusion", "matchedRowId")}
                    for c in ((result.get("ruleEvaluation") or {}).get("conclusions") or [])
                ],
                "runContractRule": {
                    k: (result.get("runContract") or {}).get(k)
                    for k in ("ruleCode", "ruleVersion")
                },
            }

        print(json.dumps({
            "catalogStatus": out["catalogStatus"],
            "catalogRules": out["catalogRules"],
            "approved": [(r.get("code"), r.get("version"), r.get("digest"))
                         for r in approvedRules],
            "ruleApp": {
                "create": r12["ruleApp"]["create"]["status"],
                "grant": r12["ruleApp"]["grant"]["status"],
                "version": r12["ruleApp"]["version"]["status"],
                "validate": r12["ruleApp"].get("validate"),
                "publish": r12["ruleApp"].get("publish", {}).get("status"),
            },
            "noRuleApp": {
                "create": r12["noRuleApp"]["create"]["status"],
                "publish": r12["noRuleApp"].get("publish", {}).get("status"),
            },
            "queryRule": _summ(qrule),
            "queryNoRule": _summ(qnorule),
        }, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
