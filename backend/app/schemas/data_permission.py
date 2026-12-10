"""数据表权限管理 DTO（表级授权写面 + 有效集查询）。

命名与字段口径：
- ORM/Pydantic 字段名一律 ``snake_case``（与 DB 列、JSON 契约一致，刻意偏离 PEP 8）；
- JSON 键由 ``CamelModel`` 的 ``to_camel`` 产出（``datasourceId`` / ``fullAccess`` /
  ``tableName``），前端契约据此对齐；
- 写面请求体 ``extra="forbid"``：多传字段直接 422，而不是静默丢弃（丢弃会让调用方
  以为写生效了）。

``data_permission_grant`` 表的粒度是 **主体 → 数据源 → 表**；一行 = 一个被授权的表。
全表授权（``table_name IS NULL``）是该作用域下的**唯一**一行（见服务层的 set-replace）。
"""

from __future__ import annotations

from pydantic import ConfigDict, Field

from app.domain.schemas import CamelModel


class TableGrantsPayload(CamelModel):
    """set-replace 请求体：整体替换 (主体, 数据源) 作用域内的表级授权。

    语义（与服务层一致，三者互斥）：

    - ``fullAccess=True``  ⇒ 该主体对该数据源**全表**授权（写一行 ``table_name=NULL``）；
    - ``fullAccess=False`` + ``tables=[...]`` ⇒ 逐表授权；
    - ``fullAccess=False`` + ``tables=[]``    ⇒ **清空**该作用域的表级授权
      （⚠️ 不是全表授权 —— 两者必须区分）。

    ``fullAccess=True`` 时 ``tables`` 被忽略（全表授权已覆盖任何表清单）。
    """

    model_config = ConfigDict(extra="forbid")

    datasource_id: int
    full_access: bool = False
    tables: list[str] = Field(default_factory=list)


class DataPermissionGrantRead(CamelModel):
    """授权行读模型（前端按主体分组展示授权矩阵的依据）。

    - ``table_name``：归一后的裸表名（大写）；全表授权行为 ``None``；
    - ``full_access``：该行是否为「全表授权」（``table_name IS NULL``）—— 派生字段，
      由 API 层的 ``_toGrantRead`` 从 ``table_name`` 推出（ORM 行上没有该列）。
    """

    id: int
    subject_type: str
    subject_id: int
    datasource_id: int
    table_name: str | None = None
    full_access: bool = False


class EffectiveTableAccessRead(CamelModel):
    """当前用户在某数据源上的有效表访问（USER ∪ ROLE ∪ ORGANIZATION 并集结果）。"""

    full_access: bool = False
    tables: list[str] = Field(default_factory=list)


class TableAclPayload(CamelModel):
    """数据源「表级权限开关」请求体。"""

    model_config = ConfigDict(extra="forbid")

    enabled: bool
