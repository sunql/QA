"""角色码「逗号串 ↔ 列表」互转（纯函数，零依赖）。

存储口径：``data_source.visible_roles`` / ``menu_config.roles`` 都是**逗号分隔
字符串**（VARCHAR）；DTO 口径是 ``list[str]``（JSON 数组，CamelModel 输出 camelCase）。

本模块是这两个纯函数的 **SSOT**：
- ``app/models/home_favorite.py`` re-export（brief 契约：
  ``app.models.home_favorite.parse_role_codes`` / ``join_role_codes``）；
- ``app/domain/schemas.py`` 的 DTO before-validator 用它做 ``str → list`` 归一；
- ``app/services/datasource_service.py`` 的写路径用它做 ``list → str`` 归一。

放在 ``app/domain/``（而不是 ORM 模块）是为了让 DTO 层与 service 层都能引用
而**不产生循环依赖**：``app.domain.schemas`` 若反向 import ``app.models.*``，
会与 ``app.domain.models`` 末尾的 re-export 形成环。

⚠️ 语义边界（**当前刻意不做**）：
- **不去重**：``["a", "a"]`` → ``"a,a"``（保留调用方原样，避免悄悄改语义）；
- **不转义元素内逗号**：``["a,b"]`` → ``"a,b"``（会被读回成两个角色）。
  这两件事需与 T3（可见性判定）/ T9（前端多选）统一口径后再定，勿在此处自作主张。
"""

from __future__ import annotations

from collections.abc import Sequence

__all__ = [
    "join_role_codes",
    "parse_role_codes",
]


def parse_role_codes(value: str | None) -> list[str]:
    """逗号分隔角色码 → 去空白列表（空 ⇒ []）。

    - ``None`` / ``""`` ⇒ ``[]``
    - ``"admin, user ,"`` ⇒ ``["admin", "user"]``（去空白、丢空段）
    """
    if not value:
        return []
    return [part.strip() for part in value.split(",") if part.strip()]


def join_role_codes(codes: Sequence[str] | None) -> str | None:
    """角色码列表 → 逗号分隔串（空/None ⇒ None，即「全员可见」）。

    - ``None`` / ``[]`` / ``["", "  "]`` ⇒ ``None``（写库即 NULL = 全员可见）
    - ``["admin", "user"]`` ⇒ ``"admin,user"``
    """
    if not codes:
        return None
    parts = [code.strip() for code in codes if code and code.strip()]
    if not parts:
        return None
    return ",".join(parts)
