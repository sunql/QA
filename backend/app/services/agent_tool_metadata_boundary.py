"""Agent 工具层的**元数据库边界**（spec §5.4）：只允许查平台自有表。

⚠️ **边界的作用面**（2026-12-09 复审 F1 修正）：本边界**只约束
``agent_tools_nl2sql.dispatch_tool_call`` 这个 API 面**（直接调用方 / 未来可能的
API 调用方）。**生产活路径**（``agent_runtime_service._dispatchSingleTool``）
的 ``execute_sql`` 被**先拦截**，改走业务库 adapter（``executor.execute_read_only``）
⇒ 活路径上的表级边界是 **Task 3 的执行层守卫**
（``app/services/data_access_guard.assertTablesAllowed``，接在
``business_db_pool`` 两个 ``execute_read_only`` 实现体首行）。本模块**不是**
活路径上的唯一防线，只是 API 面的第二道闸。

元数据库（``qa_metadata``）是平台自有数据（本体 / 治理 / 文档索引）；业务数据
一律走业务库 adapter。业务表在元数据库里的 **seed 副本**（``PORDER`` /
``BPSUPPLIER`` / ``PORDERQ``）不是 ORM 模型 ⇒ 天然不在白名单 ⇒ 拒绝
（``TABLE_NOT_IN_DATASOURCE``）。⚠️ 这些副本将在 **Task 5** 从元数据库**物理
迁走**（独立业务库 ``qa_business``）；本边界在那之后仍是 API 面的兜底闸。

白名单 = ``Base.metadata`` 建模的平台表（全大写）**减去含凭据的表**（见
``CREDENTIAL_OWN_TABLES``）—— 平台自有 ≠ 可让 Agent 读：``users`` 存口令哈希、
``data_source`` 存加密口令、``embedding_provider`` / ``llm_config`` 存加密
API Key，让 Agent ``SELECT * FROM users`` 等于把凭据摘要喂给 LLM。
"""

from __future__ import annotations

import logging
import re

from app.domain.exceptions import TableAclUnavailable
from app.domain.models import Base
from app.services.data_table_keys import extractReferencedTables

log = logging.getLogger(__name__)

#: **含凭据的平台表** —— 即便属于「元数据库自有表」也不得进入 Agent 白名单。
#: 逐一核对 ``Base.metadata`` 的列后确定（凭据列 = 口令 / 密钥 / 令牌）：
#:
#: - ``USERS``：``password_hash``（bcrypt 摘要）
#: - ``USER_SESSIONS``：``jti``（会话令牌标识）
#: - ``DATA_SOURCE``：``password_encrypted``（业务库加密口令）
#: - ``EMBEDDING_PROVIDER`` / ``LLM_CONFIG``：``api_key_encrypted``
#: - ``EVALUATION_REPORT_SHARE``：``share_token``（对外分享令牌）
#: - ``DOCUMENT_PROCESSING_JOB``：``lease_token``（作业租约令牌）
#: - ``SYSTEM_CONFIG``：自由键值配置表（值域不受约束 ⇒ 可能被写入部署敏感项）
#: - ``ONT05_INTENT``（V1.4 ONT-05）：``claim_token``（原子抢占凭据 ⇒ 命中
#:   ``_token$`` 探测器）；隔离沙箱账本，同样不得进入 Agent 可查白名单
#:
#: 守卫测试 ``test_agent_tool_acl.py::test_credential_tables_cover_every_credential_column``
#: 用 ``CREDENTIAL_COLUMN_MARKERS`` 反查「还有没有别的含凭据列的表没进本清单」
#: ⇒ 新表加凭据列 ⇒ 测试红。
CREDENTIAL_OWN_TABLES: frozenset[str] = frozenset({
    "USERS",
    "USER_SESSIONS",
    "DATA_SOURCE",
    "EMBEDDING_PROVIDER",
    "LLM_CONFIG",
    "EVALUATION_REPORT_SHARE",
    "DOCUMENT_PROCESSING_JOB",
    "SYSTEM_CONFIG",
    "ONT05_INTENT",
})

#: **凭据列**的列名特征（守卫测试的探测器）。刻意只认真正的凭据形态：
#: 口令 / 密钥 / 凭据 / 令牌。**不认** ``content_hash`` / ``idempotency_key`` /
#: ``entity_key`` / ``prompt_tokens`` 这类同名不同义的列（否则守卫会误报成
#: 「几十张表都要禁」，清单随即失去意义）。
CREDENTIAL_COLUMN_MARKERS: tuple[re.Pattern[str], ...] = (
    re.compile(r"password", re.IGNORECASE),
    re.compile(r"passwd", re.IGNORECASE),
    re.compile(r"secret", re.IGNORECASE),
    re.compile(r"api[_-]?key", re.IGNORECASE),
    re.compile(r"credential", re.IGNORECASE),
    re.compile(r"(?:private|access|signing)[_-]?key", re.IGNORECASE),
    re.compile(r"_token$", re.IGNORECASE),
    re.compile(r"^jti$", re.IGNORECASE),
)


#: **含用户内容 / 授权配置的平台表** —— 没有凭据列，但同样**不得**让 Agent 读。
#:
#: - ``SESSION_MESSAGE``：用户会话正文（对话内容）
#: - ``AUDIT_LOG``：审计流水
#: - ``DATA_PERMISSION_GRANT``：表级授权表本身（授权配置不该从 Agent 侧被读走）
#:
#: ⚠️ 这一组**没有凭据列**，所以不会被 ``CREDENTIAL_COLUMN_MARKERS`` 反查覆盖
#: ⇒ 靠本清单显式登记；新增同类表时须一并加进来。
SENSITIVE_OWN_TABLES: frozenset[str] = frozenset({
    "SESSION_MESSAGE",
    "AUDIT_LOG",
    "DATA_PERMISSION_GRANT",
})


class MetadataTableNotAllowed(Exception):
    """元数据库边界拒绝：引用了不可查的表，或 SQL 无法解析（fail-closed）。

    ``reason`` 供服务端日志区分两种拒绝（"表不在白名单" vs "SQL 无法解析"）；
    **不进 LLM 侧载荷**（LLM 侧只看统一的 ``TABLE_NOT_IN_DATASOURCE``）。
    """

    def __init__(
        self, tables: frozenset[str], *, reason: str = "table_not_allowed"
    ) -> None:
        self.tables: tuple[str, ...] = tuple(sorted(tables))
        self.reason = reason
        super().__init__(
            "元数据库 Agent 工具只允许查询平台自有表；拒绝: " + ", ".join(self.tables)
        )


def metadataOwnTables() -> frozenset[str]:
    """元数据库**可被 Agent 查询**的表 = ORM 平台表 − 含凭据的表 − 含敏感内容的表。

    本地 seed 的 ``PORDER`` / ``BPSUPPLIER`` 等业务表副本不是 ORM 模型
    ⇒ 天然不在白名单；新增平台表只要进 ``Base.metadata`` 即自动获批
    （除非它含凭据 —— 那就要显式进 ``CREDENTIAL_OWN_TABLES``）。

    ⚠️ **不缓存**：``Base.metadata`` 会随模型模块被 import 而增长，缓存可能把
    「只加载了一半的表集」冻结下来（白名单随之缺表 ⇒ 误拒）。141 张表的
    集合运算成本可忽略。
    """
    return (
        frozenset(name.upper() for name in Base.metadata.tables)
        - CREDENTIAL_OWN_TABLES
        - SENSITIVE_OWN_TABLES
    )


def assertMetadataTableAllowed(sql: str) -> None:
    """校验 SQL 只引用元数据库可查表；否则抛 ``MetadataTableNotAllowed``。

    元数据库（qa_metadata）是平台自有数据（本体/治理/文档索引）；业务数据
    一律走业务库 adapter（那里有 §7 的执行层表级守卫）。元数据库是 PG，方言
    固定 ``postgres``。

    **解析失败 ⇒ 同样按拒绝处理**（``reason="sql_parse_failed"``）：解析不出来
    就不可能证明它只引用了白名单表 ⇒ fail-closed，绝不回落成放行。异常形态
    在此收敛成**一种**（``MetadataTableNotAllowed``），调用方因此只有一条
    结构化错误路径（``{"error": "TABLE_NOT_IN_DATASOURCE"}``）。
    """
    try:
        referenced = extractReferencedTables(sql, "postgres")
    except TableAclUnavailable as exc:
        log.warning("元数据库边界：SQL 无法解析，拒绝执行（fail-closed）：%s", exc)
        raise MetadataTableNotAllowed(frozenset(), reason="sql_parse_failed") from exc
    denied = referenced - metadataOwnTables()
    if denied:
        raise MetadataTableNotAllowed(denied)
