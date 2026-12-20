"""LLM schema 语义增强服务。"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from app.domain.schemas import CamelModel, TableSchemaRead
from app.infrastructure.llm.base_client import LlmMessage

logger = logging.getLogger(__name__)


class EnhancedColumn(CamelModel):
    name: str
    alias: str | None = None
    description: str | None = None
    enum_values: list[str] | None = None


class EnhancedTable(CamelModel):
    name: str
    alias: str | None = None
    description: str | None = None
    columns: list[EnhancedColumn]


class FilterSuggestions(CamelModel):
    exclude_patterns: list[str] = []
    exclude_tables: list[str] = []


class EnhancedSchemaResult(CamelModel):
    tables: list[EnhancedTable]
    filter_suggestions: FilterSuggestions


@dataclass(frozen=True)
class ImportLlmUsage:
    """导入增强单次逻辑调用的计量（V1.4 D04.02 / V7）。"""

    modelName: str | None = None
    promptTokens: int = 0
    completionTokens: int = 0

    @property
    def totalTokens(self) -> int:
        return self.promptTokens + self.completionTokens


def _usageFromResponse(response: object) -> ImportLlmUsage:
    """从响应提取 token/模型名（camelCase 优先，兼容 snake_case 替身）。"""
    promptTokens = int(
        getattr(response, "promptTokens", None)
        or getattr(response, "prompt_tokens", 0)
        or 0
    )
    completionTokens = int(
        getattr(response, "completionTokens", None)
        or getattr(response, "completion_tokens", 0)
        or 0
    )
    modelName = getattr(response, "modelName", None) or getattr(
        response, "model_name", None
    )
    return ImportLlmUsage(
        modelName=str(modelName) if modelName else None,
        promptTokens=promptTokens,
        completionTokens=completionTokens,
    )


class ImportLlmEnhancer:
    def __init__(self, llm_client=None) -> None:
        self._llm_client = llm_client

    async def enhance_schema(
        self,
        tables: list[TableSchemaRead],
        *,
        generate_aliases: bool = True,
        generate_descriptions: bool = True,
        detect_enums: bool = True,
        suggest_filters: bool = True,
    ) -> EnhancedSchemaResult:
        result, _usage = await self.enhance_schema_with_usage(
            tables,
            generate_aliases=generate_aliases,
            generate_descriptions=generate_descriptions,
            detect_enums=detect_enums,
            suggest_filters=suggest_filters,
        )
        return result

    async def enhance_schema_with_usage(
        self,
        tables: list[TableSchemaRead],
        *,
        generate_aliases: bool = True,
        generate_descriptions: bool = True,
        detect_enums: bool = True,
        suggest_filters: bool = True,
    ) -> tuple[EnhancedSchemaResult, ImportLlmUsage]:
        """增强并返回 ``(结果, 用量)``。

        两条失败路径仍保留已发生用量的口径：
        - LLM 调用失败 ⇒ 无响应 ⇒ zero usage；
        - LLM 调用成功但 JSON 解析失败 ⇒ **保留 usage**（钱已花掉）。
        """
        if not tables or not generate_aliases and not generate_descriptions and not detect_enums and not suggest_filters:
            return self._empty_result(tables), ImportLlmUsage()

        response: object | None = None
        try:
            response = await self._complete_llm(tables)
        except Exception as exc:
            logger.warning("LLM schema 增强失败，降级为无增强: %s", exc)
            return self._empty_result(tables), ImportLlmUsage()

        usage = _usageFromResponse(response)
        try:
            raw = getattr(response, "content", "") or ""
            data = json.loads(raw)
            return self._parse(data, tables), usage
        except Exception as exc:
            logger.warning("LLM schema 增强结果解析失败，降级为无增强: %s", exc)
            return self._empty_result(tables), usage

    async def _complete_llm(self, tables: list[TableSchemaRead]) -> object:
        if self._llm_client is None:
            raise RuntimeError("llm_client not provided")
        messages = self._build_prompt(tables)
        return await self._llm_client.complete(messages)

    async def _call_llm(self, tables: list[TableSchemaRead]) -> str:
        response = await self._complete_llm(tables)
        return response.content

    @staticmethod
    def _build_prompt(tables: list[TableSchemaRead]) -> list[LlmMessage]:
        schema = [
            {
                "name": t.table_name,
                "columns": [
                    {"name": c.column_name, "data_type": c.data_type}
                    for c in t.columns
                ],
            }
            for t in tables
        ]
        system = (
            "你是一个数据库 schema 语义理解助手。根据提供的表结构元数据："
            "1. 为每个表生成简短中文别名（2-6 字）和一句话业务描述。"
            "2. 为每个列生成中文别名（1-4 字）和简短描述。"
            "3. 识别状态/枚举字段，列出其可能取值（如无则不填）。"
            "4. 建议应该排除的日志表、临时表、系统表。"
            "输出必须是严格 JSON，不要任何额外解释。"
        )
        return [
            LlmMessage(role="system", content=system),
            LlmMessage(role="user", content=json.dumps({"tables": schema}, ensure_ascii=False)),
        ]

    def _parse(self, data: dict[str, Any], original: list[TableSchemaRead]) -> EnhancedSchemaResult:
        enhanced_by_name = {t["name"]: t for t in data.get("tables", [])}
        result_tables: list[EnhancedTable] = []
        for t in original:
            enhanced = enhanced_by_name.get(t.table_name, {})
            columns = []
            enhanced_cols = {c["name"]: c for c in enhanced.get("columns", [])}
            for c in t.columns:
                ec = enhanced_cols.get(c.column_name, {})
                columns.append(
                    EnhancedColumn(
                        name=c.column_name,
                        alias=ec.get("alias"),
                        description=ec.get("description"),
                        enum_values=ec.get("enum_values"),
                    )
                )
            result_tables.append(
                EnhancedTable(
                    name=t.table_name,
                    alias=enhanced.get("alias"),
                    description=enhanced.get("description"),
                    columns=columns,
                )
            )
        fs = data.get("filter_suggestions", {})
        return EnhancedSchemaResult(
            tables=result_tables,
            filter_suggestions=FilterSuggestions(
                exclude_patterns=fs.get("exclude_patterns", []),
                exclude_tables=fs.get("exclude_tables", []),
            ),
        )

    def _empty_result(self, tables: list[TableSchemaRead]) -> EnhancedSchemaResult:
        return EnhancedSchemaResult(
            tables=[
                EnhancedTable(
                    name=t.table_name,
                    columns=[EnhancedColumn(name=c.column_name) for c in t.columns],
                )
                for t in tables
            ],
            filter_suggestions=FilterSuggestions(),
        )
