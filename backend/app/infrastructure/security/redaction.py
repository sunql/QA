"""密钥脱敏：把明文密钥从**将要外发**的文本里抹掉（P1-07.T07）。

## 为什么需要

仓内密钥**只以密文落库**、也**不进日志**（既有事实，见
``Harness/changes/2026-12-15-p1-07-batch2/baseline.md``）。但**错误详情**
是另一条通道：``LlmClientError(detail=str(exc))`` 会把上游异常原文带进

- 服务端日志（``logger.warning`` 打印 ``exc.message``）；
- **HTTP 响应体的 ``detail`` 字段**（``main.py`` 的 DomainError handler
  直接回传 ``exc.detail``）。

上游异常原文里可能带**请求 URL**。若运维把凭据写进了 endpoint 的
userinfo 或 query（``https://user:pass@host/v1?api_key=sk-xxx``），
它就会随错误详情回显给前端。

⇒ 两条防线：

1. ``redactSecret``：已知明文密钥 ⇒ 逐字替换为 ``***``；
2. ``redactUrlSecrets``：URL 里的 userinfo 与常见凭据 query 参数 ⇒ 抹掉。

两者都**只改文本**，不改异常类型与调用契约。
"""

from __future__ import annotations

import re

#: 替换占位符（不泄漏长度信息之外的东西）。
REDACTION_PLACEHOLDER = "***"

#: URL userinfo（``https://user:pass@host/...``）。
_URL_USERINFO_PATTERN = re.compile(r"(?P<scheme>[a-zA-Z][\w+.-]*://)[^/\s@]+@")

#: URL 里常见的凭据 query 参数（大小写不敏感）。
_URL_SECRET_QUERY_PATTERN = re.compile(
    r"(?i)(?P<key>[?&](?:api[_-]?key|access[_-]?token|key|secret|password|passwd)"
    r"=)(?P<value>[^&\s\"'<>]+)"
)

#: 常见的「裸密钥」形态（``sk-`` 前缀 / 长十六进制串）。
_BARE_SECRET_PATTERN = re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b")


def redactSecret(text: str | None, *secrets: str | None) -> str:
    """把已知明文密钥从文本里抹掉（**返回新字符串**，不改入参）。

    密钥长度 < 4 时**不抹**——太短的串（如 "abc"）会误伤正常文本。
    """
    if not text:
        return "" if text is None else text
    result = text
    for secret in secrets:
        if not secret or len(secret) < 4:
            continue
        result = result.replace(secret, REDACTION_PLACEHOLDER)
    return result


def redactUrlSecrets(text: str | None) -> str:
    """抹掉 URL 里的 userinfo 与凭据 query 参数。"""
    if not text:
        return "" if text is None else text
    result = _URL_USERINFO_PATTERN.sub(r"\g<scheme>" + REDACTION_PLACEHOLDER + "@", text)
    result = _URL_SECRET_QUERY_PATTERN.sub(
        r"\g<key>" + REDACTION_PLACEHOLDER, result
    )
    return result


def redactSecrets(text: str | None, *secrets: str | None) -> str:
    """组合脱敏：已知明文密钥 + URL 凭据 + 裸 ``sk-`` 形态密钥。"""
    result = redactSecret(text, *secrets)
    result = redactUrlSecrets(result)
    return _BARE_SECRET_PATTERN.sub(REDACTION_PLACEHOLDER, result)
