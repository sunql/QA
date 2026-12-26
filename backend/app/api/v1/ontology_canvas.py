"""ONT-07 · 本体画布 API（多视图统一对象标识 + 只读画布 + 草稿编辑入口）。

路由（挂载前缀 ``/api/v1``）
--------------------------
- GET  /ontology/canvas                  画布图（节点 / 边 / 分组）
- GET  /ontology/canvas/list             列表视图（与画布同一对象键）
- GET  /ontology/canvas/cards            卡片视图（按类型 / 责任部门 / 责任人）
- GET  /ontology/canvas/tree             层级树视图
- GET  /ontology/canvas/classes/{code}   节点详情（属性 / 物理映射 / 关联知识）
- POST /ontology/canvas/validate         写前校验 + 影响预览（**零写入**）
- POST /ontology/canvas/drafts           编辑提交 → **INT-02 草稿**（admin）

权限口径
--------
- **读**（画布 / 列表 / 卡片 / 树 / 详情 / 校验预览）：**所有登录用户**。
  ⚠️ 业务对象节点按 P0-01 目录范围收窄 ⇒ 受限对象**连节点带绑定边一起消失**。
- **写**（编辑提交）：**admin**（与 #286 收口后的 ontology 写面同一档）。
  ⚠️ 写入**只落 INT-02 草稿**（``knowledge_drafts``）⇒ 生效版在发布前**不变**。

⚠️ **不新造写路径**：草稿写入调用 INT-02 的
``draftChangeService.openDraft``（单一写入口）；本体生效表**不经本模块直写**。
"""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.exceptions import ConflictError
from app.schemas.ontology_canvas import (
    CanvasCardRead,
    CanvasDraftRead,
    CanvasDraftRequest,
    CanvasGraphRead,
    CanvasListRead,
    CanvasNodeDetailRead,
    CanvasTreeRead,
    CanvasValidateRequest,
    CanvasValidationRead,
)
from app.services.knowledge.draft_change_service import (
    DraftItemInput,
    draftChangeService,
)
from app.services.ontology_canvas_edit_service import (
    EDIT_KIND_CREATE_RELATION,
    EDIT_KIND_SET_PARENT,
    EDIT_KIND_SET_PROPERTY_REF,
    CanvasEdit,
    OntologyCanvasEditService,
)
from app.services.ontology_canvas_service import (
    GROUP_DIMENSIONS,
    OntologyCanvasService,
)

router = APIRouter(
    prefix="/ontology/canvas",
    tags=["ontology-canvas"],
    dependencies=[Depends(getCurrentUser)],
)

_canvasService = OntologyCanvasService()
_editService = OntologyCanvasEditService()

#: 画布编辑提交时**草稿层未启用**的错误码（INT-02 开关关闭 ⇒ 不接受写入）。
_DRAFT_DISABLED_CODE = "ONT07_DRAFT_DISABLED"
_MSG_DRAFT_DISABLED = (
    "草稿层未启用（ENABLE_KNOWLEDGE_DRAFT 关闭）：画布编辑暂不接受写入"
)


def _toEdits(payload: CanvasValidateRequest | CanvasDraftRequest) -> list[CanvasEdit]:
    """请求体 ⇒ 服务层编辑项。

    ⚠️ **方向语义**（逐编辑种类，与 ``CanvasEditCreate`` 的 docstring 同口径）：

    - ``SET_PARENT``：``sourceCode`` = **被改父类关系的子类**（该生效行），
      ``targetCode`` = **新的父类**；
    - ``SET_PROPERTY_REF``：``sourceCode`` = 属性所属类，``targetCode`` =
      新的被引用类；
    - ``CREATE_RELATION``：``sourceCode`` = 语义关系**起点类**，
      ``targetCode`` = **终点类**，``relationType`` = 语义关系类型；
    - ``DELETE_RELATION``：同上三元组（撤销一条既有语义连线的草稿编辑）。
    """
    return [
        CanvasEdit(
            kind=edit.kind,
            sourceCode=edit.source_code,
            targetCode=edit.target_code,
            propertyCode=edit.property_code,
            relationType=edit.relation_type,
            baseDigest=edit.base_digest,
        )
        for edit in payload.edits
    ]


@router.get("", response_model=CanvasGraphRead)
async def getOntologyCanvas(
    dimension: str = Query(
        "type",
        description="分组维度：type / department / user",
    ),
    query: str | None = Query(default=None, description="搜索串（编码 / 别名 / 源表）"),
    onlyPending: bool = Query(default=False, description="只留待维护节点"),
    includeObjects: bool = Query(default=True, description="是否带业务对象节点"),
    focus: str | None = Query(
        default=None,
        max_length=200,
        description="局部展开的聚焦对象（统一对象键或类编码）",
    ),
    depth: int = Query(
        default=1, ge=0, le=3, description="局部展开跳数（0 = 只返回焦点）"
    ),
    session: AsyncSession = Depends(getDb),
    actor: CurrentUser = Depends(getCurrentUser),
) -> CanvasGraphRead:
    """画布图（**只读**）：节点 / 边 / 分组 + 规模（支持按对象局部展开）。"""
    if dimension not in GROUP_DIMENSIONS:
        raise ConflictError(f"未知分组维度: {dimension!r}")
    try:
        graph = await _canvasService.loadGraph(
            session,
            actor,
            dimension=dimension,
            onlyPending=onlyPending,
            query=query,
            includeObjects=includeObjects,
            focus=focus,
            depth=depth,
        )
    except ValueError as exc:
        raise ConflictError(str(exc)) from exc
    return CanvasGraphRead(
        dimension=graph.dimension,
        nodes=[_nodeRead(node) for node in graph.nodes],
        edges=[_edgeRead(edge) for edge in graph.edges],
        groups=[
            {
                "kind": group.kind,
                "key": group.key,
                "label": group.label,
                "count": group.count,
                "nodeKeys": list(group.nodeKeys),
            }
            for group in graph.groups
        ],
        node_count=graph.nodeCount,
        edge_count=graph.edgeCount,
        total_node_count=graph.totalNodeCount,
        total_edge_count=graph.totalEdgeCount,
    )


@router.get("/list", response_model=CanvasListRead)
async def getOntologyCanvasList(
    query: str | None = Query(default=None, description="搜索串"),
    includeObjects: bool = Query(default=True, description="是否带业务对象节点"),
    session: AsyncSession = Depends(getDb),
    actor: CurrentUser = Depends(getCurrentUser),
) -> CanvasListRead:
    """列表视图（与画布**同一对象键** ⇒ 跨视图选中同一对象）。"""
    nodes, total, pending = await _canvasService.loadList(
        session, actor, query=query, includeObjects=includeObjects
    )
    return CanvasListRead(
        nodes=[_nodeRead(node) for node in nodes],
        total=total,
        pending_count=pending,
    )


@router.get("/cards", response_model=CanvasCardRead)
async def getOntologyCanvasCards(
    dimension: str = Query(
        "type", description="分组维度：type / department / user"
    ),
    session: AsyncSession = Depends(getDb),
    actor: CurrentUser = Depends(getCurrentUser),
) -> CanvasCardRead:
    """卡片视图（分组键与本体卡片视图**同一处**算出）。"""
    if dimension not in GROUP_DIMENSIONS:
        raise ConflictError(f"未知分组维度: {dimension!r}")
    groups, total, pending = await _canvasService.loadCards(
        session, actor, dimension=dimension
    )
    return CanvasCardRead(
        dimension=dimension,
        groups=[
            {
                "kind": group.kind,
                "key": group.key,
                "label": group.label,
                "count": group.count,
                "nodeKeys": list(group.nodeKeys),
            }
            for group in groups
        ],
        total=total,
        pending_count=pending,
    )


@router.get("/tree", response_model=CanvasTreeRead)
async def getOntologyCanvasTree(
    session: AsyncSession = Depends(getDb),
    actor: CurrentUser = Depends(getCurrentUser),
) -> CanvasTreeRead:
    """层级树视图（本体类父子链；键与画布**同一个**）。"""
    roots, total = await _canvasService.loadTree(session, actor)
    return CanvasTreeRead(
        roots=[_treeRead(node) for node in roots],
        total=total,
    )


@router.get("/classes/{code}", response_model=CanvasNodeDetailRead)
async def getOntologyCanvasClassDetail(
    code: str,
    validityAt: datetime | None = Query(
        default=None,
        description=(
            "业务时点（ISO8601；未带时区按业务时区 Asia/Shanghai 解释）。"
            "给出 ⇒ 关联知识按同一有效期口径收窄，并回显 validityAt"
        ),
    ),
    session: AsyncSession = Depends(getDb),
    actor: CurrentUser = Depends(getCurrentUser),
) -> CanvasNodeDetailRead:
    """节点详情（属性 / 物理映射 / 关联知识 + 基线摘要；可选业务时点）。"""
    detail = await _canvasService.loadNodeDetail(
        session, actor, code, validityAt=validityAt
    )
    if detail is None:
        raise ConflictError(f"本体类不存在或已删除: {code}")
    return CanvasNodeDetailRead(
        object_key=detail.objectKey,
        code=detail.code,
        alias=detail.alias,
        source_table=detail.sourceTable,
        object_type=detail.objectType,
        parent_code=detail.parentCode,
        base_digest=detail.baseDigest,
        validity_at=detail.validityAt,
        properties=list(detail.properties),
        joins=list(detail.joins),
        knowledge=list(detail.knowledge),
    )


@router.post("/validate", response_model=CanvasValidationRead)
async def validateOntologyCanvasEdits(
    payload: CanvasValidateRequest,
    session: AsyncSession = Depends(getDb),
    actor: CurrentUser = Depends(getCurrentUser),
) -> CanvasValidationRead:
    """写前校验 + 影响预览（**零写入**）。

    ⚠️ 问题码与 ONT-09 模板预检**同码**（继承环 / 缺失引用 / 重复编码 /
    过期修订）⇒ 前端两处一套提示文案。
    """
    validation = await _editService.validateEdits(
        session, actor, _toEdits(payload)
    )
    affectedEdges = await _editService.affectedEdgeKeys(
        session, actor, validation.affectedClassCodes
    )
    return CanvasValidationRead(
        ok=validation.ok,
        issues=[
            {
                "code": issue.code,
                "message": issue.message,
                "severity": issue.severity,
                "field": issue.field,
                "fix_hint": issue.fixHint,
            }
            for issue in validation.issues
        ],
        affected_class_codes=list(validation.affectedClassCodes),
        affected_edge_keys=affectedEdges,
    )


@router.post("/drafts", response_model=CanvasDraftRead, status_code=201)
async def submitOntologyCanvasEdits(
    payload: CanvasDraftRequest,
    session: AsyncSession = Depends(getDb),
    actor: CurrentUser = Depends(requireAdmin),
) -> CanvasDraftRead:
    """编辑提交 → **INT-02 草稿**（生效版**不变**）。

    ``CREATE_RELATION`` / ``DELETE_RELATION`` 走 C1 的 ``SEMANTIC_RELATION``
    草稿类型（契约见 ``Harness/changes/2026-12-27-v152-int-02/draft-contract.json``）。
    """
    from app.config import getSettings

    if not getSettings().enableKnowledgeDraft:
        raise ConflictError(
            f"{_DRAFT_DISABLED_CODE}:{_MSG_DRAFT_DISABLED}",
            details={"code": _DRAFT_DISABLED_CODE, "message": _MSG_DRAFT_DISABLED},
        )
    edits = _toEdits(payload)
    plan = await _editService.planDraft(session, actor, edits)
    if plan.rejected:
        codes = "、".join(issue.code for issue in plan.rejected)
        raise ConflictError(
            f"ONT07_EDIT_REJECTED:{codes}",
            details={
                "code": "ONT07_EDIT_REJECTED",
                "issues": [
                    {
                        "code": issue.code,
                        "message": issue.message,
                        "field": issue.field,
                    }
                    for issue in plan.rejected
                ],
            },
        )
    if plan.blocked:
        blocked = plan.blocked[0]
        raise ConflictError(
            f"{blocked.code}:{blocked.message}",
            details={"code": blocked.code, "message": blocked.message},
        )
    items = [
        DraftItemInput(
            kind=item.kind,
            operation=item.operation,
            targetId=item.targetId,
            payload=dict(item.payload),
        )
        for item in plan.items
    ]
    await draftChangeService.openDraft(
        session, draftKey=payload.draft_key, items=items, actor=actor.userId
    )
    group = await draftChangeService.getDraft(session, draftKey=payload.draft_key)
    return CanvasDraftRead(
        draft_key=group.draftKey,
        status=group.status,
        base_release_id=group.baseReleaseId,
        created_by=group.createdBy,
        items=[item.asJson() for item in group.items],
    )


def _nodeRead(node: object) -> dict:
    return {
        "objectKey": node.objectKey,
        "kind": node.kind,
        "code": node.code,
        "name": node.name,
        "sourceTable": node.sourceTable,
        "objectType": node.objectType,
        "parentCode": node.parentCode,
        "propertyCount": node.propertyCount,
        "referenceCount": node.referenceCount,
        "relationCount": node.relationCount,
        "missingFields": list(node.missingFields),
        "pendingMaintenance": node.pendingMaintenance,
        "canWrite": node.canWrite,
    }


def _edgeRead(edge: object) -> dict:
    return {
        "objectKey": edge.objectKey,
        "kind": edge.kind,
        "sourceKey": edge.sourceKey,
        "targetKey": edge.targetKey,
        "label": edge.label,
        "relationType": edge.relationType,
    }


def _treeRead(node: object) -> dict:
    return {
        "objectKey": node.objectKey,
        "code": node.code,
        "name": node.name,
        "pendingMaintenance": node.pendingMaintenance,
        "children": [_treeRead(child) for child in node.children],
    }


__all__ = [
    "EDIT_KIND_CREATE_RELATION",
    "EDIT_KIND_SET_PARENT",
    "EDIT_KIND_SET_PROPERTY_REF",
    "router",
]
