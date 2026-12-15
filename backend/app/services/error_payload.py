"""领域异常 → 响应体的**密钥脱敏**收口（P1-07.T07）。

## 为什么要有这一层

仓内密钥**只以密文落库**、也**不进业务日志**（既有事实）。但**错误响应体**
是另一条通道：``main.py`` 与 ``tests/_testapp.py`` 的 DomainError handler 都把
``exc.detail`` **原样**回传给前端，而 ``LlmClientError(detail=str(exc))`` 里装
的是**上游异常原文** —— 上游原文可能带请求 URL，凭据写在 endpoint 的
userinfo / query 里时就会随错误详情回显。

⇒ 在**唯一的错误序列化边界**统一脱敏：生产 app 与测试 app 共用本函数，
避免"生产脱敏、测试不脱敏"的口径分叉（仓内 ``statusForError`` 已因同样的
分叉踩过坑）。

## 脱敏口径

- ``message`` / ``detail``：抹掉已知形态的明文密钥（``sk-`` 前缀串）与 URL
  里的凭据（userinfo / ``api_key=`` 一类 query 参数）。
- ``details``：逐个脱敏字符串值（结构化字段名保留，便于前端分流）。

**不改**异常类型与状态码映射 —— 只改"发给用户的那份文本"。
"""

from __future__ import annotations

from typing import Any

from app.domain.exceptions import DomainError
from app.infrastructure.security.redaction import redactSecrets


def redactErrorText(text: str | None) -> str | None:
    """脱敏一段错误文本（``None`` 原样返回）。"""
    if text is None:
        return None
    return redactSecrets(text)


def redactErrorDetails(details: Any) -> Any:
    """脱敏 ``details`` 里的字符串值（非字符串值原样保留）。"""
    if not isinstance(details, dict):
        return details
    return {
        key: redactSecrets(value) if isinstance(value, str) else value
        for key, value in details.items()
    }


def redactDomainError(exc: DomainError) -> tuple[str | None, str | None, Any]:
    """领域异常 → ``(message, detail, details)``（均已脱敏）。

    用法（生产 app 与测试 app 统一）::

        message, detail, details = redactDomainError(exc)
    """
    return (
        redactErrorText(getattr(exc, "message", None)),
        redactErrorText(getattr(exc, "detail", None)),
        redactErrorDetails(getattr(exc, "details", None)),
    )
