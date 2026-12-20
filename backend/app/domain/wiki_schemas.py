"""Wiki 知识管理 DTO（feat-wiki-knowledge，Phase 8 M1）。

与 app/domain/schemas.py 的约定一致：snake_case 字段名 + camelCase JSON
（由 CamelModel 的 alias_generator 负责），Create/Update/Read 三模式，
Update 用 UNSET 哨兵区分「未提供」与「显式置空」。

独立成文件的原因同 wiki_models.py：schemas.py 已近 3000 行，继续追加会
突破 800 行/文件的工程约束。
"""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, field_validator

from app.domain.schemas import UNSET, CamelModel, _UnsetType
from app.domain.wiki_coverage_models import GAP_UNLINKED

# ---------------------------------------------------------------------------
# 输入边界常量
#
# 导入是**唯一**能把「用户输入 × LLM 调用」相乘的入口：一次请求 N 条草稿
# 就是 N 次模型调用。不设上限等于把成本开关交给调用方——一个 10 万条的
# drafts 数组会在服务端触发 10 万次 LLM 调用与 10 万次 INSERT。
# 因此这里给字节量与条数都设硬上限，超限由 Pydantic 直接 422。
# ---------------------------------------------------------------------------

# 单条知识正文上限（字符）。PG 的 TEXT 不截断，但无上限的请求体是 DoS 面。
MAX_CONTENT_CHARS = 200_000

# 预检的原始素材上限（字符）。一篇 Markdown 长文远小于此值。
MAX_SOURCE_CHARS = 1_000_000

# 单次导入的草稿条数上限。
MAX_IMPORT_DRAFTS = 200

# 批量删除**不设产品意义上的条数上限**（2026-09-12 决策，原 MAX_BATCH_DELETE_PAGES=100 已删）。
#
# 原上限的论据是「DTO 边界挡住单请求放大」——但迁移/清理场景（整批撤销一次导入、
# 清空某个来源的全部条目）天然是几千条量级，上限只会逼用户分几十次删，每次都要
# 重新翻页多选，反而更容易误删。破坏性操作的护栏改由**前端二次确认弹窗**
# （AdminWikiPagesPage，明确列出条数与级联范围）承担，不在传输层设卡。
#
# 但**驱动另有硬上限**，不显式挡住就会表现为 500：asyncpg 单条语句的绑定参数
# 不得超过 32767。SQLAlchemy 的 ``in_()`` 把 page_ids 展开成 N 个独立占位符
# （**不是**数组参数），超限即抛
# ``InterfaceError: the number of query arguments cannot exceed 32767`` ——
# 走的正是本文件 ``WikiPageUpdate`` 记的那类「驱动层拒绝 → 无领域异常映射 →
# 500」路径。在 DTO 拦成 422，是本模块一贯的「边界校验换可读错误」做法。
#
# 实测（2026-09-12，真实 PG）：N=32766 通过、N=32767 通过、N=32768 抛上述
# InterfaceError —— 边界是**闭区间** 32767，故 maxLength 取满该值而非留余量。
# 注意 Nginx 的 ``client_max_body_size 100m``（docker/nginx.conf）**挡不住**它：
# 100MB 约合 140 万个 id，是悬崖的 ~40 倍；且 compose 把 8000 端口直连暴露，
# 绕开 Nginx 的路径连这层都没有。此前这里写的「由 web server 的请求体上限兜底」
# 是错的，已按实测更正。
#
# 取满 32767 而非留余量：快照 SELECT / 5 个级联 COUNT / 批量 DELETE 携带的参数数
# 都**恰好**等于 N（无额外参数），故 N=32767 即安全上界。将来若给这些语句再加
# 绑定参数，此常量须同步下调。
MAX_BATCH_DELETE_PAGE_IDS = 32_767

# ---------------------------------------------------------------------------
# Wiki Page
# ---------------------------------------------------------------------------


class WikiPageCreate(CamelModel):
    """创建知识条目。

    业务专家只需提供 title + content；``pageId`` 留空时由 service 生成。
    ``dimension`` 可显式指定（业务专家自己知道归属），留空则由机制 1
    自动分类填建议值。
    """

    page_id: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=MAX_CONTENT_CHARS)
    dimension: str | None = Field(default=None, max_length=30)
    authority_level: str | None = Field(default=None, max_length=10)
    # v3.1 §4.13 治理：归属部门（11 部门枚举之一或 None）。与 authority_level
    # 双轴并存；None 合法（待治理流程推动新行必填）。
    authority_department: str | None = Field(default=None, max_length=30)
    # feat-wiki-category：可选创建时直接挂分类；后端 service 用 updatePage
    # 同路径写入（category_id 走 _assertCategoryExists 预校验）。
    category_id: int | None = Field(default=None, ge=1)

    @field_validator("authority_level")
    @classmethod
    def _validateAuthorityLevel(cls, value: Any) -> Any:
        from app.domain.wiki_models import KNOWLEDGE_AUTHORITY_LEVELS
        if value is None:
            return None
        if isinstance(value, str) and value in KNOWLEDGE_AUTHORITY_LEVELS:
            return value
        from app.domain.schemas import _UnsetType
        if isinstance(value, _UnsetType):
            return value
        if value is not None and value not in KNOWLEDGE_AUTHORITY_LEVELS:
            raise ValueError(f"authority_level must be one of {list(KNOWLEDGE_AUTHORITY_LEVELS)}")
        return value

    @field_validator("authority_department")
    @classmethod
    def _validateAuthorityDepartment(cls, value: Any) -> Any:
        from app.domain.wiki_models import KNOWLEDGE_AUTHORITY_DEPARTMENTS
        if value is None:
            return None
        if isinstance(value, str) and value in KNOWLEDGE_AUTHORITY_DEPARTMENTS:
            return value
        from app.domain.schemas import _UnsetType
        if isinstance(value, _UnsetType):
            return value
        if value is not None and value not in KNOWLEDGE_AUTHORITY_DEPARTMENTS:
            raise ValueError(
                f"authority_department must be one of {list(KNOWLEDGE_AUTHORITY_DEPARTMENTS)}"
            )
        return value


class WikiPageUpdate(CamelModel):
    """更新知识条目（PATCH 语义，未提供的字段跳过）。

    ``dimension`` 显式提供时即视为「业务专家覆盖自动分类建议」，
    service 会把这次覆盖写回 learning_feedback（机制 1 学习闭环）。

    长度上限与 Create 及 DB 列对齐：少了这道约束，超长 title 会一路走到
    INSERT 才被 asyncpg 以 StringDataRightTruncation 拒绝，而 DataError
    没有领域异常映射，最终表现为 500 而非 422。
    """

    title: _UnsetType | str = Field(default=UNSET, min_length=1, max_length=200)
    content: _UnsetType | str = Field(
        default=UNSET, min_length=1, max_length=MAX_CONTENT_CHARS
    )
    dimension: _UnsetType | str | None = Field(default=UNSET, max_length=30)
    structure_stage: _UnsetType | str = Field(default=UNSET, max_length=20)
    status: _UnsetType | str = Field(default=UNSET, max_length=20)
    authority_level: _UnsetType | str | None = Field(default=UNSET, max_length=10)
    # v3.1 §4.13 治理：归属部门；PATCH UNSET 跳过，显式 None 置空。
    authority_department: _UnsetType | str | None = Field(default=UNSET, max_length=30)
    version: _UnsetType | str = Field(default=UNSET, min_length=1, max_length=30)
    # feat-wiki-category：page 归属分类；显式传 null 表示「脱钩」。
    category_id: _UnsetType | int | None = Field(default=UNSET, ge=1)
    # Phase 5.5：MISSING_DIMENSION 缺口两步预览的「用户确认」落点。
    # 前端在 Modal 里拿到 LLM 建议后调 PATCH，把完整建议一并写入 ——
    # 否则 scan 的 MISSING_DIMENSION 判定（dimension IS NULL AND
    # auto_classification IS NULL）会把已写 dimension 但 auto_classification
    # 仍为 NULL 的页继续报为缺口。
    auto_classification: _UnsetType | dict[str, Any] | None = Field(default=UNSET)

    @field_validator("authority_level")
    @classmethod
    def _validateAuthorityLevel(cls, value: Any) -> Any:
        from app.domain.wiki_models import KNOWLEDGE_AUTHORITY_LEVELS
        if value is None:
            return None
        if isinstance(value, str) and value in KNOWLEDGE_AUTHORITY_LEVELS:
            return value
        from app.domain.schemas import _UnsetType
        if isinstance(value, _UnsetType):
            return value
        if value is not None and value not in KNOWLEDGE_AUTHORITY_LEVELS:
            raise ValueError(f"authority_level must be one of {list(KNOWLEDGE_AUTHORITY_LEVELS)}")
        return value

    @field_validator("authority_department")
    @classmethod
    def _validateAuthorityDepartment(cls, value: Any) -> Any:
        from app.domain.wiki_models import KNOWLEDGE_AUTHORITY_DEPARTMENTS
        if value is None:
            return None
        if isinstance(value, str) and value in KNOWLEDGE_AUTHORITY_DEPARTMENTS:
            return value
        from app.domain.schemas import _UnsetType
        if isinstance(value, _UnsetType):
            return value
        if value is not None and value not in KNOWLEDGE_AUTHORITY_DEPARTMENTS:
            raise ValueError(
                f"authority_department must be one of {list(KNOWLEDGE_AUTHORITY_DEPARTMENTS)}"
            )
        return value


class WikiPageRead(CamelModel):
    """知识条目读模型。"""

    id: int
    page_id: str
    title: str
    content: str
    dimension: str | None = None
    structure_stage: str
    auto_classification: dict[str, Any] | None = None
    status: str
    authority_level: str | None = None
    # v3.1 §4.13 治理：归属部门（可能为 NULL，旧数据/治理未推动）。
    authority_department: str | None = None
    version: str
    created_by_user_id: int | None = None
    valid_from: datetime | None = None
    valid_to: datetime | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None
    # feat-wiki-category：page 归属分类的 id（前端树按它分组）。
    # 单数：一个 page 只挂一个分类（与 wiki_category.page_id 概览页不同——
    # 那是分类主动挂的「概览」，这里是 page 主动归属的「分类」）。
    # 实现侧：与 wiki_page.category_id 同步，写路径在 WikiPageService。
    category_id: int | None = None


class WikiPageListRead(CamelModel):
    """知识条目分页响应（rows + total，与 AuditLogPageRead 同模式）。"""

    rows: list[WikiPageRead]
    total: int


# ---------------------------------------------------------------------------
# Wiki Category（feat-wiki-category）
# ---------------------------------------------------------------------------


class WikiCategoryCreate(CamelModel):
    """创建分类。

    ``parent_id`` 留空 = 顶级分类。``page_id`` 可选：分类可挂一篇概览页。
    ``sort_order`` 同级升序排序；同名分类不同 parent 下允许。
    """

    name: str = Field(..., min_length=1, max_length=100)
    parent_id: int | None = Field(default=None, ge=1)
    sort_order: int = Field(default=0, ge=0)
    description: str | None = Field(default=None, max_length=500)
    page_id: str | None = Field(default=None, max_length=64)


class WikiCategoryUpdate(CamelModel):
    """更新分类（PATCH 语义；UNSET 跳过，显式 None 置空）。"""

    name: _UnsetType | str = Field(default=UNSET, min_length=1, max_length=100)
    parent_id: _UnsetType | int | None = Field(default=UNSET, ge=1)
    sort_order: _UnsetType | int = Field(default=UNSET, ge=0)
    description: _UnsetType | str | None = Field(default=UNSET, max_length=500)
    page_id: _UnsetType | str | None = Field(default=UNSET, max_length=64)


class WikiCategoryRead(CamelModel):
    """分类读模型（递归 children，tree 端点用）。

    非 tree 端点也复用此模型——children 默认为空数组，便于前端统一处理。
    """

    id: int
    parent_id: int | None
    sort_order: int
    name: str
    description: str | None
    page_id: str | None
    children: list["WikiCategoryRead"] = Field(default_factory=list)


WikiCategoryRead.model_rebuild()


class WikiPageBatchDeleteRequest(CamelModel):
    """批量删除知识条目。

    ``pageIds`` **去重后**才是真正的目标集合。重复 id 不算入参错误：前端多选
    跨页保留时很容易带上重复项，为此回 422 等于把去重这件实现细节推给调用方。

    ``minLength=1`` 挡住空数组（空数组是调用方 bug，静默成功会让「删了 0 条」
    看起来像成功）。``maxLength`` 是**驱动硬上限**而非产品上限，理由见本模块
    顶部注释。
    """

    page_ids: list[Annotated[str, Field(max_length=64)]] = Field(
        ...,
        min_length=1,
        max_length=MAX_BATCH_DELETE_PAGE_IDS,
        description=(
            "待删除的条目业务键，去重后即为目标集合。无产品意义上的条数上限，"
            f"但受 asyncpg 绑定参数限制，最多 {MAX_BATCH_DELETE_PAGE_IDS} 条"
        ),
    )


class WikiPageBatchDeleteCascadeRead(CamelModel):
    """批量删除时被 DB 级联连带清掉的行数（只报数，不回传内容）。

    只统计**直接**引用 ``wiki_page`` 的 5 张表。``evidence`` 挂在 claim 之下
    （二级级联），随 claim 一起走，不单列 —— 单列会让调用方以为
    ``claims + evidences`` 是两批互不相干的数据。
    """

    claims: int
    relations: int
    suggestions: int
    rules: int
    workflows: int


class WikiPageBatchDeleteRead(CamelModel):
    """批量删除结果。

    刻意**不是 204**：批量操作必须能回答「哪几条没删掉」。
    ``notFound`` 非空不是错误（并发下别的用户先删了同一条很正常），
    调用方据它给用户提示，而不是让整批回滚。
    """

    # 去重后的目标条数。与调用方入参的长度在有重复时不同，故显式回报。
    requested: int
    deleted_page_ids: list[str]
    not_found: list[str]
    cascade: WikiPageBatchDeleteCascadeRead


# ---------------------------------------------------------------------------
# Claim / Evidence
# ---------------------------------------------------------------------------


class EvidenceRead(CamelModel):
    """证据出处读模型（v3.1 M1' 扩展）。

    新增 payload / session_id（M1'）；补齐 ORM 漏字段 content_hash / confidence。
    """

    id: int
    # 0098 起可空：SQL_QUERY 型自动证据创建时不挂 claim（蓝图 §5.7）
    claim_id: int | None = None
    source_type: str
    source_id: str | None = None
    page_number: int | None = None
    section_name: str | None = None
    paragraph_no: int | None = None
    content: str | None = None
    content_hash: str | None = None
    confidence: Decimal | None = None
    payload: dict | None = None
    session_id: str | None = None
    # P1-03.V1.3 A03（0218）：证据信封（资产/版本/片段/原件指针/步骤/定位符）
    # + 执行号。存量行恒 NULL = **未知**（不得默认「当前版」）。
    execution_id: str | None = None
    asset_id: str | None = None
    version_id: int | None = None
    segment_id: str | None = None
    original_pointer: str | None = None
    step_id: str | None = None
    locator: dict | None = None
    created_time: datetime | None = None


class EvidenceListOut(CamelModel):
    """证据列表响应（含分页 total）。"""

    items: list[EvidenceRead] = Field(default_factory=list)
    total: int


class EvidenceTargetRead(CamelModel):
    """证据回查目标（P1-03.V1.3 A03 · A03.03）。

    「按**证据绑定的版本**回查原件」——不是按当前发布版本 ⇒ 换版后旧引用
    仍指旧版。``status`` 给出可追溯性判定：

    - ``resolved``：版本存在、归属该文档、可用；
    - ``no_version``：该证据**没有版本维度**（版本未知 ⇒ 不得按最新版顶替）；
    - ``unknown_version``：版本行已清理 / 不属于该文档 ⇒ 不可追溯。
    """

    evidence_id: int
    source_type: str
    status: str
    asset_id: str | None = None
    document_key: str | None = None
    version_id: int | None = None
    segment_id: str | None = None
    original_pointer: str | None = None
    locator: dict | None = None
    content_hash: str | None = None
    #: V1.4 A03.04：**不可定位的原因码**（加性；``status`` 之外的细粒度归因）。
    #:
    #: - ``RESOLVED``：可定位（版本行在、归属该文档）；
    #: - ``NO_VERSION_DIMENSION``：该证据**没有版本维度**（v1 检索态）⇒
    #:   **不得以当前版本顶替**；
    #: - ``NOT_DOCUMENT_EVIDENCE``：不是文档型证据（SQL / 指标证据没有原件）；
    #: - ``NO_ASSET``：证据未绑定资产；
    #: - ``VERSION_ROW_MISSING``：**缺依赖** —— 版本行已清理 / 不属于该文档；
    #: - ``ORIGINAL_POINTER_MISSING``：版本行在，但**原件指针**缺失或不可解析。
    #:
    #: ⚠️ 「原件对象在对象存储里被删」**不在此处判定**（存储故障与「对象不存在」
    #: 不可区分 ⇒ 会把基础设施故障误报成 404）；该情形在**取件**端点
    #: （``GET /documents/{key}/source?versionId=``）如实返回 404。
    reason: str | None = None


class EvidenceQuery(BaseModel):
    """证据查询参数（防 KPI 空关键词 substring "" 副作用）。"""

    session_id: str | None = Field(None, max_length=64)
    claim_id: int | None = Field(None, ge=1)
    source_type: Literal["DOCUMENT", "SQL_QUERY", "METRIC_RESULT"] | None = None
    limit: int = Field(50, ge=1, le=200)
    offset: int = Field(0, ge=0)

    @field_validator("session_id")
    @classmethod
    def _strip_session_id(cls, v: str | None) -> str | None:
        if v is None:
            return None
        stripped = v.strip()
        if not stripped:
            raise ValueError("session_id must not be blank")
        return stripped


class KnowledgeClaimRead(CamelModel):
    """事实原子读模型（含其证据列表）。

    confidence_level / refuse_reason 由读路径现算（confidence_service），
    非落库值；REFUSE 时 refuse_reason 必给具体原因（v3.1 §12.2）。
    """

    id: int
    page_id: str
    claim_text: str
    claim_type: str | None = None
    embedding_ref: str | None = None
    # v3.1 §4.13 治理：归属部门 + 权威等级 双轴。前端 WikiClaimsPanel
    # 同时展示两个 badge（详见组件注释）；任一字段缺失时走 "-" 占位。
    authority_department: str | None = None
    authority_level: str | None = None
    created_time: datetime | None = None
    evidences: list[EvidenceRead] = Field(default_factory=list)
    confidence_level: str | None = None
    refuse_reason: str | None = None


# ---------------------------------------------------------------------------
# Knowledge Relation
# ---------------------------------------------------------------------------


class KnowledgeRelationRead(CamelModel):
    """知识关系读模型（``confirmed`` 区分「已生效」与「待审核候选」）。

    三态由两个字段共同表达（见 ``KnowledgeRelation``）：待审核
    ``confirmed=false, rejectedAt=null``；已确认 ``true, null``；
    已打回 ``false, 有时间戳``。单看 ``confirmed`` 会把「待审」与「已打回」
    混成一类，前端就没法把打回的候选从待办列表里摘掉。
    """

    id: int
    upstream_page_id: str
    downstream_type: str
    downstream_id: str
    relation_type: str
    confidence: float | None = None
    auto_detected: bool
    confirmed: bool
    rejected_at: datetime | None = None
    created_time: datetime | None = None


# ---------------------------------------------------------------------------
# 机制 2：关系发现与审核（M4）
# ---------------------------------------------------------------------------


class WikiRelationDiscoverRequest(CamelModel):
    """跑一次关系发现。

    ``model_id`` 为空 = 只跑确定性路径（引用检测），零 token 成本；
    给了模型则额外跑一路 LLM 实体抽取 → 本体类匹配。
    """

    model_id: int | None = None


class WikiRelationDiscoverRead(CamelModel):
    """发现结果。

    ``class_extraction_status`` 把「没要求跑」与「跑了没成」分开报，避免
    LLM 那次静默失败被读成「这篇文章确实没提到任何本体类」。

    ``dropped_ghosts`` 是在引用检测阶段被过滤掉的 pageId：下游目标在 WikiPage
    表里已不存在（可能已被删除），不回传它们会让调用方误以为「明明引用了却没有进候选」。
    """

    candidates: list[KnowledgeRelationRead]
    total: int
    class_extraction_status: str
    dropped_ghosts: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# 机制 1：分类调整（M3）
# ---------------------------------------------------------------------------


class WikiReclassifyRequest(CamelModel):
    """业务专家对机制 1 分类结论的处置。

    ``dimension`` 是**必填键**（无默认值）：漏传与「显式传 null」语义相反
    —— 前者是调用方写错了，后者是「打回这个分类」。给个 default=None 就会
    把两者混成一个，用户界面少发一个字段就被静默解释成「清空维度」。
    """

    dimension: str | None = Field(..., max_length=30)


class WikiReclassifyRead(CamelModel):
    """调整结果。``action`` 是本次记录的反馈动作（CONFIRM/REJECT/MODIFY）。

    ``action=None`` 表示没有可反馈的建议（该条目从未被分类过），此时只是
    单纯改了维度 —— 调用方据此区分文案，不被误导成「已记录修正」。
    """

    page: WikiPageRead
    action: str | None = None


class WikiClassifyPreviewRead(CamelModel):
    """Phase 5.5：MISSING_DIMENSION 缺口操作的两步预览结果。

    与 ``WikiReclassifyRequest`` 的区别：**不写库**，只把 LLM 建议
    返给前端做「预览 → 用户确认」。确认动作由 ``PATCH /pages/{id}``
    配合 ``dimension`` 字段完成（沿用现有 WikiPageUpdate 通路，不开
    新的写入端点）。

    ``primary`` 可能为 null —— 模型判定「无法归类」时（如内容过短），
    前端据此展示「无可建议」文案而不是把 None 当成「清空维度」。
    """

    primary: str | None = Field(default=None, max_length=30)
    confidence: float = 0.0
    alternatives: list[str] = Field(default_factory=list)
    reason: str = ""
    rawOutput: str = ""


class WikiRelationSuggestCandidate(CamelModel):
    """Phase 5.5：ISOLATED_PAGE 缺口预览的单个候选（未落库）。"""

    downstream_type: str = Field(..., max_length=30)
    downstream_id: str = Field(..., max_length=64)
    downstream_title: str = ""
    relation_type: str = Field(..., max_length=30)
    confidence: float = 0.0
    reason: str = ""


class WikiRelationsSuggestRead(CamelModel):
    """Phase 5.5：ISOLATED_PAGE 缺口的两步预览结果。

    ``candidates`` 是「即将写入但还没写」的提案；前端 Modal 展示给用户
    确认后，调用现有的 ``POST /pages/{pageId}/relations/discover`` 完成
    真正落库 —— 复用写入端点，避免出现两套写入语义。
    """

    candidates: list[WikiRelationSuggestCandidate] = Field(default_factory=list)
    total: int = 0
    class_extraction_status: str = "SKIPPED"
    dropped_ghosts: list[str] = Field(default_factory=list)


class WikiCommunityTopicSuggestRead(CamelModel):
    """Phase 5.5：SPARSE_COMMUNITY 缺口的两步预览结果。

    ``topic`` 为空字符串 = LLM 失败或社区无成员，前端展示「无可建议」。
    确认动作由 ``PATCH /communities/{communityKey}`` 配合 ``topic`` 字段完成。
    """

    topic: str = ""
    page_count: int = 0
    page_titles: list[str] = Field(default_factory=list)


class WikiCommunityUpdateRequest(CamelModel):
    """社区元数据 PATCH（Phase 5.5：人工/LLM 确认后的 topic 写入）。"""

    topic: str | None = Field(default=None, max_length=200)


class WikiCommunityTopicUpdateRead(CamelModel):
    """``PATCH /communities/{communityKey}`` 返回：当前社区最新状态。"""

    community: KnowledgeCommunityRead


# ---------------------------------------------------------------------------
# 导入（M2）
# ---------------------------------------------------------------------------


class WikiImportDraft(CamelModel):
    """一条待导入的知识条目草稿（preview 产出，execute 回传）。"""

    page_id: str | None = Field(default=None, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    content: str = Field(..., min_length=1, max_length=MAX_CONTENT_CHARS)


class WikiImportPreviewRequest(CamelModel):
    """预检请求：把原始 Markdown 按标题层级切成草稿，不落库、不调模型。"""

    source: str = Field(..., min_length=1, max_length=MAX_SOURCE_CHARS)


class WikiImportPreviewRead(CamelModel):
    """预检结果。"""

    drafts: list[WikiImportDraft]
    total: int


class WikiImportFileParseRead(CamelModel):
    """上传文件的解析结果：纯文本 + 归一化后的来源类型。

    ``source_type`` 由后端判定（按扩展名/MIME）而**不是**前端自报：向导随后
    要用它落 ``wiki_import_task.source_type`` 做溯源，让调用方自报等于允许
    「上传 .pdf 却记成 MARKDOWN」，台账就不可信了。

    不在这里切草稿：PDF/Word 的文本抽取是有损的，先让用户核对文本，再走
    既有的 ``/preview`` 切分（单一切分逻辑，两条来源路径共用）。
    """

    text: str
    source_type: str


class WikiImportExecuteRequest(CamelModel):
    """执行导入。

    ``auto_classify`` 默认开启：用户既然在向导里选了模型，默认就用它做
    机制 1 分类；关闭则纯落库（此时 ``modelId`` 可省）。

    ``use_two_step`` 启用 Two-Step CoT 摄取（借鉴 llm_wiki-main）：
    先深度分析内容（实体/概念/本体关联/冲突），再基于分析结果导入。
    能显著提升知识抽取质量，但 LLM 调用成本翻倍。
    """

    drafts: list[WikiImportDraft] = Field(
        ..., min_length=1, max_length=MAX_IMPORT_DRAFTS
    )
    model_id: int | None = None
    fallback_model_id: int | None = None
    auto_classify: bool = True
    use_two_step: bool = False  # 新增：是否使用 Two-Step CoT
    source_type: str | None = Field(default=None, max_length=30)
    source_ref: str | None = Field(default=None, max_length=500)
    task_type: str = Field(default="BULK_IMPORT", max_length=30)
    # Phase 4：失败任务重试关联。指向原始任务 id（nullable）。
    retry_of_task_id: int | None = None


class WikiImportTaskRead(CamelModel):
    """导入任务读模型。"""

    id: int
    task_type: str
    source_type: str | None = None
    source_ref: str | None = None
    selected_model_id: int | None = None
    fallback_model_id: int | None = None
    status: str
    page_ids: list[str] | None = None
    total_pages: int
    success_pages: int
    # P1 起：重复项（同 ID 同内容）计入跳过而非失败。与 success 分开下发，
    # 否则「跑了但一条都没新建」看起来像任务没干活。
    skipped_pages: int = 0
    failed_pages: int
    total_cost_usd: Decimal
    error_message: str | None = None
    created_by_user_id: int | None = None
    created_time: datetime | None = None
    finished_time: datetime | None = None
    # Phase 4：失败任务重试关联。null = 非重试任务。
    retry_of_task_id: int | None = None


class WikiImportTaskListRead(CamelModel):
    """导入任务分页响应。"""

    rows: list[WikiImportTaskRead]
    total: int


class WikiImportModelRead(CamelModel):
    """导入向导可选的模型（``usable=False`` 的模型不可用，仅作解释性展示）。"""

    id: int
    model_name: str
    provider: str
    usable: bool
    is_active: bool


# ---------------------------------------------------------------------------
# 机制 3：冲突检测（M5）
# ---------------------------------------------------------------------------


class KnowledgeConflictRead(CamelModel):
    """冲突读模型。

    ``resolved_at`` 为空 = 未解决；``detected_by`` 区分这条是规则找的还是模型
    找的 —— 两者的误报排查路径完全不同（前者改规则，后者改 prompt），
    不给这个字段就只能去翻日志。
    """

    id: int
    conflict_type: str
    page_ids: list[str]
    description: str | None = None
    severity: str
    detected_by: str
    auto_detected_at: datetime | None = None
    resolved_at: datetime | None = None
    resolution_action: str | None = None
    resolved_by_user_id: int | None = None


class WikiConflictListRead(CamelModel):
    """冲突分页响应。"""

    rows: list[KnowledgeConflictRead]
    total: int


class WikiConflictDetectRequest(CamelModel):
    """跑一次冲突检测。

    ``model_id`` 为空 = 只跑确定性三路（失效/悬空/重复），零 token；
    给了模型才额外跑 LLM 矛盾判定。与机制 2 的 ``WikiRelationDiscoverRequest``
    同形：**模型永远是可选增强**，不给模型也必须能产出确定性的那部分。
    """

    model_id: int | None = None


class WikiConflictDetectRead(CamelModel):
    """检测结果。``llm_status`` 同 M4 的 ``class_extraction_status``：
    把「没要求跑」与「跑了没成」分开报，避免一次静默失败被读成「确实没矛盾」。
    """

    conflicts: list[KnowledgeConflictRead]
    total: int
    llm_status: str


class ClaimExtractRequest(CamelModel):
    """机制 6：跑一次事实原子抽取。

    ``model_id`` 为空则直接返回 SKIPPED（不调模型）；不为空才调 LLM。
    不预检模型可用性：调用失败由 ``extractForPage`` 内部捕获并返回
    ``status=FAILED``，避免一次网络抖动让前端按钮永远转圈。

    ``force=True`` 时跳过幂等保护：先由 LLM 产出有效新结果，再删除该 Page
    已有 claims（evidence 级联清理）并写入新结果；LLM 失败/无效输出时
    旧数据原样保留。用于「换模型重抽 / 内容修订后重抽」场景。
    """

    model_id: int | None = None
    force: bool = False


class ClaimExtractRead(CamelModel):
    """抽取结果。

    ``status`` 同 ``ClaimExtractionResult.status``（SUCCEEDED / ALREADY_DONE /
    SKIPPED / FAILED / INVALID），``claim_count`` 是本次真正新增的条数；
    ALREADY_DONE 时为 0（已抽过不重复写）。
    """

    status: str
    claim_count: int


class WikiConflictResolveRequest(CamelModel):
    """处置一条冲突。

    ``action`` 是**必填键**（无默认值），理由同 ``WikiReclassifyRequest``：
    漏传与「传了 IGNORED」是两件事，给默认值就会把调用方的字段遗漏静默解释成
    「系统误报」。冲突的四类里只有 ``IGNORED`` 表示误报，猜错的代价是污染
    机制 3 的准确率统计。

    没有「处置备注」字段：当前 schema 无处存放它，加一个字段就得再加一列，
    而真实需求还没出现（YAGNI）。等确实有人要写备注时再加列 + 迁移。
    """

    action: str = Field(..., max_length=50)


# ---------------------------------------------------------------------------
# 机制 4：结构化建议（M5）
# ---------------------------------------------------------------------------


class StructureSuggestionRead(CamelModel):
    """结构化建议读模型。

    ``extracted_structure`` 的形状随 ``suggested_dimension`` 变化
    （见 ``StructureSuggestion`` 的 docstring），故这里是自由 JSON —— 用
    ``dict`` 而不是为四个维度各建一个嵌套模型：形状来自 LLM，DB 与 DTO 都
    约束不住，真正的校验在 ``structure_suggester`` 里做（不合形状即丢弃，
    不落库）。
    """

    id: int
    page_id: str
    # 建议工作台（跨条目列表）才有值；条目详情里的子列表不 join 条目标题。
    page_title: str | None = None
    suggested_dimension: str
    extracted_structure: dict[str, Any] | None = None
    confidence: float | None = None
    status: str
    suggested_at: datetime | None = None
    resolved_at: datetime | None = None
    resolved_by_user_id: int | None = None

    @classmethod
    def fromRow(
        cls, entity: Any, pageTitle: str | None
    ) -> StructureSuggestionRead:
        """由 ORM 行 + join 来的条目标题构造（不可变：copy 出新对象）。"""
        return cls.model_validate(entity).model_copy(
            update={"page_title": pageTitle}
        )


class WikiSuggestionListRead(CamelModel):
    """建议列表响应（按条目查，不分页：单条知识的建议数天然是个位数）。"""

    rows: list[StructureSuggestionRead]
    total: int


class WikiSuggestionGenerateRequest(CamelModel):
    """跑一次结构化建议抽取（``model_id` 为空则只做确定性预筛，不产建议）。"""

    model_id: int | None = None


class WikiSuggestionGenerateRead(CamelModel):
    """抽取结果。

    ``triggered_kind`` 是确定性预筛命中的维度（``None`` = 没命中任何触发器）。
    单独报出来是因为「没命中触发器所以没调模型」与「调了模型但抽不出结构」
    对用户是完全不同的两件事，而两者的 ``suggestions`` 都是空列表。
    """

    suggestions: list[StructureSuggestionRead]
    total: int
    triggered_kind: str | None = None
    extraction_status: str


# ---------------------------------------------------------------------------
# 机制 5：可执行规则 / 流程 / 渐进结构（M6）
# ---------------------------------------------------------------------------


class WikiRuleRead(CamelModel):
    """可执行规则读模型（Agent 侧直读入口，也是规则工作台的数据源）。"""

    id: int
    page_id: str
    rule_kind: str
    rule_expression: dict[str, Any]
    target_entity: str | None = None
    authority_chain: list[str] | None = None
    version: str
    dry_run_examples: list[dict[str, Any]] | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class ProcessWorkflowRead(CamelModel):
    """结构化流程读模型。"""

    id: int
    page_id: str
    workflow_version: str
    steps: list[dict[str, Any]]
    trigger_condition: str | None = None
    applicable_scope: dict[str, Any] | None = None
    created_time: datetime | None = None
    updated_time: datetime | None = None


class WikiRuleDryRunRequest(CamelModel):
    """dry-run 请求。

    ``examples`` 不传即用规则里存的样例（审核当时给的期望）。``input`` 与
    ``expectedOutput`` 声明成自由 ``dict`` 而**不是**建嵌套模型：形状校验统一
    在 ``wiki_rule_engine.dryRun`` 里做一处。两处校验必然分叉 —— Pydantic 宽松
    模式会把 ``"yes"`` 转成 ``True``，于是 ``expectedOutput.matched`` 写成字符串
    也能过，而引擎的严格检查永远跑不到。
    """

    # 条数上限：求值是 O(样例数 × 条件数) 的纯 Python 循环，响应还会把 input 与每条
    # 条件的明细原样回显 —— 不设上限就是一个单请求放大入口，而全局 30 req/min 兜不住
    # 单个请求内部的放大。审核规则用不到上百条样例。
    examples: list[dict[str, Any]] | None = Field(default=None, max_length=100)


class WikiRuleConditionRead(CamelModel):
    """单个条件的求值明细。

    ``matched`` 是三态：``true`` / ``false`` / ``null``（判不了）。``null`` 必须
    能被前端渲染成「判不了」而不是「不成立」，故这里不用 bool 收敛。
    """

    field: str
    operator: str
    expected: Any = None
    actual: Any = None
    present: bool
    matched: bool | None = None
    undecidable_reason: str | None = None


class WikiRuleDryRunCaseRead(CamelModel):
    """一条样例的 dry-run 结果。"""

    index: int
    input: dict[str, Any]
    expected_matched: bool
    actual_matched: bool
    status: str
    conditions: list[WikiRuleConditionRead]


class WikiRuleDryRunSummaryRead(CamelModel):
    """dry-run 汇总。``undecidable`` 与 ``failed`` 分列，不可合并。"""

    total: int
    passed: int
    failed: int
    undecidable: int


class WikiRuleDryRunRead(CamelModel):
    """dry-run 响应。"""

    rule_kind: str
    results: list[WikiRuleDryRunCaseRead]
    summary: WikiRuleDryRunSummaryRead


class WikiStructureStageRead(CamelModel):
    """阶段同步结果。``changed`` 让调用方能区分「跑了」与「改了」。"""

    page_id: str
    previous: str
    current: str
    changed: bool


# ---------------------------------------------------------------------------
# 机制 6：覆盖度自感知（M7）
# ---------------------------------------------------------------------------


class CoverageCellRead(CamelModel):
    """覆盖度矩阵的一格（带类名 —— 光有 id 的看板没法看）。"""

    dimension: str
    ontology_class_id: int
    class_name: str
    domain: str
    page_count: int
    approved_count: int
    coverage_status: str
    last_refreshed_at: datetime

    @classmethod
    def fromRow(cls, cell: Any, className: str) -> CoverageCellRead:
        return cls(
            dimension=cell.dimension,
            ontology_class_id=cell.ontology_class_id,
            class_name=className,
            domain=cell.domain,
            page_count=cell.page_count,
            approved_count=cell.approved_count,
            coverage_status=cell.coverage_status,
            last_refreshed_at=cell.last_refreshed_at,
        )


class CoverageSummaryRead(CamelModel):
    """看板顶部汇总：各状态格数 + 未标域格数。

    ``byStatus`` 用 ``dict[str, int]`` 而不是固定四个字段：状态词表未来可能
    增补，写死字段会让「新状态没地方放」变成一次契约变更。
    """

    total_cells: int
    by_status: dict[str, int]
    unassigned_cells: int


class CoverageUnlinkedRead(CamelModel):
    """「有维度但没挂到任何已确认业务对象」的条目统计。

    这是矩阵看不见的那部分缺口（矩阵每格都挂了类），却常常是初始阶段最大的
    一个：条目都在，只是 Agent 按业务对象检索不到。
    """

    gap_type: str = GAP_UNLINKED
    page_count: int
    dimensions: dict[str, int]


class CoverageGapRead(CamelModel):
    """一条缺口（某格没有可用知识，或一批知识没有归属）。"""

    dimension: str
    ontology_class_id: int | None
    class_name: str | None
    domain: str
    status: str
    page_count: int
    approved_count: int


class CoverageRefreshRead(CamelModel):
    """一次全量刷新的结果。"""

    cell_count: int
    class_count: int
    unmapped_class_count: int
    removed_count: int
    refreshed_at: datetime


class CoverageOverviewRead(CamelModel):
    """看板一次取齐：汇总 + 缺口 + 孤儿条目统计。

    合成一个响应而不是三个接口：这三块数据是**同时**被渲染的（看板打开就都要），
    分三个接口只会让前端并发三个请求再拼装，且三份数据可能来自不同的刷新时刻。
    """

    summary: CoverageSummaryRead
    gaps: list[CoverageGapRead]
    unlinked: CoverageUnlinkedRead


class ClassDomainMappingRead(CamelModel):
    """一条「本体类 → 业务域」标注。"""

    ontology_class_id: int
    class_name: str
    domain: str
    created_by_user_id: int | None
    created_time: datetime

    @classmethod
    def fromRow(cls, mapping: Any, className: str) -> ClassDomainMappingRead:
        return cls(
            ontology_class_id=mapping.ontology_class_id,
            class_name=className,
            domain=mapping.domain,
            created_by_user_id=mapping.created_by_user_id,
            created_time=mapping.created_time,
        )


class ClassDomainMappingCreate(CamelModel):
    """给本体类标注业务域。

    **不设 domain 白名单**：域是分类轴而非授权词表（见 wiki_coverage_models），
    锁死取值等于把「不锁业务域」这条核心诉求做废。只做 strip+upper 归一化。
    """

    ontology_class_id: int = Field(..., gt=0)
    domain: str = Field(..., min_length=1, max_length=100)


class CoverageDomainListRead(CamelModel):
    """已使用过的业务域词表（去重）。"""

    domains: list[str]


class WikiChatRequest(CamelModel):
    """Wiki Chat 问答请求（feat-wiki-chat，与 DocQaRequest 解耦）。"""

    session_id: str = Field(..., min_length=1, max_length=64)
    question: str = Field(..., min_length=1)
    top_k: int = Field(default=8, ge=1, le=20)
    dimension: str | None = None
    model_id: int | None = None

    @field_validator("question")
    @classmethod
    def _questionNotBlank(cls, v: str) -> str:
        """min_length=1 拦不住纯空白（"  "），显式 strip 校验。"""
        if not v.strip():
            raise ValueError("question 不能为空白")
        return v


# ---------------------------------------------------------------------------
# 知识图谱分析（Phase 2：4-Signal 相关性 + Louvain 社区）
# ---------------------------------------------------------------------------


class GraphRelevanceRead(CamelModel):
    """两页相关性的信号分解（权重见 services/knowledge_graph/relevance.py）。"""

    page_a: str
    page_b: str
    total: float
    direct_link: bool
    source_overlap: bool
    adamic_adar: float
    type_affinity: bool


class KnowledgeCommunityRead(CamelModel):
    """Louvain 社区（已落库形态）。"""

    id: int
    community_key: str
    name: str
    cohesion_score: float
    page_count: int
    top_pages: list[dict[str, Any]]
    topic: str | None = None
    created_time: datetime


class CommunityRecomputeRead(CamelModel):
    """社区重算结果摘要。"""

    community_count: int
    member_page_count: int


class GraphNodeRead(CamelModel):
    """图可视化节点。``community_key`` 为 None = 不属于任何社区（孤立页）。"""

    page_id: str
    title: str | None
    dimension: str | None
    degree: int
    community_key: str | None


class GraphEdgeRead(CamelModel):
    """图可视化边：已确认 Page↔Page 关系 + 4-Signal 相关性得分。"""

    source: str
    target: str
    relation_type: str
    score: float


class GraphViewRead(CamelModel):
    """知识图谱可视化载荷（节点 + 边）。规模上限见 API 端 ``_MAX_GRAPH_NODES``。"""

    nodes: list[GraphNodeRead]
    edges: list[GraphEdgeRead]
    truncated: bool


# ---------------------------------------------------------------------------
# Graph Insights（Phase 3）
# ---------------------------------------------------------------------------


class SurprisingConnectionRead(CamelModel):
    """跨社区 / 跨维度已确认关系。"""

    key: str
    headline: str
    source_page_id: str
    source_title: str
    source_community: str | None
    source_dimension: str | None
    target_page_id: str
    target_title: str
    target_community: str | None
    target_dimension: str | None
    relation_type: str
    explanation: str


class KnowledgeGapRead(CamelModel):
    """孤立 / 稀疏 / 无维度 三类缺口。"""

    key: str
    kind: str
    headline: str
    explanation: str
    # SPARSE_COMMUNITY
    community_key: str | None = None
    community_name: str | None = None
    page_count: int | None = None
    cohesion_score: float | None = None
    # ISOLATED_PAGE / MISSING_DIMENSION
    page_id: str | None = None
    title: str | None = None
    degree: int | None = None
    # Phase 5.5.3：SPARSE_COMMUNITY 已有 topic 时回显在 gap 上，便于前端在
    # Modal 之前就能看到「这条 gap 已经被人命名过 —— 不需要再问 LLM」。
    topic: str | None = None


class BridgeNodeRead(CamelModel):
    """桥接节点：连接 3+ 个不同社区的页。"""

    key: str
    page_id: str
    title: str
    degree: int
    communities: list[str]
    explanation: str


class GraphInsightsRead(CamelModel):
    """图洞察整体载荷。"""

    surprising_connections: list[SurprisingConnectionRead]
    knowledge_gaps: list[KnowledgeGapRead]
    bridge_nodes: list[BridgeNodeRead]
    scanned_at: datetime


class GraphInsightsRescanRead(CamelModel):
    """重算扫描结果摘要。"""

    surprising_count: int
    gap_count: int
    bridge_count: int
    explanation_attempts: int
    explanation_failures: int


__all__ = [
    "GraphRelevanceRead",
    "KnowledgeCommunityRead",
    "CommunityRecomputeRead",
    "GraphNodeRead",
    "GraphEdgeRead",
    "GraphViewRead",
    "SurprisingConnectionRead",
    "KnowledgeGapRead",
    "BridgeNodeRead",
    "GraphInsightsRead",
    "GraphInsightsRescanRead",
    "WikiPageCreate",
    "WikiPageUpdate",
    "WikiPageRead",
    "WikiPageListRead",
    "EvidenceRead",
    "KnowledgeClaimRead",
    "KnowledgeRelationRead",
    "WikiRelationDiscoverRequest",
    "WikiRelationDiscoverRead",
    "WikiReclassifyRequest",
    "WikiReclassifyRead",
    "WikiClassifyPreviewRead",
    "WikiRelationSuggestCandidate",
    "WikiRelationsSuggestRead",
    "WikiCommunityTopicSuggestRead",
    "WikiCommunityUpdateRequest",
    "WikiCommunityTopicUpdateRead",
    "WikiImportDraft",
    "WikiImportPreviewRequest",
    "WikiImportPreviewRead",
    "WikiImportFileParseRead",
    "WikiImportExecuteRequest",
    "WikiImportTaskRead",
    "WikiImportTaskListRead",
    "WikiImportModelRead",
    "KnowledgeConflictRead",
    "WikiConflictListRead",
    "WikiConflictDetectRequest",
    "WikiConflictDetectRead",
    "ClaimExtractRequest",
    "ClaimExtractRead",
    "WikiConflictResolveRequest",
    "StructureSuggestionRead",
    "WikiSuggestionListRead",
    "WikiSuggestionGenerateRequest",
    "WikiSuggestionGenerateRead",
    "WikiRuleRead",
    "ProcessWorkflowRead",
    "WikiRuleDryRunRequest",
    "WikiRuleConditionRead",
    "WikiRuleDryRunCaseRead",
    "WikiRuleDryRunSummaryRead",
    "WikiRuleDryRunRead",
    "WikiStructureStageRead",
    "CoverageCellRead",
    "CoverageSummaryRead",
    "CoverageUnlinkedRead",
    "CoverageGapRead",
    "CoverageRefreshRead",
    "CoverageOverviewRead",
    "ClassDomainMappingRead",
    "ClassDomainMappingCreate",
    "CoverageDomainListRead",
    "WikiChatRequest",
]
