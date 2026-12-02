"""通用字典配置 DTO（2026-12-02）。"""

from __future__ import annotations

from pydantic import Field

from app.domain.schemas import CamelModel


class DictionaryItemRead(CamelModel):
    """字典项读视图（camelCase JSON 别名由 CamelModel 自动生成）。"""

    id: int
    dict_type: str
    item_code: str
    item_name: str
    sort_order: int
    enabled: bool
    remark: str | None


class DictionaryItemCreate(CamelModel):
    """字典项新增 payload。

    item_code 规范：``^[A-Za-z0-9_]{1,30}$``（30 上限对齐
    ``document_catalog.document_type`` 的 varchar(30)）。前导允许小写——
    service 落库前统一 strip+upper 规范化。
    """

    item_code: str = Field(
        min_length=1,
        max_length=30,
        # 容忍首尾空白（service 落库前 strip+upper 规范化），主体字符集
        # [A-Za-z0-9_]；锚定防止「A-B」这类含非法字符的值借 search 语义漏过。
        pattern=r"^\s*[A-Za-z0-9_]{1,30}\s*$",
    )
    item_name: str = Field(min_length=1, max_length=128)
    sort_order: int = Field(default=0, ge=0, le=99999)
    remark: str | None = Field(default=None, max_length=2000)


class DictionaryItemUpdate(CamelModel):
    """字典项更新 payload：code 不可改（防引用断裂）。"""

    item_name: str | None = Field(default=None, min_length=1, max_length=128)
    sort_order: int | None = Field(default=None, ge=0, le=99999)
    enabled: bool | None = None
    remark: str | None = Field(default=None, max_length=2000)


class DictionaryItemList(CamelModel):
    """字典项列表信封。"""

    items: list[DictionaryItemRead]
