"""领域异常层次结构。

每个异常携带用户友好的 message 与可选 detail。服务层捕获底层异常并转换为领域异常。
"""

from __future__ import annotations

from typing import Any


class DomainError(Exception):
    """所有领域异常的基类。

    ``details`` 携带结构化数据（如状态流转的 from/to/allowed），由全局 handler
    透传到响应体（``getattr(exc, "details", None)``）。纯附加字段，既有调用方
    不传即为 None，行为不变。
    """

    def __init__(
        self,
        message: str,
        *,
        detail: str | None = None,
        details: dict | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail
        self.details = details


class ConfigError(DomainError):
    """配置缺失或非法。"""


class NotFoundError(DomainError):
    """资源不存在。"""


class ConflictError(DomainError):
    """资源冲突（唯一约束 / 业务规则不允许重复等）。"""


class ValidationError(DomainError):
    """输入校验失败（领域规则层面）。

    Phase 6.5 扩展：details 携带结构化数据（如供应商名歧义候选列表），
    由全局 handler 透传到 422 响应体。与 detail（str，折叠展示用）互不影响。
    """

    def __init__(
        self,
        message: str,
        *,
        detail: str | None = None,
        details: dict | None = None,
    ) -> None:
        super().__init__(message, detail=detail)
        self.details = details


class LlmClientError(DomainError):
    """LLM 调用失败。

    tokens 携带已消耗的 (promptTokens, completionTokens)（流式失败时为部分用量，
    post-response 处理失败时为已读取的响应 usage；其它失败场景通常为 None）——
    失败路径也是计量路径（核心约束 #3，`chat-service-assessment.md` §15 末尾第 3 项），
    调用方用 `consumedTokens()` 取回。`consumedTokens` 取值优先级：
    `LlmClientError.tokens` > `retryGenTokens`（携带通道）。
    """

    def __init__(
        self,
        message: str,
        *,
        provider: str | None = None,
        detail: str | None = None,
        tokens: tuple[int, int] | None = None,
    ) -> None:
        super().__init__(message, detail=detail)
        self.provider = provider
        self.tokens = tokens


class NoAvailableModelError(DomainError):
    """无可用的模型（全部被熔断或停用）。"""


class SqlSafetyError(DomainError):
    """SQL 未通过安全校验。"""

    def __init__(self, message: str, *, sql: str | None = None, detail: str | None = None) -> None:
        super().__init__(message, detail=detail)
        self.sql = sql


class DataSourceError(DomainError):
    """数据源连接或执行失败。"""


class TableAclUnavailable(DomainError):
    """表级 ACL 判定不可用 ⇒ **fail-closed**（映射 503，绝不静默放行）。

    两类来源：读授权失败（元数据库不可用/查询出错）、SQL 方言解析失败
    （``sqlglot`` 不认识该方言或 SQL 本身无法解析）。解析失败时**不得**
    返回空表集 —— 空集在守卫语义里等于「没有引用任何表」⇒ 放行越权。
    """


class OntologyError(DomainError):
    """本体操作失败。"""


class KnowledgeScopeError(DomainError):
    """**权限口径（scope）解析失败** ⇒ 调用方必须 **fail-closed**。

    为什么单独一类（V1.3 A01 代码审查 HIGH-2/M3）：
    scope 是**授权口径**的来源；它解析不出来时，**回落旧检索口径**等于
    「跳过域级授权再查一次」= **fail-open** ⇒ 越权面。
    ⇒ 调用方（入口适配层）必须区分这一类错误：**空结果 + 降级标记**，
    **不许**回落旧路径。
    """


class ChartRenderError(DomainError):
    """图表渲染失败。"""


class Nl2SqlError(DomainError):
    """自然语言转 SQL 失败（重试耗尽或无有效 SQL）。

    tokens 携带各次尝试累计消耗的 (promptTokens, completionTokens)，
    供模型降级审计行如实计量已消耗的 token。
    """

    def __init__(
        self,
        message: str,
        *,
        detail: str | None = None,
        tokens: tuple[int, int] | None = None,
        lastPlan: Any | None = None,
    ) -> None:
        super().__init__(message, detail=detail)
        self.tokens = tokens
        self.lastPlan = lastPlan


class MilvusError(DomainError):
    """Milvus 向量检索/存储失败。"""


class PermissionDeniedError(DomainError):
    """权限不足（owner 不匹配 + 非 admin 角色）。

    Phase 4.5 governance hardening：当前仅用于 KpiCatalogService 写入路径，
    后续可扩展到其他实体的 PUT/DELETE 检查。
    """


class TableAccessDenied(PermissionDeniedError):
    """SQL 引用了未授权的业务表（表级数据权限，spec §15）。

    继承 ``PermissionDeniedError`` ⇒ ``statusForError`` 恒映射 **403**。
    ``details`` 携带 ``code=TABLE_ACCESS_DENIED`` / ``datasourceId`` / 表名列表，
    便于前端按错误码分流与排障；**不含** SQL 原文（避免把查询内容回显给无权方）。
    """

    def __init__(
        self, message: str, *, datasourceId: int, tables: list[str]
    ) -> None:
        self.datasourceId = datasourceId
        self.tables = tuple(tables)
        super().__init__(
            message,
            details={
                "code": "TABLE_ACCESS_DENIED",
                "datasourceId": datasourceId,
                "tables": list(self.tables),
            },
        )


class AuthFailedError(DomainError):
    """登录 / 认证失败（feat-user-auth，2026-09-20）。

    统一文案防枚举：登录失败（用户名不存在 / 密码错 / 账号禁用）均抛此错，
    HTTP 层统一映射 401 + ``MSG_INVALID_CREDENTIALS``。
    """


class BusinessObjectGraphLabelMismatchError(ValidationError):
    """graph_label 与 header_class.class_name 不一致 (Phase 4.4)。

    基类取 ValidationError（写时业务规则校验 → 422）；本代码库无 BusinessRuleError。
    """

    def __init__(self, code: str, graph_label: str, class_name: str) -> None:
        super().__init__(
            f"业务对象 {code} 的 graph_label={graph_label!r} 与 "
            f"本体类 class_name={class_name!r} 不一致"
        )
        self.code = code
        self.graph_label = graph_label
        self.class_name = class_name


# ---------------------------------------------------------------------------
# feat-feature-rule-config (Phase 9): Feature Rule DTO + exceptions
# ---------------------------------------------------------------------------


class DataSourceInactiveError(ConflictError):
    """数据源已停用（is_active=false）仍被消费链路显式引用（C 方案 fail-closed）。"""


class InternalInvariantError(DomainError):
    """服务端不变式被破坏（**不是**用户输入问题 ⇒ 映射 5xx，而非 400）。

    典型场景：结果装配时三态计数不自洽。用户看到 400 会以为参数写错，
    实际是服务端口径出错 ⇒ 必须走 5xx，避免把内部缺陷伪装成调用方错误。
    """


class FeatureRuleNotFoundError(NotFoundError):
    """Feature rule 不存在（spec §9.2）。"""


class FeatureRuleVersionConflictError(ConflictError):
    """Feature rule 乐观锁版本冲突（spec §9.2）。"""

    def __init__(self, message: str, *, current_version: int) -> None:
        super().__init__(message)
        self.current_version = current_version
        self.details = {"current_version": current_version}


class FeatureRuleReferencingError(ConflictError):
    """Feature rule 被外部引用，无法删除（spec §9.2）。"""

    def __init__(self, message: str, *, referencing: list[str]) -> None:
        super().__init__(message)
        self.referencing = referencing
        self.details = {"referencing": referencing}


class FeatureRuleValidationError(ValidationError):
    """Feature rule 业务校验失败（spec §9.2）。"""


class LLMUnavailableError(DomainError):
    """LLM 服务不可用（spec §9.2 + §7.3）。"""


class NoModelForCapabilityError(LLMUnavailableError):
    """没有满足**能力契约**的模型（P1-07.T02/T04）。

    跨能力不降级 ⇒ Chat 请求只允许在 chat 能力池里选；池子为空时**快速失败**
    并给出明确提示（不降级到 embedding/rerank 模型，也不静默 500）。

    继承 ``LLMUnavailableError`` ⇒ ``statusForError`` 恒映射 **503**，
    ``classifyError`` 归 DOMAIN ⇒ 文案走 passthrough 直达用户。
    """


class ControlledDataModelDenied(PermissionDeniedError):
    """受控数据不得路由到未授权的**外部**模型（P1-07.T03）。

    继承 ``PermissionDeniedError`` ⇒ ``statusForError`` 恒映射 **403**，
    ``classifyError`` 归 PERMISSION ⇒ 文案走 passthrough 直达用户。

    ``details`` 携带 ``code=CONTROLLED_DATA_MODEL_DENIED`` / 模型名 / 数据源 id，
    **不含**任何密钥或业务数据内容。
    """

    def __init__(
        self,
        message: str,
        *,
        modelName: str,
        datasourceId: int | None = None,
    ) -> None:
        super().__init__(message)
        self.details = {
            "code": "CONTROLLED_DATA_MODEL_DENIED",
            "modelName": modelName,
            "datasourceId": datasourceId,
        }


# ---------------------------------------------------------------------------
# feat-wiki-dedup (P1): 内容重复
# ---------------------------------------------------------------------------


class DuplicatePageError(ConflictError):
    """同 ``page_id`` 且 ``content_hash`` 相同 —— 确证是同一份知识的重跑。

    刻意继承 ``ConflictError``：如果它意外逃到 API 层，``statusForError`` 仍给出
    409（语义正确）。但**导入路径必须单独 catch 它**（catch 在 ``ConflictError``
    之前），否则它会被当成失败计数 —— 那正是 P1 要修的分类学错误。
    """

    def __init__(self, message: str, *, page_id: str) -> None:
        super().__init__(message)
        self.page_id = page_id


def statusForError(exc: DomainError) -> int:
    """领域异常 → HTTP 状态码（**唯一**映射源）。

    生产 app（``main.py``）与测试 app（``tests/_testapp.py``）共用此函数。
    此前两处各写一份，``LLMUnavailableError`` 只在生产那份里有 → 测试断言
    503 而测试 app 实际返回 400，断言与真实行为脱节。
    """
    if isinstance(exc, NotFoundError):
        return 404
    if isinstance(exc, ConflictError):
        return 409
    if isinstance(exc, ValidationError):
        # 一并覆盖子类 BusinessObjectGraphLabelMismatchError /
        # FeatureRuleValidationError 等
        return 422
    if isinstance(exc, AuthFailedError):
        return 401
    if isinstance(exc, PermissionDeniedError):
        return 403
    if isinstance(exc, TableAclUnavailable):
        # 授权读取/方言解析失败 ⇒ fail-closed（spec §15：503 TABLE_ACL_UNAVAILABLE）
        return 503
    if isinstance(exc, LLMUnavailableError):
        return 503
    # P1-04 C4：受控查询的授权判定 / 数据源 / 快照完整性不可用 ⇒ 503 fail-closed
    # （本地 import 避免 exceptions ↔ controlled_query_schemas 顶层循环）。
    from app.domain.controlled_query_schemas import ControlledQueryUnavailableError

    if isinstance(exc, ControlledQueryUnavailableError):
        return 503
    if isinstance(exc, InternalInvariantError):
        # 服务端不变式破坏：不是调用方的参数错误 ⇒ 5xx（此前落 400 误导用户）。
        return 500
    return 400
