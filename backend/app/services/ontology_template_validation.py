"""ONT-09 / ONT-07 共享的版本化模板校验器（语义校验 + 最终构建）。

字段级校验在 ``ontology_template_rules``，JSON 解析在 ``ontology_template_json``，
Excel 解析在 ``ontology_template_excel``；本模块负责：
- 元数据版本校验（schemaVersion 未知/缺失）；
- 稳定编码去重（类 / 属性 / join / relation）；
- 依赖引用校验与循环继承检测（含与既有本体父类边拼接）；
- 父子乱序解析（拓扑排序，父类先于子类）；
- 产出 ParsedTemplate（含问题项、实体定位与父先序）。

错误结构供 ONT-07 画布校验与 ONT-08 批量采纳直接复用。
"""

from __future__ import annotations

from typing import Any

from app.schemas.ontology_template import (
    OntologyTemplate,
    TemplateClass,
    TemplateIssue,
    TemplateJoin,
    TemplateProperty,
    TemplateRelation,
)
from app.services.ontology_template_common import (
    SUPPORTED_TEMPLATE_VERSIONS,
    TEMPLATE_SCHEMA_VERSION,
    ParsedTemplate,
    RawTemplate,
    SourceLocation,
    makeIssue,
)
from app.services.ontology_template_rules import (
    _validateClassData,
    _validateJoinData,
    _validatePropertyData,
    _validateRelationData,
)

# ---------------------------------------------------------------------------
# 语义校验：去重 / 引用 / 循环继承 / 拓扑序
# ---------------------------------------------------------------------------

_DUP_FIX = "编码在同一模板内必须唯一：删除重复行或改为不同编码"


def _dedupe(
    items: list[tuple[dict[str, Any], SourceLocation]],
    keyFn,
    label: str,
    issues: list[TemplateIssue],
    file: str,
    locFieldKey: str,
) -> list[tuple[dict[str, Any], SourceLocation]]:
    seen: dict[tuple, SourceLocation] = {}
    kept: list[tuple[dict[str, Any], SourceLocation]] = []
    for data, loc in items:
        key = keyFn(data)
        firstLoc = seen.get(key)
        if firstLoc is not None:
            firstDesc = (
                f"第 {firstLoc.row} 行" if firstLoc.row is not None
                else f"{firstLoc.path}"
            )
            issues.append(
                makeIssue(
                    "DUPLICATE_CODE",
                    f"{label}编码 {key} 重复（首次出现于 {firstDesc}）",
                    loc=loc, file=file, field=locFieldKey, value=key,
                    fixHint=_DUP_FIX,
                )
            )
            continue
        seen[key] = loc
        kept.append((data, loc))
    return kept


def _findCycles(parentOf: dict[str, str | None]) -> list[list[str]]:
    """在父类边表上找环；每个环只保留一次（按最小节点旋转归一）。"""
    canonical: dict[tuple[str, ...], list[str]] = {}
    for start in sorted(parentOf):
        path: list[str] = []
        index: dict[str, int] = {}
        current: str | None = start
        while current is not None and current in parentOf:
            if current in index:
                cycle = path[index[current]:]
                pivot = cycle.index(min(cycle))
                rotated = tuple(cycle[pivot:] + cycle[:pivot])
                canonical.setdefault(rotated, list(rotated))
                break
            index[current] = len(path)
            path.append(current)
            current = parentOf.get(current)
    return sorted(canonical.values())


def _topoOrder(classCodes: list[str], parentOf: dict[str, str | None]) -> list[str]:
    """父先子后拓扑排序（父在模板外则不约束顺序）；有环时环内按原序追加。"""
    codeSet = set(classCodes)
    orderIndex = {code: i for i, code in enumerate(classCodes)}
    indegree = {code: 0 for code in classCodes}
    children: dict[str, list[str]] = {}
    for code in classCodes:
        parent = parentOf.get(code)
        if parent and parent in codeSet:
            children.setdefault(parent, []).append(code)
            indegree[code] += 1
    ready = sorted(
        (code for code, deg in indegree.items() if deg == 0),
        key=lambda c: orderIndex[c],
    )
    ordered: list[str] = []
    while ready:
        current = ready.pop(0)
        ordered.append(current)
        for child in children.get(current, []):
            indegree[child] -= 1
            if indegree[child] == 0:
                ready.append(child)
                ready.sort(key=lambda c: orderIndex[c])
    for code in classCodes:  # 环内节点按原序补在末尾（已有 CYCLIC_INHERITANCE 错误）
        if code not in ordered:
            ordered.append(code)
    return ordered


def finalizeTemplate(
    raw: RawTemplate,
    *,
    file_name: str | None = None,
    existing_class_names: set[str] | None = None,
    existing_parent_by_code: dict[str, str | None] | None = None,
) -> ParsedTemplate:
    """把规范化前的 RawTemplate 校验为 ParsedTemplate（含 issues 与定位）。"""
    issues: list[TemplateIssue] = list(raw.issues)
    meta = raw.meta
    metaLocs = raw.meta_locs

    schemaVersion = meta.get("schemaVersion")
    if not schemaVersion:
        issues.append(
            makeIssue(
                "MISSING_REQUIRED_FIELD", "模板缺少 schemaVersion",
                loc=metaLocs.get("schemaVersion"), file=file_name,
                field="schemaVersion",
                fixHint=f"填写受支持版本：{TEMPLATE_SCHEMA_VERSION}",
            )
        )
    elif schemaVersion not in SUPPORTED_TEMPLATE_VERSIONS:
        issues.append(
            makeIssue(
                "UNKNOWN_VERSION", f"不支持的模板版本 {schemaVersion!r}",
                loc=metaLocs.get("schemaVersion"), file=file_name,
                field="schemaVersion", value=schemaVersion,
                fixHint="受支持版本：" + " / ".join(sorted(SUPPORTED_TEMPLATE_VERSIONS)),
            )
        )
    for key in ("templateCode", "templateVersion"):
        if not meta.get(key):
            issues.append(
                makeIssue(
                    "MISSING_REQUIRED_FIELD", f"模板缺少 {key}",
                    loc=metaLocs.get(key), file=file_name, field=key,
                    fixHint=f"在模板元数据中填写 {key}",
                )
            )

    if not schemaVersion or schemaVersion not in SUPPORTED_TEMPLATE_VERSIONS:
        return ParsedTemplate(
            None, issues, meta, [], [], [], [], [],
        )

    # 1) 字段级校验 + 构造模型数据
    classPairs: list[tuple[dict[str, Any], SourceLocation]] = []
    for entity in raw.classes:
        normalized = _validateClassData(entity.data, entity.loc, issues, file_name or "")
        if normalized is not None:
            classPairs.append((normalized, entity.loc))
    propertyPairs: list[tuple[dict[str, Any], SourceLocation]] = []
    for entity in raw.properties:
        normalized = _validatePropertyData(entity.data, entity.loc, issues, file_name or "")
        if normalized is not None:
            propertyPairs.append((normalized, entity.loc))
    joinPairs: list[tuple[dict[str, Any], SourceLocation]] = []
    for entity in raw.joins:
        normalized = _validateJoinData(entity.data, entity.loc, issues, file_name or "")
        if normalized is not None:
            joinPairs.append((normalized, entity.loc))
    relationPairs: list[tuple[dict[str, Any], SourceLocation]] = []
    for entity in raw.relations:
        normalized = _validateRelationData(entity.data, entity.loc, issues, file_name or "")
        if normalized is not None:
            relationPairs.append((normalized, entity.loc))

    # 2) 稳定编码去重
    classPairs = _dedupe(classPairs, lambda d: d["code"], "类", issues, file_name or "", "code")
    propertyPairs = _dedupe(
        propertyPairs, lambda d: (d["classCode"], d["code"]), "属性",
        issues, file_name or "", "code",
    )
    joinPairs = _dedupe(
        joinPairs,
        lambda d: (
            d["sourceClassCode"], tuple(d["sourceColumns"]),
            d["targetClassCode"], tuple(d["targetColumns"]),
        ),
        "join", issues, file_name or "", "sourceColumns",
    )
    relationPairs = _dedupe(
        relationPairs,
        lambda d: (d["sourceClassCode"], d["targetClassCode"], d["relationType"]),
        "语义关系", issues, file_name or "", "relationType",
    )

    # 3) 引用校验
    known = {d["code"] for d, _ in classPairs}
    if existing_class_names:
        known |= set(existing_class_names)
    templateClassCodes = {d["code"] for d, _ in classPairs}
    declaredColumns: dict[str, set[str]] = {}
    for d, _ in propertyPairs:
        declaredColumns.setdefault(d["classCode"], set()).add(
            (d.get("sourceColumn") or d["code"])
        )

    for d, loc in classPairs:
        parentCode = d.get("parentCode")
        if parentCode and parentCode not in known:
            issues.append(
                makeIssue(
                    "MISSING_REFERENCE",
                    f"类 {d['code']} 的父类 {parentCode} 不存在；"
                    "依赖原因：parentCode 必须指向模板内或既有本体中的类",
                    loc=loc, file=file_name, field="parentCode", value=parentCode,
                    fixHint="补充父类定义，或把 parentCode 改为已存在的类编码",
                )
            )
    for d, loc in propertyPairs:
        if d["classCode"] not in known:
            issues.append(
                makeIssue(
                    "MISSING_REFERENCE",
                    f"属性 {d['classCode']}.{d['code']} 所属类 {d['classCode']} 不存在；"
                    "依赖原因：属性必须挂在模板内或既有本体已定义的类下",
                    loc=loc, file=file_name, field="classCode", value=d["classCode"],
                    fixHint="补充该类定义，或修正 classCode",
                )
            )
        refCode = d.get("refClassCode")
        if refCode and refCode not in known:
            issues.append(
                makeIssue(
                    "MISSING_REFERENCE",
                    f"属性 {d['classCode']}.{d['code']} 引用的类 {refCode} 不存在；"
                    "依赖原因：refClassCode 必须是已定义的类",
                    loc=loc, file=file_name, field="refClassCode", value=refCode,
                    fixHint="补充被引用类定义，或修正 refClassCode",
                )
            )
    for d, loc in joinPairs:
        for fieldName, codeKey, colsKey in (
            ("sourceClassCode", "sourceClassCode", "sourceColumns"),
            ("targetClassCode", "targetClassCode", "targetColumns"),
        ):
            endpoint = d[codeKey]
            if endpoint not in known:
                issues.append(
                    makeIssue(
                        "MISSING_REFERENCE",
                        f"join 端点类 {endpoint} 不存在；"
                        "依赖原因：join 两端必须是模板内或既有本体的类",
                        loc=loc, file=file_name, field=fieldName, value=endpoint,
                        fixHint="补充端点类定义，或修正类编码",
                    )
                )
                continue
            if endpoint in templateClassCodes:
                declared = declaredColumns.get(endpoint, set())
                for col in d[colsKey]:
                    if declared and col not in declared:
                        issues.append(
                            makeIssue(
                                "WARN_JOIN_COLUMN_UNDECLARED",
                                f"join 列 {endpoint}.{col} 未在模板属性中声明",
                                loc=loc, file=file_name, field=colsKey, value=col,
                                severity="warning",
                                fixHint="确认物理列存在，或在该类的属性中补该列映射",
                            )
                        )
    for d, loc in relationPairs:
        for fieldName, endpoint in (
            ("sourceClassCode", d["sourceClassCode"]),
            ("targetClassCode", d["targetClassCode"]),
        ):
            if endpoint not in known:
                issues.append(
                    makeIssue(
                        "MISSING_REFERENCE",
                        f"语义关系端点类 {endpoint} 不存在；"
                        "依赖原因：relation 两端必须是模板内或既有本体的类",
                        loc=loc, file=file_name, field=fieldName, value=endpoint,
                        fixHint="补充端点类定义，或修正类编码",
                    )
                )

    # 4) 循环继承（模板 parentCode 与既有父类边拼接后检测）
    parentOf: dict[str, str | None] = dict(existing_parent_by_code or {})
    for d, _ in classPairs:
        code = d["code"]
        if d.get("parentCode") is not None:
            parentOf[code] = d["parentCode"]
        elif code not in parentOf:
            parentOf[code] = None
    classLocByCode = {d["code"]: loc for d, loc in classPairs}
    for cycle in _findCycles(parentOf):
        templateNodes = [c for c in cycle if c in templateClassCodes]
        if not templateNodes:
            continue
        anchor = templateNodes[0]
        chain = " → ".join(cycle + [cycle[0]])
        issues.append(
            makeIssue(
                "CYCLIC_INHERITANCE", f"循环继承：{chain}",
                loc=classLocByCode.get(anchor), file=file_name,
                field="parentCode", value=anchor,
                fixHint="打破循环：把环中某个类的父类 parentCode 置空作为根",
            )
        )

    # 5) 拓扑序（父先子后）
    resolvedOrder = _topoOrder([d["code"] for d, _ in classPairs], parentOf)

    # 6) 构造 Pydantic 模型（字段校验已通过；防御性捕获兜底）
    def _build(models, pairs, label):
        built = []
        locs = []
        for d, loc in pairs:
            try:
                built.append(models(**d))
                locs.append(loc)
            except Exception as exc:  # noqa: BLE001 - 兜底转行级问题
                issues.append(
                    makeIssue(
                        "INVALID_FIELD", f"{label}字段非法：{exc}",
                        loc=loc, file=file_name,
                        fixHint="按字段说明修正该行/项",
                    )
                )
        return built, locs

    classes, classLocs = _build(TemplateClass, classPairs, "类")
    properties, propertyLocs = _build(TemplateProperty, propertyPairs, "属性")
    joins, joinLocs = _build(TemplateJoin, joinPairs, "join")
    relations, relationLocs = _build(TemplateRelation, relationPairs, "语义关系")

    template = OntologyTemplate(
        schemaVersion=meta.get("schemaVersion") or TEMPLATE_SCHEMA_VERSION,
        templateCode=meta.get("templateCode") or "",
        templateName=meta.get("templateName"),
        templateVersion=meta.get("templateVersion") or "",
        description=meta.get("description"),
        classes=classes,
        properties=properties,
        joins=joins,
        relations=relations,
    )
    return ParsedTemplate(
        template=template,
        issues=issues,
        meta=meta,
        class_locs=classLocs,
        property_locs=propertyLocs,
        join_locs=joinLocs,
        relation_locs=relationLocs,
        resolved_order=resolvedOrder,
    )
