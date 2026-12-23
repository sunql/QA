"""告警与端点**脱敏**（OPS-02）——「告警无密码、连接串和敏感正文」的落点。

本模块是 OPS-02 唯一的脱敏实现；``app/services/service_status_service.py`` 的
私有 ``_sanitizeEndpoint`` 已改为转调这里（行为逐字不变），避免两份实现漂移。

三类泄漏都要堵：

1. **URL 内嵌凭据** —— ``http://user:pass@host:19530`` ⇒ 剥掉 userinfo；
2. **查询串 / 键值对里的密钥** —— ``?api_key=secret``、``password=xxx``、
   ``token=xxx``、``secret=xxx``、``Authorization: Bearer xxx``；
3. **业务敏感正文** —— 探针异常原文可能含表名/连接串/文档正文 ⇒ 只保留
   固定长度的**摘要**，不原文透传。

脱敏是**幂等**的：对已脱敏文本再跑一次结果不变（便于对「响应里不该出现
密钥」做集合相等型断言）。
"""

from __future__ import annotations

import re

#: 端点/正文摘要的最大长度（超出截断）。
MAX_SANITIZED_LENGTH = 200

#: ``key=value`` 形态的敏感键（值一律替换为 ``<redacted>``）。
#: ⚠️ 负向前瞻 ``(?!\\s*<redacted>)``：已脱敏的值**不再**被当成待脱敏项 ⇒
#: 脱敏幂等，且 :func:`containsSecretLike` 不会把 ``password=<redacted>``
#: 误判成「仍含密钥」。
_SECRET_KEY_PATTERN = re.compile(
    r"(?i)\b(pass(?:word|wd)?|secret|token|api[_-]?key|access[_-]?key|"
    r"authorization|credential|private[_-]?key)\b\s*[:=]\s*(?!\s*<redacted>)\S+"
)

#: ``Authorization: Bearer <token>`` / ``Bearer <token>``。
_BEARER_PATTERN = re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._\-]+")

#: 形如 ``scheme://user:pass@host`` 的 userinfo（含无 scheme 形态）。
_USERINFO_PATTERN = re.compile(r"(?i)\b([a-z][a-z0-9+.\-]*://)?[^\s/:@]+:[^\s/@]+@")

#: PostgreSQL / MySQL 连接串前缀（整体作废）。
_CONNECTION_STRING_PATTERN = re.compile(
    r"(?i)\b(?:postgresql|postgres|mysql|mariadb|oracle|mssql|redis|mongodb)"
    r"(?:\+\w+)?://[^\s]+"
)


def sanitizeEndpoint(endpoint: str) -> str:
    """脱敏端点：剥除 URL 内嵌凭据（userinfo）与查询/片段参数。

    兼容带 scheme（``http://user:pass@host:port``）与无 scheme
    （``user:pass@host:port``）两种形态；查询串可能携带 ``api_key`` 等密钥，
    一并剥除。
    """
    stripped = endpoint.split("?", 1)[0].split("#", 1)[0]
    schemeIdx = stripped.find("://")
    authStart = schemeIdx + 3 if schemeIdx != -1 else 0
    authEnd = stripped.find("/", authStart)
    if authEnd == -1:
        authEnd = len(stripped)
    authority = stripped[authStart:authEnd]
    at = authority.rfind("@")
    if at == -1:
        return stripped
    return stripped[:authStart] + authority[at + 1 :] + stripped[authEnd:]


def sanitizeText(text: str) -> str:
    """脱敏自由文本（异常详情 / 告警正文）。

    顺序固定：连接串 → Bearer → key=value → userinfo。幂等。
    """
    result = _CONNECTION_STRING_PATTERN.sub("<redacted-connection-string>", text)
    result = _BEARER_PATTERN.sub("Bearer <redacted>", result)
    result = _SECRET_KEY_PATTERN.sub(lambda m: f"{m.group(1)}=<redacted>", result)
    result = _USERINFO_PATTERN.sub(lambda m: (m.group(1) or "") + "<redacted>@", result)
    return result


def sanitizeHost(value: str) -> str:
    """只保留 ``host:port``（去 scheme / userinfo / path / 查询串）。

    报告与告警里**不放连接串**：只放主机名与端口，运维足以定位，
    而 DSN（库名/用户名/参数）不会外泄。
    """
    if not value:
        return ""
    stripped = value.split("?", 1)[0].split("#", 1)[0]
    if "://" in stripped:
        stripped = stripped.split("://", 1)[1]
    if "@" in stripped:
        stripped = stripped.rsplit("@", 1)[1]
    stripped = stripped.split("/", 1)[0]
    return stripped


def summarize(text: str, *, maxLength: int = MAX_SANITIZED_LENGTH) -> str:
    """脱敏 + 截断（超长正文只留摘要，不原文透传）。"""
    cleaned = sanitizeText(text)
    if len(cleaned) <= maxLength:
        return cleaned
    return cleaned[:maxLength] + "…"


def containsSecretLike(text: str) -> bool:
    """自检：文本里是否仍残留密钥/连接串形态（供守卫测试断言）。"""
    return bool(
        _SECRET_KEY_PATTERN.search(text)
        or _BEARER_PATTERN.search(text)
        or _CONNECTION_STRING_PATTERN.search(text)
        or _USERINFO_PATTERN.search(text)
    )
