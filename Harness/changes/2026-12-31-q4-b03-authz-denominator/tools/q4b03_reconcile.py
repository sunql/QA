#!/usr/bin/env python3
"""Q4-B03 · 授权矩阵 / 真实角色 / 检索分母对账（只读；不改产品代码）。

用途
----
1. **授权矩阵**：把「主体 × 授权层 L0/L1/L2 × 数据域 × 业务对象」逐格判成
   ``已授权`` / ``未授权`` / ``无法判定``，并逐格附**可复核的证据来源**
   （函数名 + 表名 + 判定条件）。
2. **真实角色清单**：从库读出 ``roles`` / ``users`` / ``user_roles`` /
   ``user_organizations``，标出**没有角色码**的业务签核角色（只能写「待建」）。
3. **检索分母对账**：把「候选集」「跨源过滤后集」「授权过滤后集」三个分母分别
   算出来，并定位「过滤后恒空」的 fail-closed 情形（Milvus v2 治理维度全空）。
4. **O-14 分粒度复核**：沿用 D01 已改写的「表级零重叠 ⇒ 不可相减」口径，
   只做同粒度覆盖读数，不做跨粒度相减。

纪律
----
* 只允许 ``SELECT``；连接目标必须是回环 5433 / ``qa_metadata``（共享只读库）。
* 不输出任何凭据（口令 / token / api_key / secret）。
* 不写库；不调用任何写接口；不改生产代码。

用法::

    cd backend
    B03_SHARED_PG_URL="postgresql+asyncpg://$USER:$PW@localhost:5433/qa_metadata" \\
    .venv/bin/python ../Harness/changes/2026-12-31-q4-b03-authz-denominator/tools/q4b03_reconcile.py \\
      --out-dir ../Harness/changes/2026-12-31-q4-b03-authz-denominator/artifacts
"""

from __future__ import annotations

import argparse
import asyncio
import csv
import json
import os
import sys
from pathlib import Path
from typing import Any

BACKEND_DIR = Path(__file__).resolve().parents[4] / "backend"
sys.path.insert(0, str(BACKEND_DIR))

SHARED_HOST = "localhost"
SHARED_PORT = 5433
SHARED_DB = "qa_metadata"

#: 授权层定义（仓内口径；每层的判定入口都写进证据列）。
#:
#: - ``L0`` = **数据源可见性**：``data_source.visible_roles``
#:   （``datasource_service.isDatasourceVisible``：空 ⇒ 全员可见；admin 恒可见）。
#: - ``L1`` = **表级 ACL**：``data_permission_grant`` 三主体并集（USER ∪ ROLE ∪
#:   ORGANIZATION），``admin`` 旁路全表；受 ``data_source.table_acl_enabled``
#:   源级开关控制（关 ⇒ 只做 L0，不校验表）。
#: - ``L2`` = **域 / 业务对象可见性**：``data_domain.primary_org_id →
#:   organizations.code ∈ user.departments``，再由可见域推业务对象集合
#:   （``knowledge/permission.resolveKnowledgeScope``）。
LAYERS: tuple[str, ...] = ("L0", "L1", "L2")

VERDICT_AUTHORIZED = "已授权"
VERDICT_DENIED = "未授权"
VERDICT_UNDECIDABLE_ROLE = "无法判定（缺角色码）"
VERDICT_UNDECIDABLE_BINDING = "无法判定（缺 source_table 绑定）"

#: 业务签核所需的角色码（D01 ``approval-checklist.csv`` B3/B03-ROLE 行）。
#: 真实库里**不存在**这些角色码 ⇒ 相应格子只能写「无法判定（缺角色码）」。
REQUIRED_BUSINESS_ROLE_CODES: tuple[str, ...] = (
    "purchaser",
    "legal",
    "security_officer",
    "data_steward",
    "session_product",
)

#: 候选集 / 授权快照所在的数据源（``modeling_run.source_ids=[1]`` →
#: ``discovery_source.id=1`` → ``data_source.id=1``）。
PRIMARY_DATASOURCE_ID = 1


def _guard(sharedUrl: str) -> str:
    """只允许回环 5433 / qa_metadata 只读共享库。"""
    from sqlalchemy.engine import make_url

    parsed = make_url(sharedUrl)
    if (
        (parsed.host or "").lower() not in {"localhost", "127.0.0.1", "::1"}
        or (parsed.port or 0) != SHARED_PORT
        or parsed.database != SHARED_DB
    ):
        raise SystemExit(
            f"拒绝：只读共享库必须为 {SHARED_HOST}:{SHARED_PORT}/{SHARED_DB}"
        )
    return sharedUrl


def _writeCsv(path: Path, rows: list[dict[str, Any]], header: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=header, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(row)


def _jsonDefault(value: Any) -> str:
    """datetime / Decimal 等非 JSON 原生类型统一转字符串。"""
    return str(value)


async def collect(sharedUrl: str) -> dict[str, Any]:
    """只读采集本包所需全部事实。"""
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(sharedUrl)
    async with engine.connect() as conn:

        async def rows(sql: str, **params: Any) -> list[dict[str, Any]]:
            result = await conn.execute(text(sql), params or None)
            return [dict(r) for r in result.mappings().all()]

        # --- 主体：角色 / 用户 / 绑定 -------------------------------------
        roles = await rows("SELECT id, code, name FROM roles ORDER BY id")
        users = await rows(
            "SELECT id, username, display_name, enabled, restricted_access, "
            "must_change_password FROM users ORDER BY id"
        )
        userRoles = await rows(
            "SELECT ur.user_id, u.username, ur.role_id, r.code AS role_code "
            "FROM user_roles ur JOIN users u ON u.id = ur.user_id "
            "JOIN roles r ON r.id = ur.role_id ORDER BY ur.user_id"
        )
        userOrgs = await rows(
            "SELECT uo.user_id, u.username, uo.organization_id, o.code AS org_code "
            "FROM user_organizations uo JOIN users u ON u.id = uo.user_id "
            "LEFT JOIN organizations o ON o.id = uo.organization_id "
            "ORDER BY uo.user_id"
        )
        l3Acl = await rows("SELECT * FROM l3_acl ORDER BY id")

        # --- 数据源（L0 层 + L1 源级开关） -------------------------------
        dataSources = await rows(
            "SELECT id, name, type, visible_roles, table_acl_enabled, "
            "table_acl_asset_mode, is_active FROM data_source ORDER BY id"
        )

        # --- 表级 ACL（L1 层） --------------------------------------------
        grants = await rows(
            "SELECT g.id, g.datasource_id, g.subject_type, g.subject_id, "
            "g.table_name, "
            "CASE g.subject_type WHEN 'ROLE' THEN (SELECT r.code FROM roles r "
            "  WHERE r.id = g.subject_id) WHEN 'USER' THEN (SELECT u.username "
            "  FROM users u WHERE u.id = g.subject_id) WHEN 'ORGANIZATION' "
            "  THEN (SELECT o.code FROM organizations o WHERE o.id = g.subject_id) "
            "END AS subject_label "
            "FROM data_permission_grant g ORDER BY g.datasource_id, "
            "g.subject_type, g.subject_id, g.table_name"
        )
        assetGrants = await rows("SELECT count(*) AS n FROM data_permission_asset_grant")
        assetClaims = await rows("SELECT count(*) AS n FROM data_permission_asset_claim")

        # --- 域 / 业务对象（L2 层） --------------------------------------
        domains = await rows(
            "SELECT d.code, d.name, d.primary_org_id, o.code AS primary_org_code, "
            "d.enabled FROM data_domain d "
            "LEFT JOIN organizations o ON o.id = d.primary_org_id "
            "ORDER BY d.code"
        )
        businessObjects = await rows(
            "SELECT bo.code, bo.name, bo.primary_domain_id, bo.header_class_id, "
            "oc.class_name AS header_class_name, oc.source_table, "
            "oc.object_type, oc.object_owner, oc.valid_to "
            "FROM business_object bo "
            "LEFT JOIN ontology_class oc ON oc.id = bo.header_class_id "
            "ORDER BY bo.code"
        )
        boDomains = await rows(
            "SELECT bo_code, domain_id FROM business_object_domain "
            "ORDER BY bo_code, domain_id"
        )
        publication = await rows(
            "SELECT count(*) AS n FROM business_object_release_publication"
        )

        # --- 发布 / 审批 / 规则 ------------------------------------------
        releases = await rows(
            "SELECT id, domain_code, version, status, created_by, activated_time "
            "FROM semantic_release ORDER BY id"
        )
        approvalTasks = await rows(
            "SELECT subject_type, matrix_code, status, count(*) AS n, "
            "count(approver_user) AS with_approver FROM approval_task "
            "GROUP BY subject_type, matrix_code, status ORDER BY matrix_code, status"
        )
        ruleSets = await rows("SELECT count(*) AS n FROM business_rule_set")
        policyVersion = await rows(
            "SELECT scope_key, version FROM permission_policy_version"
        )

        # --- 候选集 / 快照 / 召回集（分母） ------------------------------
        modelingRuns = await rows(
            "SELECT id, scope_key, status, source_ids, table_names, document_ids, "
            "prompt_version, model_version, created_by, created_time "
            "FROM modeling_run ORDER BY id"
        )
        candidates = await rows(
            "SELECT id, run_id, candidate_type, target_key, status, confidence, "
            "source_refs FROM modeling_candidate ORDER BY run_id, id"
        )
        snapshots = await rows(
            "SELECT id, source_id, schema_hash, table_count, column_count, "
            "captured_at, created_by FROM metadata_snapshot ORDER BY id"
        )
        liveClasses = await rows(
            "SELECT id, class_name, source_table, object_type, object_owner, "
            "valid_to FROM ontology_class WHERE valid_to IS NULL "
            "ORDER BY class_name"
        )
        candidateEvents = await rows(
            "SELECT count(*) AS n FROM modeling_candidate_event"
        )
        schemaCache = await rows(
            "SELECT id, datasource_id, schema_data FROM schema_cache "
            "WHERE datasource_id = :ds ORDER BY id",
            ds=PRIMARY_DATASOURCE_ID,
        )

    return {
        "roles": roles,
        "users": users,
        "userRoles": userRoles,
        "userOrgs": userOrgs,
        "l3Acl": l3Acl,
        "dataSources": dataSources,
        "grants": grants,
        "assetGrants": assetGrants,
        "assetClaims": assetClaims,
        "domains": domains,
        "businessObjects": businessObjects,
        "boDomains": boDomains,
        "publication": publication,
        "releases": releases,
        "approvalTasks": approvalTasks,
        "ruleSets": ruleSets,
        "policyVersion": policyVersion,
        "modelingRuns": modelingRuns,
        "candidates": candidates,
        "snapshots": snapshots,
        "liveClasses": liveClasses,
        "candidateEvents": candidateEvents,
        "schemaCache": schemaCache,
    }


# ---------------------------------------------------------------------------
# 纯推导（不碰 DB）
# ---------------------------------------------------------------------------


def _normalizeTable(raw: str | None) -> str | None:
    """表名归一：裸名大写、去 owner 前缀（与 ``normalizeTableName`` 同口径）。"""
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    if "." in text:
        text = text.rsplit(".", 1)[-1]
    text = text.strip('"`[]')
    return text.upper() or None


def buildUserTableSets(data: dict[str, Any]) -> dict[int, dict[str, Any]]:
    """每个用户的 L1 有效表集合（USER ∪ ROLE ∪ ORGANIZATION 三主体并集）。"""
    roleIdsByUser: dict[int, list[int]] = {}
    for row in data["userRoles"]:
        roleIdsByUser.setdefault(int(row["user_id"]), []).append(int(row["role_id"]))
    orgIdsByUser: dict[int, list[int]] = {}
    for row in data["userOrgs"]:
        orgIdsByUser.setdefault(int(row["user_id"]), []).append(int(row["organization_id"]))

    out: dict[int, dict[str, Any]] = {}
    for user in data["users"]:
        userId = int(user["id"])
        entry: dict[str, Any] = {
            "userId": userId,
            "username": user["username"],
            "roleIds": roleIdsByUser.get(userId, []),
            "orgIds": orgIdsByUser.get(userId, []),
            "perDatasource": {},
        }
        for grant in data["grants"]:
            subjectHit = (
                grant["subject_type"] == "USER"
                and int(grant["subject_id"]) == userId
            ) or (
                grant["subject_type"] == "ROLE"
                and int(grant["subject_id"]) in entry["roleIds"]
            ) or (
                grant["subject_type"] == "ORGANIZATION"
                and int(grant["subject_id"]) in entry["orgIds"]
            )
            if not subjectHit:
                continue
            ds = int(grant["datasource_id"])
            perDs = entry["perDatasource"].setdefault(
                ds, {"fullAccess": False, "tables": set(), "sources": set()}
            )
            sourceTag = f"{grant['subject_type']}:{grant['subject_label']}"
            if grant["table_name"] is None:
                perDs["fullAccess"] = True
                perDs["sources"].add(sourceTag)
            else:
                normalized = _normalizeTable(grant["table_name"])
                if normalized:
                    perDs["tables"].add(normalized)
                    perDs["sources"].add(sourceTag)
        for perDs in entry["perDatasource"].values():
            perDs["tables"] = sorted(perDs["tables"])
            perDs["sources"] = sorted(perDs["sources"])
        out[userId] = entry
    return out


def buildDepartmentMap(data: dict[str, Any]) -> dict[int, list[str]]:
    """用户 → 组织 code 集合（``knowledge/permission.resolveKnowledgeScope`` 口径）。"""
    out: dict[int, list[str]] = {}
    for row in data["userOrgs"]:
        if row["org_code"]:
            out.setdefault(int(row["user_id"]), []).append(str(row["org_code"]))
    return {k: sorted(set(v)) for k, v in out.items()}


def visibleDomainsFor(
    domains: list[dict[str, Any]],
    *,
    departments: list[str],
    isAdmin: bool,
) -> tuple[list[str], dict[str, str]]:
    """推导可见域集合（admin ⇒ 全部 enabled 域；否则 primary_org_code ∈ departments）。"""
    visible: list[str] = []
    denied: dict[str, str] = {}
    allowed = set(departments)
    for row in domains:
        if not row["enabled"]:
            denied[row["code"]] = "域 disabled"
            continue
        if isAdmin:
            visible.append(row["code"])
            continue
        orgCode = row["primary_org_code"]
        if not orgCode:
            denied[row["code"]] = "primary_org_id IS NULL ⇒ fail-closed 不放行"
        elif orgCode not in allowed:
            denied[row["code"]] = f"primary_org_code={orgCode} ∉ 用户组织"
        else:
            visible.append(row["code"])
    return sorted(visible), denied


def boDomainSet(
    businessObjects: list[dict[str, Any]], boDomains: list[dict[str, Any]]
) -> dict[str, set[str]]:
    """业务对象 → 归属域集合（主域 + 附域）。"""
    out: dict[str, set[str]] = {}
    for row in businessObjects:
        out.setdefault(row["code"], set()).add(str(row["primary_domain_id"]))
    for row in boDomains:
        out.setdefault(row["bo_code"], set()).add(str(row["domain_id"]))
    return out


def datasourceVisible(
    dataSource: dict[str, Any], *, roleCodes: list[str], isAdmin: bool
) -> tuple[bool, str]:
    """``datasource_service.isDatasourceVisible`` 同口径。"""
    if isAdmin:
        return True, "admin 旁路：恒可见"
    visibleRoles = (dataSource["visible_roles"] or "").strip()
    if not visibleRoles:
        return True, "visible_roles 为空 ⇒ 全员可见（向后兼容存量行）"
    codes = {x.strip() for x in visibleRoles.split(",") if x.strip()}
    hit = bool(codes & set(roleCodes))
    return hit, (
        f"visible_roles={visibleRoles} 与角色码 {sorted(roleCodes)} "
        + ("有交集 ⇒ 可见" if hit else "无交集 ⇒ 不可见")
    )


def buildMatrix(data: dict[str, Any]) -> list[dict[str, Any]]:
    """逐格生成授权矩阵行。

    主体三类：
    1. **真实用户**（15 个）—— 有 DB 身份，可逐格判。
    2. **真实角色**（``roles`` 两行）—— 角色码层结论（成员并集上界）。
    3. **缺失业务角色码**（``REQUIRED_BUSINESS_ROLE_CODES``）—— 库中不存在 ⇒ 全格
       「无法判定（缺角色码）」。
    """
    rows: list[dict[str, Any]] = []
    domains = data["domains"]
    businessObjects = data["businessObjects"]
    boDomains = boDomainSet(businessObjects, data["boDomains"])
    userSets = buildUserTableSets(data)
    deptMap = buildDepartmentMap(data)
    roleIdsByUser: dict[int, list[int]] = {}
    for row in data["userRoles"]:
        roleIdsByUser.setdefault(int(row["user_id"]), []).append(int(row["role_id"]))
    roleCodeById = {r["id"]: r["code"] for r in data["roles"]}
    primaryDs = PRIMARY_DATASOURCE_ID
    primaryDsRow = next(
        (d for d in data["dataSources"] if int(d["id"]) == primaryDs), None
    )

    def emit(
        *,
        subjectType: str,
        subject: str,
        roleCodes: list[str],
        layer: str,
        scopeType: str,
        scope: str,
        verdict: str,
        evidence: str,
        note: str,
    ) -> None:
        rows.append(
            {
                "subjectType": subjectType,
                "subject": subject,
                "roleCodes": "|".join(roleCodes),
                "layer": layer,
                "scopeType": scopeType,
                "scope": scope,
                "verdict": verdict,
                "evidence": evidence,
                "note": note,
            }
        )

    def subjectRows(
        subjectType: str,
        subjectCode: str,
        *,
        isAdmin: bool,
        departments: list[str],
        tables: list[str],
        fullAccess: bool,
        roleCodes: list[str],
        note: str,
    ) -> None:
        # ---------- L0：数据源可见性（逐数据源） ------------------------
        for ds in data["dataSources"]:
            ok, evidence = datasourceVisible(
                ds, roleCodes=roleCodes, isAdmin=isAdmin
            )
            emit(
                subjectType=subjectType,
                subject=subjectCode,
                roleCodes=roleCodes,
                layer="L0",
                scopeType="data_source",
                scope=f"{ds['id']}:{ds['name']}",
                verdict=VERDICT_AUTHORIZED if ok else VERDICT_DENIED,
                evidence=f"datasource_service.isDatasourceVisible：{evidence}",
                note=note,
            )
        # ---------- L1 / L2：数据域 + 业务对象 ---------------------------
        visibleDomains, domainDenied = visibleDomainsFor(
            domains, departments=departments, isAdmin=isAdmin
        )
        visibleSet = set(visibleDomains)
        for domain in domains:
            domainCode = domain["code"]
            if domainCode in visibleSet:
                l2Verdict = VERDICT_AUTHORIZED
                l2Evidence = (
                    "knowledge/permission.deriveVisibleDomains："
                    f"primary_org_code={domain['primary_org_code']} ∈ 用户组织"
                    if not isAdmin
                    else "knowledge/permission.deriveVisibleDomains：admin 旁路 ⇒ 全部 enabled 域可见"
                )
            else:
                l2Verdict = VERDICT_DENIED
                l2Evidence = (
                    "knowledge/permission.deriveVisibleDomains："
                    f"{domainDenied.get(domainCode, '域不可见')}"
                )
            emit(
                subjectType=subjectType,
                subject=subjectCode,
                roleCodes=roleCodes,
                layer="L2",
                scopeType="data_domain",
                scope=domainCode,
                verdict=l2Verdict,
                evidence=l2Evidence,
                note=note,
            )
        for bo in businessObjects:
            boCode = bo["code"]
            sourceTable = _normalizeTable(bo["source_table"])
            inDomain = bool(boDomains.get(boCode, set()) & visibleSet)
            # ---- L1：表级 ACL ------------------------------------------
            if fullAccess:
                l1Verdict = VERDICT_AUTHORIZED
                l1Evidence = (
                    "data_permission_service.resolveEffective：admin 旁路 ⇒ fullAccess=True"
                    if isAdmin
                    else "data_permission_service.resolveEffective：主体持 table_name IS NULL 全表授权"
                )
            elif sourceTable is None:
                l1Verdict = VERDICT_UNDECIDABLE_BINDING
                l1Evidence = (
                    f"business_object {boCode} 的 header_class 无 source_table"
                    "（header_class_id="
                    f"{bo['header_class_id']}）⇒ 表级 ACL 无对象可比对；"
                    "召回层按「无法判定不误杀」保留，执行层无表可校验"
                )
            elif sourceTable in tables:
                l1Verdict = VERDICT_AUTHORIZED
                l1Evidence = (
                    f"data_permission_service.resolveEffective：source_table="
                    f"{sourceTable} ∈ 有效授权表集（ds={primaryDs}）"
                )
            else:
                l1Verdict = VERDICT_DENIED
                l1Evidence = (
                    f"data_permission_service.resolveEffective：source_table="
                    f"{sourceTable} ∉ 有效授权表集（ds={primaryDs}）"
                    "⇒ 执行层 assertTablesAllowed 拒绝"
                )
            emit(
                subjectType=subjectType,
                subject=subjectCode,
                roleCodes=roleCodes,
                layer="L1",
                scopeType="business_object",
                scope=boCode,
                verdict=l1Verdict,
                evidence=l1Evidence,
                note=note,
            )
            # ---- L2：业务对象可见性 ------------------------------------
            if inDomain:
                l2Verdict = VERDICT_AUTHORIZED
                l2Evidence = (
                    "knowledge/permission.deriveEntityTypes：归属域 "
                    f"{sorted(boDomains.get(boCode, set()))} 可见"
                )
            else:
                l2Verdict = VERDICT_DENIED
                l2Evidence = (
                    "knowledge/permission.deriveEntityTypes：归属域 "
                    f"{sorted(boDomains.get(boCode, set()))} 不在可见域 {visibleDomains}"
                    " ⇒ 该业务对象被排除"
                )
            emit(
                subjectType=subjectType,
                subject=subjectCode,
                roleCodes=roleCodes,
                layer="L2",
                scopeType="business_object",
                scope=boCode,
                verdict=l2Verdict,
                evidence=l2Evidence,
                note=note,
            )

    # 1) 真实用户
    for user in data["users"]:
        userId = int(user["id"])
        roleIds = roleIdsByUser.get(userId, [])
        roleCodes = [roleCodeById[r] for r in roleIds if r in roleCodeById]
        isAdmin = "admin" in roleCodes
        sets = userSets.get(userId, {})
        perDs = sets.get("perDatasource", {}).get(primaryDs, {})
        subjectRows(
            "USER",
            str(user["username"]),
            isAdmin=isAdmin,
            departments=deptMap.get(userId, []),
            tables=perDs.get("tables", []),
            fullAccess=perDs.get("fullAccess", False),
            roleCodes=roleCodes,
            note=(
                "有 DB 身份；"
                f"restricted_access={bool(user['restricted_access'])}；"
                f"enabled={bool(user['enabled'])}；"
                f"组织={deptMap.get(userId, [])}；"
                f"ds={primaryDs} 授权来源={perDs.get('sources', [])}"
            ),
        )

    # 2) 真实角色（角色码层结论 = 该角色绑定用户的**并集**上界）
    roleUsers: dict[int, list[dict[str, Any]]] = {}
    for row in data["userRoles"]:
        roleUsers.setdefault(int(row["role_id"]), []).append(row)
    for role in data["roles"]:
        roleId = int(role["id"])
        code = str(role["code"])
        members = roleUsers.get(roleId, [])
        memberUsernames = [m["username"] for m in members]
        unionTables: set[str] = set()
        unionDepts: set[str] = set()
        isAdmin = code == "admin"
        fullAccess = False
        for member in members:
            unionDepts.update(deptMap.get(int(member["user_id"]), []))
            memberPerDs = (
                userSets.get(int(member["user_id"]), {})
                .get("perDatasource", {})
                .get(primaryDs, {})
            )
            unionTables.update(memberPerDs.get("tables", []))
            if memberPerDs.get("fullAccess"):
                isAdmin = True
                fullAccess = True
        subjectRows(
            "ROLE",
            code,
            isAdmin=isAdmin,
            departments=sorted(unionDepts),
            tables=sorted(unionTables),
            fullAccess=fullAccess,
            roleCodes=[code],
            note=(
                f"绑定用户 {len(members)} 个：{'|'.join(memberUsernames)}；"
                "本行取成员**并集上界**（角色码本身不决定域可见性，"
                "域可见性由 user.departments 决定 ⇒ 逐身份结论见 USER 行）"
            ),
        )

    # 3) 缺失业务角色码（库中不存在 ⇒ 全格无法判定）
    for code in REQUIRED_BUSINESS_ROLE_CODES:
        for ds in data["dataSources"]:
            emit(
                subjectType="REQUIRED_ROLE_MISSING",
                subject=code,
                roleCodes=code,
                layer="L0",
                scopeType="data_source",
                scope=f"{ds['id']}:{ds['name']}",
                verdict=VERDICT_UNDECIDABLE_ROLE,
                evidence=f"roles 表无 code='{code}' 的行 ⇒ 无可登录身份",
                note="D01 approval-checklist B3/B03-ROLE：待平台侧建角色",
            )
        for domain in domains:
            emit(
                subjectType="REQUIRED_ROLE_MISSING",
                subject=code,
                roleCodes=code,
                layer="L2",
                scopeType="data_domain",
                scope=domain["code"],
                verdict=VERDICT_UNDECIDABLE_ROLE,
                evidence=f"roles 表无 code='{code}' 的行 ⇒ 无可登录身份",
                note="D01 approval-checklist B3/B03-ROLE：待平台侧建角色",
            )
        for bo in businessObjects:
            for layer in ("L1", "L2"):
                emit(
                    subjectType="REQUIRED_ROLE_MISSING",
                    subject=code,
                    roleCodes=code,
                    layer=layer,
                    scopeType="business_object",
                    scope=bo["code"],
                    verdict=VERDICT_UNDECIDABLE_ROLE,
                    evidence=f"roles 表无 code='{code}' 的行 ⇒ 无可登录身份",
                    note="D01 approval-checklist B3/B03-ROLE：待平台侧建角色",
                )
    return rows


def buildClearanceMatrix(data: dict[str, Any]) -> list[dict[str, Any]]:
    """密级（L0/L1/L2/L3）授权矩阵 —— 覆盖 D01 ``B3/B03-L2`` 硬阻断。

    判定入口：``document_clearance.buildClearanceFilter``。规则（优先级递减）：

    1. ``admin`` 角色 OR ``compliance_officer`` 角色 OR ``l3_acl`` 有行 ⇒ 全密级
    2. ``restricted_access=True`` OR ``restricted_viewer`` 角色 ⇒ L0/L1/L2
    3. 默认 ⇒ L0/L1

    ⚠️ ``document_catalog.security_level`` 的 CHECK 约束只允许 ``L1/L2/L3``
    （**没有 L0**）⇒ clearance 列表里的 ``L0`` 实际是**死档位**，永远不命中
    任何文档行。本矩阵保留 ``L0`` 以对齐代码常量，同时标注该事实。
    """
    rows: list[dict[str, Any]] = []
    roleIdsByUser: dict[int, list[str]] = {}
    for row in data["userRoles"]:
        roleIdsByUser.setdefault(int(row["user_id"]), []).append(str(row["role_code"]))
    l3Users = {int(r["user_id"]) for r in data["l3Acl"]}
    docLevels = ["L0", "L1", "L2", "L3"]

    def clearanceFor(
        roleCodes: list[str],
        *,
        restrictedAccess: bool,
        inL3Acl: bool,
        dbUserId: int | None,
    ) -> tuple[list[str], str]:
        if dbUserId is None:
            return ["L0", "L1"], "anonymous（dbUserId=None）⇒ 最小权限"
        if "admin" in roleCodes:
            return docLevels, "admin 角色 ⇒ 全密级"
        if "compliance_officer" in roleCodes:
            return docLevels, "compliance_officer 角色 ⇒ 全密级"
        if inL3Acl:
            return docLevels, "l3_acl 白名单 ⇒ 全密级"
        if restrictedAccess:
            return ["L0", "L1", "L2"], "restricted_access=True ⇒ L0/L1/L2"
        if "restricted_viewer" in roleCodes:
            return ["L0", "L1", "L2"], "restricted_viewer 角色 ⇒ L0/L1/L2"
        return ["L0", "L1"], "默认 ⇒ L0/L1"

    def emitRows(
        subjectType: str,
        subject: str,
        roleCodes: list[str],
        levels: list[str],
        reason: str,
        note: str,
    ) -> None:
        for level in docLevels:
            if subjectType == "REQUIRED_ROLE_MISSING":
                verdict = VERDICT_UNDECIDABLE_ROLE
                evidence = (
                    f"document_clearance.buildClearanceFilter：{reason}"
                    f" ⇒ 密级 {level} 无法判定"
                )
            elif level in levels:
                verdict = VERDICT_AUTHORIZED
                evidence = f"document_clearance.buildClearanceFilter：{reason}"
            else:
                verdict = VERDICT_DENIED
                evidence = (
                    f"document_clearance.buildClearanceFilter：{reason}"
                    f" ⇒ 密级 {level} 不在 clearance 列表 {levels}"
                )
            rows.append(
                {
                    "subjectType": subjectType,
                    "subject": subject,
                    "roleCodes": "|".join(roleCodes),
                    "clearanceLevel": level,
                    "verdict": verdict,
                    "evidence": evidence,
                    "note": note,
                }
            )

    for user in data["users"]:
        userId = int(user["id"])
        roleCodes = roleIdsByUser.get(userId, [])
        levels, reason = clearanceFor(
            roleCodes,
            restrictedAccess=bool(user["restricted_access"]),
            inL3Acl=userId in l3Users,
            dbUserId=userId,
        )
        emitRows(
            "USER",
            str(user["username"]),
            roleCodes,
            levels,
            reason,
            (
                f"l3_acl 行={userId in l3Users}；"
                f"restricted_access={bool(user['restricted_access'])}；"
                f"l3_acl 总行数={len(data['l3Acl'])}"
            ),
        )
    for code in REQUIRED_BUSINESS_ROLE_CODES:
        emitRows(
            "REQUIRED_ROLE_MISSING",
            code,
            [code],
            [],
            f"roles 表无 code='{code}' 的行 ⇒ 无可登录身份 ⇒ 无 clearance",
            "D01 approval-checklist B3/B03-L2：待平台侧建角色 / 建白名单",
        )
    return rows


def buildDenominators(data: dict[str, Any]) -> dict[str, Any]:
    """检索分母对账：候选集 / 跨源过滤后集 / 授权过滤后集分别算。"""
    userSets = buildUserTableSets(data)
    primaryDs = PRIMARY_DATASOURCE_ID

    run = next((r for r in data["modelingRuns"] if int(r["id"]) == 1), None)
    scopeTables: list[str] = []
    if run and run["table_names"]:
        scopeTables = [str(t) for t in run["table_names"]]
    candTables: set[str] = set()
    candColumns: set[tuple[str, str]] = set()
    candidateRows = [c for c in data["candidates"] if int(c["run_id"]) == 1]
    for cand in candidateRows:
        for ref in cand["source_refs"] or []:
            tableName = ref.get("tableName")
            if not tableName:
                continue
            candTables.add(str(tableName).upper())
            columnName = ref.get("columnName")
            if columnName:
                candColumns.add((str(tableName).upper(), str(columnName).upper()))

    # 跨源过滤：schema_cache 的物理表清单（ds=1，3 行 ⇒ 228 / 3 / 1680 表）
    physicalTables: set[str] = set()
    for row in data["schemaCache"]:
        for entry in row["schema_data"] or []:
            if not isinstance(entry, dict):
                continue
            name = entry.get("table_name") or entry.get("tableName") or entry.get("name")
            normalized = _normalizeTable(name)
            if normalized:
                physicalTables.add(normalized)

    def perDsFor(userId: int) -> dict[str, Any]:
        return (
            userSets.get(userId, {})
            .get("perDatasource", {})
            .get(primaryDs, {"fullAccess": False, "tables": [], "sources": []})
        )

    def authorizedTables(
        tables: list[str], fullAccess: bool
    ) -> set[str]:
        if fullAccess:
            return set(physicalTables)
        return {t for t in tables if t in physicalTables}

    # 三个身份：admin（sunql）、普通（demo_procurement）、采购（CG004）
    identityIds = {
        "admin_sunql": 435,
        "user_demo_procurement": 36,
        "buyer_CG004": 923,
    }
    identityDetail: dict[str, Any] = {}
    for name, userId in identityIds.items():
        perDs = perDsFor(userId)
        allowed = authorizedTables(perDs.get("tables", []), perDs.get("fullAccess", False))
        granted = set(perDs.get("tables", []))
        identityDetail[name] = {
            "userId": userId,
            "fullAccess": perDs.get("fullAccess", False),
            "grantedTableCount": len(granted),
            "authorizedPhysicalTables": len(allowed),
            "grantSources": perDs.get("sources", []),
            # 授权了但 schema_cache 里查不到物理表 ⇒ 授权行与目录不一致
            "grantedButNotInSchemaCache": sorted(granted - physicalTables),
            "grantedButNotInSchemaCacheCount": len(granted - physicalTables),
        }

    # 候选集在授权过滤后的可见性
    def candidateVisible(
        allowed: set[str] | None,
    ) -> dict[str, Any]:
        if allowed is None:
            return {
                "tables": sorted(candTables),
                "tableCount": len(candTables),
                "columnCount": len(candColumns),
            }
        t = sorted(x for x in candTables if x in allowed)
        c = sorted(
            f"{tb}.{co}" for tb, co in candColumns if tb in allowed
        )
        return {"tables": t, "tableCount": len(t), "columnCount": len(c)}

    def effectiveAllowed(name: str) -> set[str] | None:
        perDs = perDsFor(identityIds[name])
        if perDs.get("fullAccess"):
            return None  # 全表 ⇒ 候选集不因表 ACL 收窄
        return authorizedTables(perDs.get("tables", []), False)

    # 召回候选集：live ontology_class → 跨源过滤 → 表 ACL 过滤
    liveClasses = data["liveClasses"]

    def recallChain(allowed: set[str] | None) -> dict[str, Any]:
        crossSourceKept = 0
        crossSourceDropped = 0
        undetermined = 0
        aclKept = 0
        aclDropped = 0
        for cls in liveClasses:
            normalized = _normalizeTable(cls["source_table"])
            if normalized is None:
                undetermined += 1
                crossSourceKept += 1
                aclKept += 1
                continue
            if normalized not in physicalTables:
                crossSourceDropped += 1
                continue
            crossSourceKept += 1
            if allowed is None or normalized in allowed:
                aclKept += 1
            else:
                aclDropped += 1
        return {
            "liveOntologyClasses": len(liveClasses),
            "afterDatasourceFilter": {
                "kept": crossSourceKept,
                "dropped": crossSourceDropped,
                "undeterminedKept": undetermined,
            },
            "afterTableAclFilter": {"kept": aclKept, "dropped": aclDropped},
        }

    snapshot = next((s for s in data["snapshots"] if int(s["id"]) == 7), None)

    return {
        "primaryDatasourceId": primaryDs,
        "candidateSet": {
            "runId": 1,
            "runScopeTableCount": len(scopeTables),
            "runScopeTables": scopeTables,
            "candidateCount": len(candidateRows),
            "candidateRefTableCount": len(candTables),
            "candidateRefTables": sorted(candTables),
            "candidateRefColumnCount": len(candColumns),
            "candidateRefColumns": sorted(f"{t}.{c}" for t, c in candColumns),
            "note": (
                "候选集 = modeling_run#1 的 16 条候选的 source_refs 去重；"
                "**候选集 ≠ 授权集**：前者是建模产出，后者是授权事实"
            ),
        },
        "snapshot7": {
            "id": 7,
            "table_count": snapshot["table_count"] if snapshot else None,
            "column_count": snapshot["column_count"] if snapshot else None,
            "captured_at": str(snapshot["captured_at"]) if snapshot else None,
            "schema_hash": snapshot["schema_hash"] if snapshot else None,
            "note": (
                "快照物理规模（228 表 / 10187 列）≠ D01 口径的「20 表 / 848 列」"
                "（后者是 run#1 scope 与快照的交集）；两者都**不是**"
                "「授权后可见集」"
            ),
        },
        "physicalTableUniverse": {
            "datasourceId": primaryDs,
            "schemaCacheRows": len(data["schemaCache"]),
            "physicalTableCount": len(physicalTables),
            "note": (
                "schema_cache（ds=1，3 行）物理表清单并集；"
                "跨源过滤（applyDatasourceRecallFilter）的判定依据"
            ),
        },
        "identities": identityDetail,
        "candidateVisibilityByIdentity": {
            name: candidateVisible(effectiveAllowed(name)) for name in identityIds
        },
        "recallChainByIdentity": {
            name: recallChain(effectiveAllowed(name)) for name in identityIds
        },
        "emptyAfterFilter": {
            name: (
                len(candTables) > 0
                and candidateVisible(effectiveAllowed(name))["tableCount"] == 0
            )
            for name in identityIds
        },
        "denominatorConclusion": (
            "检索分母有三套口径，**不可混用**：①候选集（16 候选 / 10 表 / 9 列）"
            "②建模 scope（20 表）与授权快照交集（20 表 / 848 列）"
            "③授权后可见集（随身份变化：admin 10 表 / 普通 7 表 / CG004 7 表）。"
            "凡以「候选集」或「快照规模」当分母的覆盖率读数，都不是"
            "「授权后可见覆盖率」。"
        ),
    }


def buildO14(data: dict[str, Any]) -> dict[str, Any]:
    """O-14 分粒度复核：只给同粒度覆盖读数 + 表级重叠数（不跨粒度相减）。"""
    run = next((r for r in data["modelingRuns"] if int(r["id"]) == 1), None)
    scopeTables = [str(t).upper() for t in (run["table_names"] or [])] if run else []
    candTables: set[str] = set()
    for cand in data["candidates"]:
        if int(cand["run_id"]) != 1:
            continue
        for ref in cand["source_refs"] or []:
            if ref.get("tableName"):
                candTables.add(str(ref["tableName"]).upper())
    truthTables = ["T_PO", "T_PO_ITEM", "T_SUPPLIER"]
    overlap = sorted(set(truthTables) & set(scopeTables))
    scopeSet = set(scopeTables)
    covered = sorted(candTables & scopeSet)
    uncovered = sorted(scopeSet - candTables)
    return {
        "truthDomain": "采购三表夹具域（T_PO / T_PO_ITEM / T_SUPPLIER）",
        "snapshotDomain": "DW/ADS/DIM（共享元库 source_id=1 快照 #7 ∩ run#1 scope）",
        "truthTables": truthTables,
        "scopeTableCount": len(scopeTables),
        "tableOverlapWithTruth": overlap,
        "verdict": (
            "真值域与授权快照域表级重叠 = "
            f"{len(overlap)} ⇒ 两个宇宙，**不可相减**"
        ),
        "sameGranularityCoverage": {
            "basis": "候选 vs 建模 scope（同粒度同域，唯一可作覆盖率的比较）",
            "candidateRefTables": len(candTables),
            "scopeTablesCovered": len(covered),
            "scopeTablesCoveredList": covered,
            "scopeTablesNotCovered": len(uncovered),
            "scopeTablesNotCoveredList": uncovered,
        },
        "forbidden": "禁止把「11 条真值」与「868 项快照」相减得出漏报率",
        "carriedOverFrom": (
            "Harness/changes/2026-12-31-q4-d01-authorization-continuation/"
            "deliverables/handoff-b03-authz-and-o14.md §3"
        ),
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description="Q4-B03 只读对账")
    parser.add_argument("--out-dir", required=True)
    args = parser.parse_args()
    outDir = Path(args.out_dir).resolve()

    sharedUrl = _guard(os.environ.get("B03_SHARED_PG_URL", ""))
    data = await collect(sharedUrl)

    matrix = buildMatrix(data)
    clearance = buildClearanceMatrix(data)
    denominators = buildDenominators(data)
    o14 = buildO14(data)

    matrixHeader = [
        "subjectType",
        "subject",
        "roleCodes",
        "layer",
        "scopeType",
        "scope",
        "verdict",
        "evidence",
        "note",
    ]
    _writeCsv(outDir / "authorization-matrix.csv", matrix, matrixHeader)

    clearanceHeader = [
        "subjectType",
        "subject",
        "roleCodes",
        "clearanceLevel",
        "verdict",
        "evidence",
        "note",
    ]
    _writeCsv(outDir / "clearance-matrix.csv", clearance, clearanceHeader)

    rolesCsv = [
        {
            "roleId": r["id"],
            "roleCode": r["code"],
            "roleName": r["name"],
            "boundUserCount": len(
                [x for x in data["userRoles"] if int(x["role_id"]) == int(r["id"])]
            ),
            "boundUsers": "|".join(
                sorted(
                    x["username"]
                    for x in data["userRoles"]
                    if int(x["role_id"]) == int(r["id"])
                )
            ),
            "exists": "YES",
        }
        for r in data["roles"]
    ]
    for code in REQUIRED_BUSINESS_ROLE_CODES:
        rolesCsv.append(
            {
                "roleId": "",
                "roleCode": code,
                "roleName": "",
                "boundUserCount": 0,
                "boundUsers": "",
                "exists": "NO（缺角色码）",
            }
        )
    _writeCsv(
        outDir / "real-roles.csv",
        rolesCsv,
        ["roleId", "roleCode", "roleName", "boundUserCount", "boundUsers", "exists"],
    )

    verdictCounts: dict[str, int] = {}
    for row in matrix:
        key = f"{row['layer']}|{row['verdict']}"
        verdictCounts[key] = verdictCounts.get(key, 0) + 1

    clearanceCounts: dict[str, int] = {}
    for row in clearance:
        key = f"{row['clearanceLevel']}|{row['verdict']}"
        clearanceCounts[key] = clearanceCounts.get(key, 0) + 1

    snapshot = {
        "generatedBy": "q4b03_reconcile.py",
        "sharedPg": f"loopback:{SHARED_PORT}/{SHARED_DB}（只读 SELECT）",
        "roles": data["roles"],
        "roleCount": len(data["roles"]),
        "users": data["users"],
        "userCount": len(data["users"]),
        "userRoles": data["userRoles"],
        "userOrgs": data["userOrgs"],
        "usersWithoutRole": sorted(
            {u["username"] for u in data["users"]}
            - {x["username"] for x in data["userRoles"]}
        ),
        "l3AclRows": len(data["l3Acl"]),
        "dataSources": data["dataSources"],
        "grants": data["grants"],
        "assetGrantRows": data["assetGrants"][0]["n"],
        "assetClaimRows": data["assetClaims"][0]["n"],
        "domains": data["domains"],
        "businessObjects": data["businessObjects"],
        "boDomains": data["boDomains"],
        "businessObjectReleasePublicationRows": data["publication"][0]["n"],
        "semanticReleases": data["releases"],
        "semanticReleaseActiveCount": len(
            [r for r in data["releases"] if r["status"] == "ACTIVE"]
        ),
        "semanticReleaseHasApproverColumn": False,
        "approvalTaskGroups": data["approvalTasks"],
        "businessRuleSetRows": data["ruleSets"][0]["n"],
        "policyVersion": data["policyVersion"],
        "modelingRuns": data["modelingRuns"],
        "candidateEventRows": data["candidateEvents"][0]["n"],
        "snapshots": data["snapshots"],
        "matrixVerdictCounts": verdictCounts,
        "matrixRowCount": len(matrix),
        "clearanceVerdictCounts": clearanceCounts,
        "clearanceRowCount": len(clearance),
        "denominators": denominators,
        "o14": o14,
        "credentialPolicy": "本快照不含任何口令 / token / api_key / secret 字段",
    }
    outDir.mkdir(parents=True, exist_ok=True)
    (outDir / "authz-snapshot.json").write_text(
        json.dumps(snapshot, ensure_ascii=False, indent=2, default=_jsonDefault),
        encoding="utf-8",
    )
    (outDir / "retrieval-denominator.json").write_text(
        json.dumps(denominators, ensure_ascii=False, indent=2, default=_jsonDefault),
        encoding="utf-8",
    )
    (outDir / "o14-granularity-recheck.json").write_text(
        json.dumps(o14, ensure_ascii=False, indent=2, default=_jsonDefault),
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "matrixRows": len(matrix),
                "verdictCounts": verdictCounts,
                "candidateVisibility": {
                    k: v["tableCount"]
                    for k, v in denominators["candidateVisibilityByIdentity"].items()
                },
                "recallChain": {
                    k: v["afterTableAclFilter"]
                    for k, v in denominators["recallChainByIdentity"].items()
                },
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
