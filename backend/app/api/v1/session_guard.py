"""会话归属守卫（route 层共享，P0-08 收紧）。

事实源见 ``session_ownership_service``：登记表 ∪ ``session_message.user_id``。
语义（替代旧版 fail-open）：

- **admin** 放行 —— 排障需要跨用户视角；只要该会话**不属于管理员本人**
  （含历史无主：有正文但解析不出归属者），一律以 ``SESSION_ACCESS`` 写审计
  （T05「管理员依批准范围访问并记录审计」；P0-09 T03「无主正文需要显式权限
  与审计」）。**但治理通道只读**（D06 / V1.3）：管理员**不得**往他人 / 无主
  会话写内容 —— 那会让归属变成「混合所有者」，把原属主锁死（自己也读不到
  自己的会话），并让无主会话永久失去回填 / 认领路径。
- **公共示例副本**（``session_ownership.is_public``）**按操作区分**（P0-09 T03）：
  读（含导出）放行 —— 副本本身就是独立 sessionId + 脱敏内容，不含原件引用；
  写 / 删除 / 续问**一律拒绝** —— 想接着问必须先复制为个人副本
  （``POST /sessions/{sessionId}/fork``），否则公共材料会被任意用户改写或删掉。
- 有记录但**归属者为空**（历史无主）⇒ **拒绝**；不再自动认领给当前访问者。
- 有记录且存在**多个不同归属者**（冲突 / 混合所有者）⇒ **拒绝**。
- 归属者唯一且等于当前用户 ⇒ 放行。
- **完全没有任何记录**（全新会话）⇒ 读取路径放行（不存在即空结果）；
  写路径（``claim=True``）先原子认领再放行，并发只产生一个归属。
  认领暴露的归属者不是当前用户 ⇒ 拒绝（另一个并发请求先到）。

拒绝统一在加载正文、继承上下文、调用模型、生成文件、删除台账**之前**发生；
detail 为中性文案，不回显归属者 / 标题 / 费用 / 附件地址。
"""

from __future__ import annotations

import logging

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.dependencies import CurrentUser
from app.infrastructure.database import getSessionFactory
from app.services.messages_zh import (
    MSG_PUBLIC_EXAMPLE_READ_ONLY,
    MSG_SESSION_ADMIN_WRITE_FORBIDDEN,
    MSG_SESSION_AUDIT_UNAVAILABLE,
    MSG_SESSION_NOT_OWNED,
)
from app.services.session_ownership_service import (
    claimSessionOwnership,
    loadSessionOwnershipFacts,
)

logger = logging.getLogger(__name__)

#: 管理员跨用户访问的审计实体类型（AuditLog.entity_type）。
_AUDIT_ENTITY_SESSION = "session"
_AUDIT_ACTION_SESSION_ACCESS = "SESSION_ACCESS"


def _isAdmin(user: CurrentUser) -> bool:
    return "admin" in (user.roles or [])


async def _auditAdminSessionAccess(
    sessionId: str, adminUserId: str, ownerUserId: str | None
) -> bool:
    """记录管理员跨用户访问，返回是否写入成功。

    默认 best-effort：审计写失败只记日志，不阻断对**有主**会话的排障。
    **无主**会话是例外 —— 那里「管理员可读」的唯一依据就是这条审计，调用方
    在 ``ownerUserId is None`` 且写入失败时按 fail-closed 拒绝（见调用点）。

    用独立短会话 commit：本函数在请求入口执行，读端点没有后续 commit，
    复用请求会话会导致审计行随请求结束被回滚。
    """
    from app.domain.models import AuditLog

    try:
        factory = getSessionFactory()
        async with factory() as ownSession:
            ownSession.add(
                AuditLog(
                    entity_type=_AUDIT_ENTITY_SESSION,
                    entity_id_str=sessionId,
                    action=_AUDIT_ACTION_SESSION_ACCESS,
                    actor=adminUserId,
                    before_json={"ownerUserId": ownerUserId},
                    after_json={"adminUserId": adminUserId},
                )
            )
            await ownSession.commit()
        return True
    except Exception:  # noqa: BLE001 - 审计失败不改变授权结论，但必须留痕
        logger.exception(
            "管理员会话访问审计写入失败 session=%s admin=%s",
            sessionId,
            adminUserId,
        )
        return False


async def assertSessionOwnership(
    session: AsyncSession,
    sessionId: str,
    user: CurrentUser,
    *,
    claim: bool = False,
    write: bool = False,
    copy: bool = False,
    statusCode: int = status.HTTP_403_FORBIDDEN,
    detail: str = MSG_SESSION_NOT_OWNED,
) -> None:
    """会话不属于当前用户时抛指定状态码；历史无主 / 冲突一律拒绝。

    Args:
        claim: 写入口（chat / doc_qa / wiki_qa）传 True。仅当会话完全没有任何
            记录且登记表无行时执行原子认领；读路径保持只读。
            ``claim=True`` 蕴含 ``write=True``（老调用点无需改动）。
        write: 该入口会**新增 / 删除 / 重写**会话内容（删除历史、续问等），
            因此受「公共示例只读」约束（P0-09 T03）。``write=True`` 本身
            **不**触发认领。D06 起**管理员的写也被拒**（非本人独占的会话）：
            治理通道只读 —— 写入会把归属变成混合所有者并锁死原属主。
        copy: 复制入口（fork）传 True。复制口径比读更严 —— 仅公共副本或
            **唯一拥有者是本人**的会话可复制；管理员能读他人 / 无主会话用于
            排障，但复制会生成一份自己名下的会话，丢失来源可信度 ⇒ 拒绝。
    """
    if not sessionId:
        return
    isWrite = write or claim
    facts = await loadSessionOwnershipFacts(session, sessionId)

    if facts.is_public:
        # 公共示例：读（含导出 / 复制）放行；写 / 删 / 续问必须先 fork。
        if isWrite:
            raise HTTPException(
                status_code=statusCode, detail=MSG_PUBLIC_EXAMPLE_READ_ONLY
            )
        return

    if _isAdmin(user):
        # 管理员跨用户访问留痕：只要不是**本人独占**（含历史无主、混合归属 ——
        # 管理员曾往他人会话里写过内容时 owners 会变成 {他人, 管理员}），就写
        # 一条 SESSION_ACCESS；无主会话没有可作为 ownerRef 的归属者时记 None。
        isSoleOwner = facts.owners == {user.userId}
        if (facts.has_records or facts.registry_owner is not None) and not isSoleOwner:
            ownerRef = (
                facts.registry_owner
                or (sorted(facts.owners)[0] if facts.owners else None)
            )
            auditOk = await _auditAdminSessionAccess(
                sessionId, user.userId, ownerRef
            )
            if not auditOk and ownerRef is None:
                # 无主正文：管理员可读的**唯一**依据就是这条审计 ⇒ 写不进去不放行。
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=MSG_SESSION_AUDIT_UNAVAILABLE,
                )
            if isWrite:
                # D06（V1.3）：治理通道**只读**。
                #
                # 管理员一旦往他人 / 无主会话写内容，该会话的归属就变成「混合
                # 所有者」（owners = {原属主, 管理员}）⇒ 冲突态下**原属主自己**
                # 也读不到自己的会话（详情 / 复制 / 续问 / 导出全 403）⇒ 归属者
                # 被一次治理排障锁死；无主会话则永久失去回填 / 认领路径（既成
                # 混合态，回填分类恒为 conflict）。
                #
                # 与 ``copy`` 口径同源（复制会生成自己名下的会话、丢失来源可信度
                # ⇒ 拒绝）：治理排障只需**读**；真要接着问，先复制成个人副本
                # （但复制对管理员同样关闭 ⇒ 管理员用自己的会话复现即可）。
                #
                # 拒绝前**先写审计**：跨用户访问尝试本身必须留痕（V13-01）。
                raise HTTPException(
                    status_code=statusCode, detail=MSG_SESSION_ADMIN_WRITE_FORBIDDEN
                )
        if copy and facts.has_records and not isSoleOwner:
            raise HTTPException(status_code=statusCode, detail=detail)
        return

    if not facts.has_records and facts.registry_owner is None:
        if not claim:
            # 全新/不存在会话：存在空结果语义由 endpoint 自己处理。
            return
        owner = await claimSessionOwnership(sessionId, user.userId)
        if owner != user.userId:
            raise HTTPException(status_code=statusCode, detail=detail)
        return

    if facts.isConflicting:
        # 多归属者：可能是跨渠道复用 sessionId 或历史注入，无法确定影响范围。
        raise HTTPException(status_code=statusCode, detail=detail)
    if not facts.owners:
        # 有记录但无任何归属（历史无主）：隔离，不自动认领。
        raise HTTPException(status_code=statusCode, detail=detail)
    if user.userId not in facts.owners:
        raise HTTPException(status_code=statusCode, detail=detail)
