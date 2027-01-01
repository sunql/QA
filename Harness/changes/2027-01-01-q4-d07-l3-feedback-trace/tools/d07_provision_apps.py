"""Q4-D07 · 建两真实应用（采购只读 + 生产计划达成率）并执行 L1.01。

- 采购应用经**真实设计器链路**：目录 → 预检 → 草稿 → 退出重开 → 重复保存 →
  校验 → 发布（绑定已发布规则 PROCUREMENT_LINE_JUDGEMENT@1）→ 试运行；
- 生产应用同链路（无规则分支，沿用 L2.04 #12 已批准设计）→ 试运行 73.33%；
- 所有写只发生在隔离库 5434；失败原样返回（脚本非零退出）。
"""

from __future__ import annotations

import asyncio
import copy
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import d07_env as E  # noqa: E402

BASE = "/api/v1/ai-applications"
RULE_BASE = "/api/v1/business-rules"
DESIGNER = f"{BASE}/designer"
PROC_APP = "procurement-readonly"
PROD_APP = "production-plan-attainment"
RULE_CODE = "PROCUREMENT_LINE_JUDGEMENT"
RULE_VERSION = 1
B2_STABLE_DIGEST = "d51192c962ff0bf04548f29f9983c2a2caf6fb35cdee786eb5d635261cedd2ef"
MODEL_ID = 1
PROC_ROLE = "D07_PROC_VIEWER"
PROD_ROLE = "D07_PROD_VIEWER"
PROC_QUESTION = "哪些订单逾期？"
PROD_QUESTION = "计划达成率是多少？"
PROD_FILTERS = {"period": "2026-12", "siteCode": "PLANT1", "unit": "件"}
ZERO_FILTERS = {"period": "2026-10", "siteCode": "PLANT1", "unit": "件"}


class FakeLlm:
    """进程内确定性替身模型（不触达外部 API ⇒ 零外发）。"""

    def __init__(self) -> None:
        self.calls: int = 0

    async def complete(self, messages: Any, **kwargs: Any) -> Any:
        from app.infrastructure.llm.base_client import LlmResponse

        self.calls += 1
        return LlmResponse(
            content="依据当前授权范围与知识快照条款生成的只读结论（本地替身模型，零外发）。",
            modelName="d06-chat",
            promptTokens=120,
            completionTokens=30,
            totalTokens=150,
        )


def installFakeLlm() -> FakeLlm:
    import app.services.ai_application_answer as answerModule

    fake = FakeLlm()
    answerModule.createClient = lambda config: fake  # type: ignore[assignment]
    return fake


def procSelections() -> dict[str, Any]:
    return {
        "releaseId": 21,
        "objectCodes": ["PUR_ORDER_DETAIL"],
        "metrics": [{"metricCode": "OVERDUE_LINES", "version": "v1"}],
        "snapshotIds": ["ont06-policy-v1"],
        "modelConfigId": MODEL_ID,
        "promptTemplateId": "d06-proc-readonly",
        "promptVersion": 1,
        "promptContent": "你是采购只读分析助手：只引用授权订单行与现行条款，不执行任何写动作。",
        "toolNames": ["pending_delivery_query"],
        "allowedRoles": [PROC_ROLE],
        "ruleCode": RULE_CODE,
        "ruleVersion": RULE_VERSION,
        "queryKind": "OVERDUE_OPEN_LINES",
        "dataset": "procurement_demo_v1",
        "defaultAsOfDate": "2026-12-14",
        "step": "TOOLS",
    }


def prodSelections() -> dict[str, Any]:
    return {
        "releaseId": 21,
        "objectCodes": ["PRODUCTION_PLAN"],
        "metrics": [{"metricCode": "PRODUCTION_PLAN_ATTAINMENT", "version": "v1.0"}],
        "snapshotIds": ["prod-plan-policy-v1"],
        "modelConfigId": MODEL_ID,
        "promptTemplateId": "d07-user-prod-attainment",
        "promptVersion": 1,
        "promptContent": "只按清单指标配置展示计划达成率与期间/分子/分母/证据。",
        "toolNames": [],
        "allowedRoles": [PROD_ROLE],
        "queryKind": "RATIO_AGGREGATE",
        "queryMetricCode": "PRODUCTION_PLAN_ATTAINMENT",
        "dataset": "production_plan_demo_v1",
        "numeratorMetric": "completed_qty",
        "denominatorMetric": "plan_qty",
        "step": "TOOLS",
    }


async def _catalog(ac: Any, step: str, log: list[dict[str, Any]]) -> dict[str, Any]:
    resp = await E.req(ac, "GET", f"{DESIGNER}/catalog", headers=E.stub("admin"), label=f"{step}.catalog")
    assert resp.status_code == 200, resp.text
    data = resp.json()
    log.append(
        {
            "step": "catalog",
            "status": resp.status_code,
            "rules": [
                {k: row.get(k) for k in ("code", "version", "status", "expired", "notYetEffective", "retired")}
                for row in data.get("rules", [])
            ],
            "datasets": [row.get("datasetKey") for row in data.get("datasets", [])],
            "objects": [row.get("objectCode") for row in data.get("objects", [])],
            "metrics": [(row.get("metricCode"), row.get("version")) for row in data.get("metrics", []) if row.get("metricCode") in ("OVERDUE_LINES", "PRODUCTION_PLAN_ATTAINMENT")],
        }
    )
    return data


async def _requireRule(ac: Any, log: list[dict[str, Any]]) -> dict[str, Any]:
    approved = await E.req(ac, "GET", f"{RULE_BASE}/approved", headers=E.stub("admin"), label="L1.01.approved")
    assert approved.status_code == 200, approved.text
    entries = [r for r in approved.json() if r.get("code") == RULE_CODE and r.get("status") == "PUBLISHED"]
    assert len(entries) == 1, approved.json()
    listed = await E.req(ac, "GET", f"{RULE_BASE}/{RULE_CODE}", headers=E.stub("admin"), label="L1.01.rule-versions")
    assert listed.status_code == 200, listed.text
    versions = [r for r in listed.json() if r.get("status") == "PUBLISHED" and r.get("version") == RULE_VERSION]
    assert len(versions) == 1, listed.json()
    entry = entries[0]
    assert entry["digest"] == versions[0]["digest"] == B2_STABLE_DIGEST, (entry, versions[0])
    info = {
        "code": entry["code"],
        "version": int(entry["version"]),
        "digest": entry["digest"],
        "name": entry.get("name"),
        "effectiveFrom": entry.get("effectiveFrom"),
        "effectiveTo": entry.get("effectiveTo"),
        "approvedBy": entry.get("approvedBy"),
        "publishedBy": entry.get("publishedBy"),
    }
    log.append({"step": "approvedRule", "status": 200, "rule": info})
    return info


async def _createDraftRule(ac: Any, log: list[dict[str, Any]]) -> dict[str, Any]:
    from app.services.business_rule.procurement_rules import PROCUREMENT_RULE_TEMPLATE

    definition = copy.deepcopy(PROCUREMENT_RULE_TEMPLATE)
    definition["code"] = "Q4D06_DRAFT_RULE"
    definition["name"] = "D06 草稿规则（不可选负例）"
    resp = await E.req(
        ac,
        "POST",
        RULE_BASE,
        headers=E.stub("admin"),
        label="L1.01.create-draft-rule",
        json={"definition": definition},
    )
    log.append({"step": "createDraftRule", "status": resp.status_code, "body": resp.text[:300]})
    return {"status": resp.status_code, "body": resp.json() if resp.headers.get("content-type", "").startswith("application/json") else resp.text}


async def _provisionApp(
    ac: Any,
    *,
    appKey: str,
    name: str,
    organizationScope: str | None,
    owner: str,
    grantRole: str,
    selections: dict[str, Any],
    step: str,
) -> dict[str, Any]:
    log: list[dict[str, Any]] = []
    created = await E.req(
        ac,
        "POST",
        BASE,
        headers=E.stub("admin"),
        label=f"{step}.create-app",
        json={"appKey": appKey, "name": name, "organizationScope": organizationScope, "owner": owner},
    )
    assert created.status_code == 201, created.text
    granted = await E.req(
        ac,
        "POST",
        f"{BASE}/{appKey}/grants",
        headers=E.stub("admin"),
        label=f"{step}.grant",
        json={"subjectType": "ROLE", "subjectKey": grantRole, "permission": "READ"},
    )
    assert granted.status_code == 201, granted.text

    catalog = await _catalog(ac, step, log)
    preview = await E.req(
        ac,
        "POST",
        f"{DESIGNER}/preview",
        headers=E.stub("admin"),
        label=f"{step}.preview",
        json={"appKey": appKey, "selections": selections},
    )
    assert preview.status_code == 200, preview.text
    previewBody = preview.json()
    assert previewBody["validation"]["valid"] is True, previewBody["validation"]
    saved = await E.req(
        ac,
        "POST",
        f"{DESIGNER}/drafts",
        headers=E.stub("admin"),
        label=f"{step}.save-draft",
        json={"appKey": appKey, "selections": selections},
    )
    assert saved.status_code == 201, saved.text
    versionNo = int(saved.json()["versionNo"])
    # 退出重开：应用详情 + 选择键信封回读
    reopenApp = await E.req(ac, "GET", f"{BASE}/{appKey}", headers=E.stub("admin"), label=f"{step}.reopen-app")
    assert reopenApp.status_code == 200, reopenApp.text
    envelope = await E.req(
        ac,
        "GET",
        f"{DESIGNER}/selections",
        headers=E.stub("admin"),
        label=f"{step}.reopen-selections",
        params={"appKey": appKey, "versionNo": versionNo},
    )
    assert envelope.status_code == 200, envelope.text
    restored = envelope.json()["selections"]
    # 重复保存同配置：无 422（幂等，不新建版本）
    resave = await E.req(
        ac,
        "POST",
        f"{DESIGNER}/drafts",
        headers=E.stub("admin"),
        label=f"{step}.resave",
        json={"appKey": appKey, "selections": restored},
    )
    assert resave.status_code in (200, 201), resave.text
    assert int(resave.json()["versionNo"]) == versionNo, resave.text
    versionsAfterResave = reopenApp.json().get("versions") or []
    assert len(versionsAfterResave) == 1, versionsAfterResave
    validated = await E.req(
        ac, "POST", f"{BASE}/{appKey}/versions/{versionNo}/validate", headers=E.stub("admin"), label=f"{step}.validate"
    )
    assert validated.status_code == 200 and validated.json()["valid"] is True, validated.text
    detail = (await E.req(ac, "GET", f"{BASE}/{appKey}", headers=E.stub("admin"), label=f"{step}.detail")).json()
    published = await E.req(
        ac,
        "POST",
        f"{BASE}/{appKey}/versions/{versionNo}/publish",
        headers=E.stub("admin"),
        label=f"{step}.publish",
        json={"expectedRevision": detail["revision"]},
    )
    assert published.status_code == 200, published.text
    log.append(
        {
            "step": "flow",
            "versionNo": versionNo,
            "manifestDigest": previewBody["manifestDigest"],
            "candidateDigest": previewBody["candidateDigest"],
            "resavedVersionNo": resave.json()["versionNo"],
            "versionCount": len(versionsAfterResave),
            "publishedStatus": published.json().get("status"),
            "activeVersionNo": published.json().get("activeVersionNo"),
            "revision": published.json().get("revision"),
        }
    )
    return {"log": log, "catalog": catalog, "versionNo": versionNo, "preview": previewBody, "published": published.json()}


async def _negatives(ac: Any, appKey: str, selections: dict[str, Any]) -> dict[str, Any]:
    """非法字段 / 草稿规则负例。"""
    out: dict[str, Any] = {}
    badField = dict(selections)
    badField["sql"] = "SELECT * FROM secret"  # extra="forbid"
    resp = await E.req(
        ac,
        "POST",
        f"{DESIGNER}/preview",
        headers=E.stub("admin"),
        label="L1.01.preview-illegal-field",
        json={"appKey": appKey, "selections": badField},
    )
    out["illegalFieldPreview"] = {"status": resp.status_code, "body": resp.text[:400]}
    badApp = await E.req(
        ac,
        "PUT",
        f"{BASE}/{appKey}",
        headers=E.stub("admin"),
        label="L1.01.update-illegal-field",
        json={"name": "x", "illegalField": "y"},
    )
    out["illegalAppField"] = {"status": badApp.status_code, "body": badApp.text[:300]}
    draftSelections = dict(selections)
    draftSelections["ruleCode"] = "Q4D06_DRAFT_RULE"
    draftSelections["ruleVersion"] = 1
    draftPreview = await E.req(
        ac,
        "POST",
        f"{DESIGNER}/preview",
        headers=E.stub("admin"),
        label="L1.01.preview-draft-rule",
        json={"appKey": appKey, "selections": draftSelections},
    )
    out["draftRulePreview"] = {"status": draftPreview.status_code, "body": draftPreview.text[:500]}
    return out


async def _trialRun(
    ac: Any,
    session: Any,
    username: str,
    appKey: str,
    *,
    question: str,
    filters: dict[str, Any],
) -> dict[str, Any]:
    token = await E.signToken(session, username)
    hdr = E.bearer(token)
    resolved = await E.req(ac, "GET", f"{BASE}/{appKey}/resolve", headers=hdr, label=f"trial.{appKey}.resolve")
    assert resolved.status_code == 200, resolved.text
    created = await E.req(ac, "POST", f"{BASE}/{appKey}/sessions", headers=hdr, label=f"trial.{appKey}.session")
    assert created.status_code == 201, created.text
    sessionId = created.json()["sessionId"]
    query = await E.req(
        ac,
        "POST",
        f"{BASE}/{appKey}/query",
        headers=hdr,
        label=f"trial.{appKey}.query",
        json={"sessionId": sessionId, "question": question, "filters": filters, "parameters": {}},
    )
    return {
        "resolve": resolved.json(),
        "session": created.json(),
        "queryStatus": query.status_code,
        "run": query.json() if query.status_code == 200 else query.text,
    }


async def main() -> int:
    fake = installFakeLlm()
    evidence: dict[str, Any] = {"fakeLlmCalls": 0}
    row01: dict[str, Any] = {}
    async with E.apiClient() as ac, E.dbSession() as session:
        rule = await _requireRule(ac, [])
        evidence["rule"] = rule
        row01["rule"] = rule

        draftRule = await _createDraftRule(ac, [])
        row01["draftRule"] = draftRule

        proc = await _provisionApp(
            ac,
            appKey=PROC_APP,
            name="采购只读问答",
            organizationScope=None,
            owner="sunql",
            grantRole=PROC_ROLE,
            selections=procSelections(),
            step="L1.01.proc",
        )
        catalogRules = [f"{r['code']}@{r['version']}" for r in proc["catalog"]["rules"]]
        assert f"{RULE_CODE}@{RULE_VERSION}" in catalogRules, catalogRules
        assert not any("Q4D06_DRAFT_RULE" in key for key in catalogRules), "草稿规则不得出现在目录"
        neg = await _negatives(ac, PROC_APP, procSelections())
        assert neg["illegalFieldPreview"]["status"] == 422, neg
        assert neg["illegalAppField"]["status"] == 422, neg
        assert neg["draftRulePreview"]["status"] == 422, neg
        procTrial = await _trialRun(
            ac, session, "d07-user-a", PROC_APP, question=PROC_QUESTION, filters={"organizationCodes": ["A"]}
        )
        assert procTrial["queryStatus"] == 200, procTrial
        procResult = procTrial["run"]["result"]
        assert procResult["overdueQty"] == 60 and procResult["overdueLines"] == 2, procResult
        assert procResult["ruleCode"] == RULE_CODE and procResult["ruleVersion"] == RULE_VERSION, procResult
        assert procResult["ruleEvaluation"]["overdueRowKeys"] == ["A:PO01:10", "A:PO04:10"], procResult["ruleEvaluation"]
        row01["procurement"] = {
            "appKey": PROC_APP,
            "log": proc["log"],
            "negatives": neg,
            "trialRun": {
                "resolveStatus": 200,
                "versionNo": procTrial["resolve"]["versionNo"],
                "manifestDigest": procTrial["resolve"]["manifestDigest"],
                "hitType": procTrial["resolve"]["hitType"],
                "sessionId": procTrial["session"]["sessionId"],
                "runId": procTrial["run"]["runId"],
                "executionId": procTrial["run"]["executionId"],
                "overdueQty": procResult["overdueQty"],
                "overdueLines": procResult["overdueLines"],
                "ruleCode": procResult.get("ruleCode"),
                "ruleVersion": procResult.get("ruleVersion"),
                "ruleEvaluation": procResult.get("ruleEvaluation"),
                "rowKeys": [r["rowKey"] for r in procResult.get("rows", [])],
            },
        }

        prod = await _provisionApp(
            ac,
            appKey=PROD_APP,
            name="生产计划达成率",
            organizationScope="PLANT",
            owner="admin",
            grantRole=PROD_ROLE,
            selections=prodSelections(),
            step="L1.01.prod",
        )
        prodTrial = await _trialRun(
            ac, session, "d07-user-prod", PROD_APP, question=PROD_QUESTION, filters=PROD_FILTERS
        )
        assert prodTrial["queryStatus"] == 200, prodTrial
        prodResult = prodTrial["run"]["result"]
        zeroTrial = await _trialRun(
            ac, session, "d07-user-prod", PROD_APP, question="零计划达成率？", filters=ZERO_FILTERS
        )
        row01["production"] = {
            "appKey": PROD_APP,
            "log": prod["log"],
            "trialRun": {
                "resolveStatus": 200,
                "versionNo": prodTrial["resolve"]["versionNo"],
                "manifestDigest": prodTrial["resolve"]["manifestDigest"],
                "sessionId": prodTrial["session"]["sessionId"],
                "runId": prodTrial["run"]["runId"],
                "executionId": prodTrial["run"]["executionId"],
                "numerator": prodResult.get("numerator"),
                "denominator": prodResult.get("denominator"),
                "value": prodResult.get("value"),
                "displayText": prodResult.get("displayText"),
                "status": prodResult.get("status"),
                "zeroPlan": {
                    "status": (zeroTrial.get("run") or {}).get("result", {}).get("status")
                    if isinstance(zeroTrial.get("run"), dict)
                    else None,
                    "displayText": (zeroTrial.get("run") or {}).get("result", {}).get("displayText")
                    if isinstance(zeroTrial.get("run"), dict)
                    else None,
                },
            },
        }
        assert prodResult["numerator"] == 110 and prodResult["denominator"] == 150, prodResult
        assert prodResult["displayText"] == "73.33%", prodResult
        if isinstance(zeroTrial.get("run"), dict):
            zeroResult = zeroTrial["run"]["result"]
            assert zeroResult["status"] == "NO_DATA" and zeroResult["displayText"] == "无数据", zeroResult

    evidence["fakeLlmCalls"] = fake.calls
    evidence["procurement"] = row01["procurement"]
    evidence["production"] = row01["production"]
    E.writeEvidence("world.json", evidence)
    E.writeEvidence("row_01_l1_01.json", row01)
    print(json.dumps({"ok": True, "fakeLlmCalls": fake.calls, "proc": row01["procurement"]["trialRun"], "prod": row01["production"]["trialRun"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
