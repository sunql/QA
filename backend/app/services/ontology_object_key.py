"""ONT-07 · **多视图统一对象标识**（列表 / 卡片 / 层级树 / 画布共用）。

一句话
------
「同一个对象，在四个视图里是**同一个键**」——前端跨视图选中、撤销连线、
定位都按这个键走 ⇒ 不再靠「显示名」匹配。

键的形状
--------
``"<kind>:<code>"``：

- ``class:<class_name>`` —— 本体类。**用类名（稳定编码）而不是数据库 id**
  ⇒ 同一对象在列表 / 卡片 / 层级树 / 画布上键恒等；也让 ONT-09 模板的
  ``code``（= ``class_name``）能直接对上（**跨包共用编码**）。
- ``object:<business_object_code>`` —— 业务对象（画布上可拖入的对象）。
- ``property:<class_name>.<property_name>`` —— 属性。
- ``join:<join_key>`` —— 物理映射边（``ontology_join.join_key`` 已是稳定键）。
- ``relation:<source>#<relationType>#<target>`` —— 语义关系边（三元组）。
- ``inheritance:<child_class_name>`` —— 继承边（键=**子**类编码 ⇒ 一个类
  只有一条继承边 ⇒ 键天然唯一）。
- ``binding:<business_object_code>`` —— 业务对象 → 本体类的绑定边。

⚠️ **同名不同编码必须可区分**：显示名（``class_alias`` / 业务对象 ``name``）
可重复 ⇒ 键里**绝不使用显示名**。这正是验收 C09「同名不同编码的对象跨视图
选择并撤销连线」要判定的那一条。

⚠️ **键是稳定编码，不是 id**：数据库 id 换环境即变（导入 / 模板往返都会变）
⇒ 用它当键会让「同一对象」在两个环境里对不上。
"""

from __future__ import annotations

#: 键的种类前缀（跨包共用 ⇒ 与 ONT-09 模板编码同口径）。
KIND_CLASS = "class"
KIND_OBJECT = "object"
KIND_PROPERTY = "property"
KIND_JOIN = "join"
KIND_RELATION = "relation"
KIND_INHERITANCE = "inheritance"
KIND_BINDING = "binding"

#: 键分隔符（``kind`` 与 ``code`` 之间）。
SEPARATOR = ":"


def classObjectKey(className: str) -> str:
    """本体类的统一对象键（四视图共用；不含显示名 ⇒ 同名可区分）。"""
    return f"{KIND_CLASS}{SEPARATOR}{className}"


def businessObjectKey(code: str) -> str:
    """业务对象的统一对象键（目录 / 卡片 / 工作台 / 画布共用 ``code``）。"""
    return f"{KIND_OBJECT}{SEPARATOR}{code}"


def propertyObjectKey(className: str, propertyName: str) -> str:
    """属性的统一对象键。"""
    return f"{KIND_PROPERTY}{SEPARATOR}{className}.{propertyName}"


def joinObjectKey(joinKey: str) -> str:
    """物理映射边的统一对象键。"""
    return f"{KIND_JOIN}{SEPARATOR}{joinKey}"


def relationObjectKey(sourceCode: str, relationType: str, targetCode: str) -> str:
    """语义关系边的统一对象键（三元组 ⇒ 有向边天然可区分）。"""
    return f"{KIND_RELATION}{SEPARATOR}{sourceCode}#{relationType}#{targetCode}"


def inheritanceObjectKey(childClassName: str) -> str:
    """继承边的统一对象键（键=子类编码 ⇒ 一个类至多一条继承边）。"""
    return f"{KIND_INHERITANCE}{SEPARATOR}{childClassName}"


def bindingObjectKey(businessObjectCode: str) -> str:
    """业务对象绑定边的统一对象键。"""
    return f"{KIND_BINDING}{SEPARATOR}{businessObjectCode}"


def objectKeyKind(objectKey: str) -> str | None:
    """取键的种类（前缀）；不是合法键 ⇒ ``None``。"""
    prefix, separator, _rest = objectKey.partition(SEPARATOR)
    if not separator or prefix not in _KNOWN_KINDS:
        return None
    return prefix


def objectKeyCode(objectKey: str) -> str | None:
    """取键的编码部分；不是合法键 ⇒ ``None``。"""
    prefix, separator, rest = objectKey.partition(SEPARATOR)
    if not separator or prefix not in _KNOWN_KINDS:
        return None
    return rest


def classCodeFromObjectKey(objectKey: str) -> str | None:
    """从统一对象键取回本体类编码（非类键 ⇒ ``None``）。"""
    if objectKeyKind(objectKey) != KIND_CLASS:
        return None
    return objectKeyCode(objectKey)


_KNOWN_KINDS = frozenset(
    {
        KIND_CLASS,
        KIND_OBJECT,
        KIND_PROPERTY,
        KIND_JOIN,
        KIND_RELATION,
        KIND_INHERITANCE,
        KIND_BINDING,
    }
)


__all__ = [
    "KIND_BINDING",
    "KIND_CLASS",
    "KIND_INHERITANCE",
    "KIND_JOIN",
    "KIND_OBJECT",
    "KIND_PROPERTY",
    "KIND_RELATION",
    "SEPARATOR",
    "bindingObjectKey",
    "businessObjectKey",
    "classCodeFromObjectKey",
    "classObjectKey",
    "inheritanceObjectKey",
    "joinObjectKey",
    "objectKeyCode",
    "objectKeyKind",
    "propertyObjectKey",
    "relationObjectKey",
]
