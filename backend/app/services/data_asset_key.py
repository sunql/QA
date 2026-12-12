"""结构化资产键（datasource / database / owner / objectType / name）。

## 为什么需要结构化键（任务书 P0-01 §T04）

旧的表级 ACL 用**裸大写表名**当身份（``normalizeTableName`` 抹掉 owner 前缀）。
后果：同一数据源里 ``PURCHASE.ORDER_DETAIL`` 与 ``FINANCE.ORDER_DETAIL``
归一后都是 ``ORDER_DETAIL`` ⇒ 「只授权 PURCHASE 的 ORDER_DETAIL」会**连带放行
FINANCE 的同名表**。这正是「裸名归一存在歧义」的根因。

本模块给出**唯一一份**资产身份定义：

- 键的组成：``datasourceId`` + ``database`` + ``owner``（Schema/Owner）+
  ``objectType``（TABLE/VIEW）+ ``name``；
- **保留方言大小写与引号语义**：未加引号的标识符按方言折叠
  （PG/MySQL→小写、Oracle→大写），**加引号则原样保留、大小写敏感**；
- 持久化用**规范化字符串**（``canonicalAssetKey``），可逆、可建唯一索引。

## 两侧拼写约定（比较口径的唯一来源）

| 侧 | ``name`` / ``owner`` 的形态 |
|---|---|
| **授权侧**（目录/授权行） | **字面拼写**（数据库里的真实对象名，原始大小写） |
| **引用侧**（SQL / 操作员输入） | **折叠到字面形态**后的结果 |

⇒ 两侧都是「数据库实际解析出的名字」⇒ 比较就是**逐字段相等**，
不需要在比较期再做大小写判断（避免两处规则漂移）。

**引用侧的折叠**由 ``foldIdentifier`` 完成：未加引号 ⇒ 按方言折叠；
加引号 ⇒ 原样保留（PG 下 ``"MyTable"`` ≠ ``mytable``）。

## 口径边界

- **纯函数层**：只依赖标准库，不 import 任何 ``app.*`` 模块（与
  ``schema_table_index`` 同款约束，避免 import 环）。
- 本模块**不**决定「某张表是否被授权」——那是执行层守卫的事；本模块只回答
  「这两个资产是不是同一个对象」。
- **对象类型**：数据字典（``ALL_TAB_COLUMNS`` / ``information_schema.columns``）
  不区分表与视图 ⇒ 目录里默认 ``UNKNOWN``。授权侧与引用侧都取 ``UNKNOWN``
  ⇒ 口径一致（不会出现「授权按 TABLE、引用按 VIEW」而误拒/误放）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final
from urllib.parse import quote, unquote

__all__ = [
    "ASSET_KEY_VERSION",
    "AssetKey",
    "OBJECT_TYPE_TABLE",
    "OBJECT_TYPE_UNKNOWN",
    "OBJECT_TYPE_VIEW",
    "canonicalAssetKey",
    "foldIdentifier",
    "parseAssetKeyReference",
    "parseCanonicalAssetKey",
    "sameAsset",
]

#: 资产键的规范版本号（写入持久化串）。变更语义时必须升版。
ASSET_KEY_VERSION: Final[str] = "v1"

#: 对象类型取值。
OBJECT_TYPE_TABLE: Final[str] = "TABLE"
OBJECT_TYPE_VIEW: Final[str] = "VIEW"
#: 数据字典不区分表/视图时的占位（两侧同源 ⇒ 口径一致）。
OBJECT_TYPE_UNKNOWN: Final[str] = "UNKNOWN"

#: 规范化串的分隔符（各段百分号编码 ⇒ 分隔符不会与内容冲突）。
_SEPARATOR: Final[str] = ":"

#: 方言 → 未加引号标识符的折叠目标大小写。
#: PG/MySQL 未加引号标识符折叠为**小写**；Oracle 折叠为**大写**。
_DIALECT_FOLD_UPPER: Final[frozenset[str]] = frozenset({"oracle"})

#: 已知方言（用于把 ``data_source.type`` 归一到折叠规则）。
KNOWN_DIALECTS: Final[frozenset[str]] = frozenset({"oracle", "mysql", "postgres", "postgresql"})


@dataclass(frozen=True)
class AssetKey:
    """一个业务数据对象的结构化身份。

    Attributes:
        datasourceId: 元数据库 ``data_source.id``。
        database: 数据库/目录名（Oracle 恒为空串；PG/MySQL 为库名）。
        owner: Schema 或 Owner（Oracle=OWNER，PG=schema，MySQL=库名）。
        objectType: ``TABLE`` / ``VIEW`` / ``UNKNOWN``。
        name: 对象名，**保留方言原始拼写**（授权侧即数据库里的真实名字）。
    """

    datasourceId: int
    database: str
    owner: str
    objectType: str
    name: str

    def withDatasource(self, datasourceId: int) -> AssetKey:
        """返回替换了数据源 id 的**新**键（不改原对象）。"""
        return AssetKey(
            datasourceId=datasourceId,
            database=self.database,
            owner=self.owner,
            objectType=self.objectType,
            name=self.name,
        )


def foldIdentifier(name: str, *, quoted: bool, dialect: str) -> str:
    """把**引用侧**标识符折叠成数据库实际解析出的字面形态。

    - 加引号 ⇒ 原样返回（大小写敏感：PG 下 ``"MyTable"`` ≠ ``mytable``）；
    - 未加引号 ⇒ PG/MySQL 折叠为小写、Oracle 折叠为大写（与数据库解析规则一致）。

    ⚠️ 只用于**引用侧**；授权侧（目录里的真实对象名）不折叠。
    """
    if quoted:
        return name
    return name.upper() if (dialect or "").strip().lower() in _DIALECT_FOLD_UPPER else name.lower()


def sameAsset(left: AssetKey, right: AssetKey) -> bool:
    """两个键是否指向**同一个**业务对象（逐字段相等）。

    两侧拼写形态已按模块 docstring 的约定归一 ⇒ 这里不做额外的大小写判断。
    """
    return (
        left.datasourceId == right.datasourceId
        and left.database == right.database
        and left.owner == right.owner
        and left.objectType == right.objectType
        and left.name == right.name
    )


def canonicalAssetKey(key: AssetKey) -> str:
    """资产键 → **规范化持久化串**。

    形如 ``v1:TABLE:THBI:ORDER_DETAIL``（各段百分号编码 ⇒ 无歧义）。
    可逆（``parseCanonicalAssetKey``），可作唯一索引列。

    ⚠️ 不含 datasourceId —— 它由授权行的 ``datasource_id`` 列承担。
    """
    parts = (
        ASSET_KEY_VERSION,
        key.objectType,
        key.database,
        key.owner,
        key.name,
    )
    return _SEPARATOR.join(quote(part, safe="") for part in parts)


def parseCanonicalAssetKey(raw: str | None) -> AssetKey | None:
    """规范化持久化串 → 资产键（不含 datasourceId）。脏值 / 版本不符 ⇒ ``None``。"""
    if not raw or not raw.strip():
        return None
    parts = raw.strip().split(_SEPARATOR)
    if len(parts) != 5:
        return None
    version, objectType, database, owner, name = parts
    if version != ASSET_KEY_VERSION:
        return None
    if objectType not in (OBJECT_TYPE_TABLE, OBJECT_TYPE_VIEW, OBJECT_TYPE_UNKNOWN):
        return None
    return AssetKey(
        datasourceId=0,
        database=unquote(database),
        owner=unquote(owner),
        objectType=objectType,
        name=unquote(name),
    )


def parseAssetKeyReference(raw: str | None, *, dialect: str) -> AssetKey | None:
    """解析「操作员手输的资产引用」→ 资产键（无 datasource / 无 database）。

    接受 ``OWNER.TABLE`` / ``"OWNER"."TABLE"`` / ``TABLE`` 三种形态；只处理
    **最后两段**（``db.owner.table`` 取 ``owner.table``，与既有三段式口径一致）。

    - ``owner`` 为空串 ⇒ 「未限定 owner」（调用方须自行解析成唯一 owner，
      否则按「歧义 ⇒ 待认领」处理）；
    - ``name`` / ``owner`` 已按方言折叠到字面形态（加引号 ⇒ 原样保留）。
    """
    if not raw or not raw.strip():
        return None
    segments = _splitQualified(raw.strip())
    if not segments or len(segments) > 3:
        return None
    name, nameQuoted = _unquoteSegment(segments[-1])
    if not name:
        return None
    owner = ""
    if len(segments) >= 2:
        owner, ownerQuoted = _unquoteSegment(segments[-2])
        if not owner:
            return None
        owner = foldIdentifier(owner, quoted=ownerQuoted, dialect=dialect)
    return AssetKey(
        datasourceId=0,
        database="",
        owner=owner,
        objectType=OBJECT_TYPE_UNKNOWN,
        name=foldIdentifier(name, quoted=nameQuoted, dialect=dialect),
    )


def _splitQualified(text: str) -> list[str]:
    """按 ``.`` 切分标识符串，但**不切开引号内**的 ``.``。

    ``"my.schema"."my.table"`` → ``['"my.schema"', '"my.table"']``。
    """
    segments: list[str] = []
    current: list[str] = []
    quoteChar: str | None = None
    for char in text:
        if quoteChar is not None:
            current.append(char)
            if char == quoteChar:
                quoteChar = None
            continue
        if char in ('"', "`"):
            quoteChar = char
            current.append(char)
            continue
        if char == ".":
            segments.append("".join(current))
            current = []
            continue
        current.append(char)
    segments.append("".join(current))
    return [segment for segment in segments if segment != ""] or []


def _unquoteSegment(segment: str) -> tuple[str, bool]:
    """去外层引号 → ``(名字, 是否带引号)``。

    支持 ``"x"`` / `` `x` `` / ``[x]``；引号不配对时按未加引号处理（保守：
    名字可能带残缺引号 ⇒ 解析不出唯一匹配 ⇒ 待认领）。
    """
    text = segment.strip()
    if len(text) >= 2:
        first = text[0]
        closing = {'"': '"', "`": "`", "[": "]"}.get(first)
        if closing is not None and text[-1] == closing:
            return text[1:-1].strip(), True
    return text, False
