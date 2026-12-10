"""数据源管理 CRUD 路由。

GET    /api/v1/datasources                 列出
POST   /api/v1/datasources                 创建
GET    /api/v1/datasources/{datasourceId}   获取
PUT    /api/v1/datasources/{datasourceId}   更新
DELETE /api/v1/datasources/{datasourceId}   删除
POST   /api/v1/datasources/test            测试连接
POST   /api/v1/datasources/{datasourceId}/introspect  触发 schema 发现并缓存（同步）
POST   /api/v1/datasources/{datasourceId}/introspect-jobs
                                          启动异步 schema 内省任务（202 + jobId）
GET    /api/v1/datasources/{datasourceId}/introspect-jobs/{jobId}
                                          查询异步内省任务进度
GET    /api/v1/datasources/{datasourceId}/schema     读取 schema 缓存
GET    /api/v1/datasources/{datasourceId}/schemas    列出可见 schema（Oracle owner）
GET    /api/v1/datasources/{datasourceId}/layers     数据层分布（前缀规则 × schema 缓存）
"""

from __future__ import annotations

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Query,
    Request,
    Response,
    status,
)
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser, getCurrentUser, getDb, requireAdmin
from app.domain.error_messages import (
    MSG_DATASOURCE_SCHEMA_NOT_CACHED,
    MSG_PARAM_ACTIVE_ONLY_DATASOURCES,
)
from app.domain.exceptions import NotFoundError
from app.domain.schemas import (
    DataLayerCountRead,
    DataSourceCreate,
    DataSourceLayersRead,
    DataSourceRead,
    DataSourceTestRequest,
    DataSourceTestResponse,
    DataSourceUpdate,
    OntologyDriftReport,
    SchemaIntrospectResponse,
)
from app.infrastructure.rate_limit import limiter
from app.models.rbac import ADMIN_ROLE_CODE
from app.schemas.data_permission import TableAclPayload
from app.services.data_permission_grant_service import commitGrantWrite, setTableAclEnabled
from app.services.datasource_service import DataSourceService
from app.services.ontology_service import OntologyService
from app.services.schema_introspect_job import (
    runIntrospectJob,
    schema_introspect_job_registry,
)
from app.services.schema_introspection_service import (
    SchemaIntrospectionService,
    _normalizeSchemaName,
)

router = APIRouter(dependencies=[Depends(getCurrentUser)])
_service = DataSourceService()
_schemaService = SchemaIntrospectionService()
_ontologyService = OntologyService()
# introspect 是代价高昂的运维操作（连接业务库读数据字典），收紧独立限额
_INTROSPECT_LIMIT = "10/minute"


@router.get("", response_model=list[DataSourceRead])
async def listDataSources(
    activeOnly: bool = Query(default=False, description=MSG_PARAM_ACTIVE_ONLY_DATASOURCES),
    session: AsyncSession = Depends(getDb),
    currentUser: CurrentUser = Depends(getCurrentUser),
) -> list[DataSourceRead]:
    """列出数据源（**按当前用户的可见角色过滤**，设计 §8.2「列表过滤」）。

    ⚠️ **管理面取舍**：本端点同时服务「管理页配置 ``visible_roles``」与
    「业务下拉选源」两个用途。``admin`` 恒可见全部 ⇒ 管理员配置权限不受影响；
    普通用户只看到自己角色可见的数据源（这正是 L0 的目的：首页统计与查询
    入口用同一套口径，不会出现「首页说不可见、查询却能跑」）。

    ⚠️ stub 模式（计划陷阱 #9）：``getCurrentUser`` 在 stub 头命中 DB 用户时
    加载的是 **DB roles**（不是头里的字符串）⇒ 这里必须用
    ``currentUser.roles``，**不能**直接读 ``X-User-Roles`` 头。
    """
    dataSources = await _service.list(
        session,
        activeOnly=activeOnly,
        roleCodes=currentUser.roles,
        isAdmin=ADMIN_ROLE_CODE in (currentUser.roles or ()),
    )
    return [DataSourceRead.model_validate(ds) for ds in dataSources]


@router.post("", response_model=DataSourceRead, status_code=201)
async def createDataSource(
    dto: DataSourceCreate,
    session: AsyncSession = Depends(getDb),
    currentUser: CurrentUser = Depends(getCurrentUser),
) -> DataSourceRead:
    ds = await _service.create(session, dto, createdBy=currentUser.userId, actor=currentUser)
    return DataSourceRead.model_validate(ds)


@router.post("/test", response_model=DataSourceTestResponse)
async def testDataSource(
    dto: DataSourceTestRequest,
) -> DataSourceTestResponse:
    return await _service.test_connection(dto)


@router.get("/{datasourceId}", response_model=DataSourceRead)
async def getDataSource(
    datasourceId: int, session: AsyncSession = Depends(getDb)
) -> DataSourceRead:
    ds = await _service.get(session, datasourceId)
    return DataSourceRead.model_validate(ds)


@router.put("/{datasourceId}", response_model=DataSourceRead)
async def updateDataSource(
    datasourceId: int,
    dto: DataSourceUpdate,
    session: AsyncSession = Depends(getDb),
    currentUser: CurrentUser = Depends(getCurrentUser),
) -> DataSourceRead:
    ds = await _service.update(session, datasourceId, dto, actor=currentUser)
    return DataSourceRead.model_validate(ds)


@router.delete("/{datasourceId}", status_code=204)
async def deleteDataSource(
    datasourceId: int,
    session: AsyncSession = Depends(getDb),
    currentUser: CurrentUser = Depends(getCurrentUser),
) -> Response:
    await _service.delete(session, datasourceId, actor=currentUser)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{datasourceId}/table-acl", status_code=status.HTTP_204_NO_CONTENT)
async def setDatasourceTableAcl(
    datasourceId: int,
    dto: TableAclPayload,
    session: AsyncSession = Depends(getDb),
    _admin: CurrentUser = Depends(requireAdmin),
) -> Response:
    """打开/关闭该数据源的表级权限开关（``table_acl_enabled``）。

    - 关闭 ⇒ 回到上线前行为（不限表）；
    - 打开 ⇒ fail-closed（无授权行的用户查不了该源的表）。

    **停用数据源也允许改开关** —— 停用源必须仍可被治理（管理面不得调用
    ``ensureDatasourceActive``）。写后清空有效授权缓存（60s TTL 必须立即失效）。
    """
    await setTableAclEnabled(
        session, datasourceId=datasourceId, enabled=dto.enabled, actor=_admin.userId
    )
    await commitGrantWrite(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{datasourceId}/introspect", response_model=SchemaIntrospectResponse)
@limiter.limit(_INTROSPECT_LIMIT)
async def introspectSchema(
    request: Request,
    datasourceId: int,
    schema: str | None = Query(
        default=None, description="Oracle owner 命名空间（如 THBI）；缺省取连接用户默认 owner"
    ),
    session: AsyncSession = Depends(getDb),
) -> SchemaIntrospectResponse:
    """触发业务库 schema 自动发现并写入缓存（数据未变化时复用缓存）。

    可选 schema 指定要内省的 Oracle owner；缺省回退连接用户默认 owner（向后兼容）。
    """
    ds = await _service.get(session, datasourceId)
    cache = await _schemaService.introspectAndCache(session, ds, owner=schema)
    return _schemaService.buildResponse(cache)


@router.get("/{datasourceId}/schema", response_model=SchemaIntrospectResponse)
async def getCachedSchema(
    datasourceId: int,
    schema: str | None = Query(
        default=None, description="Oracle owner 命名空间（如 THBI）；缺省取连接用户默认 owner"
    ),
    session: AsyncSession = Depends(getDb),
) -> SchemaIntrospectResponse:
    """读取数据源已缓存的 schema；未缓存时 404（提示先调用 introspect）。"""
    cache = await _schemaService.getCached(session, datasourceId, owner=schema)
    if cache is None:
        raise NotFoundError(MSG_DATASOURCE_SCHEMA_NOT_CACHED.format(datasourceId=datasourceId))
    return _schemaService.buildResponse(cache)


@router.post(
    "/{datasourceId}/introspect-jobs",
    status_code=status.HTTP_202_ACCEPTED,
)
@limiter.limit(_INTROSPECT_LIMIT)
async def startIntrospectJob(
    request: Request,
    datasourceId: int,
    background: BackgroundTasks,
    schema: str | None = Query(default=None, description="Oracle owner 命名空间"),
    session: AsyncSession = Depends(getDb),
) -> dict:
    """启动异步 schema 内省任务；同一目标已在跑则返回既有 jobId。

    立即返回 202 + jobId，进度由 GET .../introspect-jobs/{jobId} 轮询。
    后台任务用自有会话执行（见 runIntrospectJob 的会话隔离说明）。

    「是否要落后台任务」只能用 findRunning 判断：createOrGet 返回的既有
    running job 也可能 total/completed 均为 0（刚开始跑、尚未报进度），
    用它推断会重复挂载同一 job。findRunning 与 createOrGet 之间无 await，
    单进程事件循环下不会被其它请求插入。
    """
    ds = await _service.get(session, datasourceId)
    schemaName = _normalizeSchemaName(ds, schema)
    existing = schema_introspect_job_registry.findRunning(
        datasourceId=ds.id, schemaName=schemaName
    )
    if existing is None:
        job = schema_introspect_job_registry.createOrGet(
            datasourceId=ds.id, schemaName=schemaName
        )
        background.add_task(
            runIntrospectJob,
            datasourceId=ds.id,
            schemaName=schemaName,
            jobId=job.jobId,
            registry=schema_introspect_job_registry,
        )
    else:
        job = existing
    return {
        "jobId": job.jobId,
        "status": job.status,
        "total": job.total,
        "completed": job.completed,
    }


@router.get("/{datasourceId}/introspect-jobs/{jobId}")
async def getIntrospectJob(datasourceId: int, jobId: str) -> dict:
    """查询异步内省任务进度；不存在 / 不属于该数据源 / 已淘汰 ⇒ 404。"""
    job = schema_introspect_job_registry.get(jobId)
    if job is None or job.datasourceId != datasourceId:
        raise NotFoundError(f"内省任务不存在或已过期（jobId={jobId}）")
    return {
        "jobId": job.jobId,
        "status": job.status,
        "total": job.total,
        "completed": job.completed,
        "error": job.error,
    }


@router.get("/{datasourceId}/schemas", response_model=list[str])
async def listDatasourceSchemas(
    datasourceId: int, session: AsyncSession = Depends(getDb)
) -> list[str]:
    """列出该连接可见的 schema（Oracle owner）命名空间，供导入向导「选择 Schema」。

    PG/MySQL 返回空列表（无显式多 schema 概念，前端据此隐藏 schema 选择步）。
    """
    ds = await _service.get(session, datasourceId)
    return await _schemaService.listSchemas(ds)


@router.get("/{datasourceId}/layers", response_model=DataSourceLayersRead)
async def getDatasourceLayers(
    datasourceId: int,
    session: AsyncSession = Depends(getDb),
    owner: str | None = Query(default=None),
) -> DataSourceLayersRead:
    """数据层分布（feat-data-domain-layer 方案 2）。

    **cache-only**：只读 schema 缓存，miss 不实时探库——Oracle 全量内省可能超
    前端 30s 全局超时；fromCache=false 时前端提示先执行探测。表名按
    data_layer_rule 前缀规则（priority 升序）归类；未命中前缀的表计入
    unknownTables 显式透出（ERP 原生命名断层不吞）。
    """
    from sqlalchemy import select as sa_select

    from app.domain.models import DataSource
    from app.services.data_layer_defaults import DEFAULT_LAYER_RULES
    from app.services.layer_rule_registry import layerRuleRegistry
    from app.services.data_layer_defaults import matchTableNameLayer

    ds = (
        await session.execute(
            sa_select(DataSource).where(DataSource.id == datasourceId)
        )
    ).scalars().first()
    if ds is None:
        raise NotFoundError(f"数据源 id={datasourceId} 不存在")

    cache = await _schemaService.getCached(session, datasourceId, owner=owner, ds=ds)
    if cache is None:
        return DataSourceLayersRead(
            datasourceId=datasourceId,
            schemaName=owner or "",
            fromCache=False,
        )

    rules = (
        layerRuleRegistry.rules()
        if layerRuleRegistry.isWarmedUp()
        else DEFAULT_LAYER_RULES
    )
    layerCounts: dict[str, int] = {}
    unknown = 0
    total = 0
    for table in cache.schema_data:
        name = table.get("table_name") or table.get("tableName") or ""
        if not name:
            continue
        total += 1
        layer = matchTableNameLayer(str(name).upper(), rules)
        if layer is None:
            unknown += 1
        else:
            layerCounts[layer] = layerCounts.get(layer, 0) + 1
    return DataSourceLayersRead(
        datasourceId=datasourceId,
        schemaName=cache.schema_name,
        fromCache=True,
        totalTables=total,
        unknownTables=unknown,
        layers=sorted(
            (
                DataLayerCountRead(layer=layer, tableCount=count)
                for layer, count in layerCounts.items()
            ),
            key=lambda c: c.layer,
        ),
    )


@router.get("/{datasourceId}/ontology-drift", response_model=OntologyDriftReport)
async def getOntologyDrift(
    datasourceId: int, session: AsyncSession = Depends(getDb)
) -> OntologyDriftReport:
    """交叉校验本体引用的表/列与 schema 缓存，报告已漂移对象（2-4，表漂移能告警）。

    本体为全局共享（R4 已知限制），报告覆盖全部本体类相对该数据源缓存的漂移。
    未缓存时 schemaCached=false（不臆测缺失，提示先调用 introspect）。
    """
    ds = await _service.get(session, datasourceId)
    classes = await _ontologyService.listClasses(session)
    return await _schemaService.validateOntologyDrift(session, ds, classes)
