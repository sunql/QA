"""作业指导书模板配置快照（P0-04.T03：复用 WorkbookTemplate 配置实体）。

落点复用既有 ``document_parse_run.coverage`` JSONB 的**新增键**
``workbookConfig``（零迁移；不污染 coverage 既有字段）。语义：

- 显式选择（人工重分配 ``REASSIGNED``）永远优先；
- 新解析 run 在模板配置实体**未变更**（configVersion 一致）时继承；
- 配置已变更 ⇒ ``CONFLICT`` 待人工确认，不自动套用旧/新模板；
- 同一 run 上的旧自动任务晚到不得覆盖已持久化的显式配置（X01）。

``configVersion`` 由模板行的语义字段计算（定位词组 / 列映射 / 行带规则 /
图号正则 / enabled），不含时间戳——同配置重复跑版本稳定。
"""

from __future__ import annotations

import hashlib
import json
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.document_pipeline_models import (
    PARSE_STATUS_READY,
    DocumentParseRun,
    WorkbookTemplate,
)
from app.services.workbook_association import identifyTemplate
from app.services.workbook_association_specs import MATCHED

logger = logging.getLogger(__name__)

WORKBOOK_CONFIG_KEY = "workbookConfig"
SOURCE_AUTO = "AUTO"
SOURCE_REASSIGNED = "REASSIGNED"
SOURCE_INHERITED = "INHERITED"
SOURCE_CONFLICT = "CONFLICT"
RESOLUTION_CONFLICT = "CONFIG_CONFLICT"
EXPLICIT_SOURCES = frozenset({SOURCE_REASSIGNED})


def templateConfigVersion(template: WorkbookTemplate) -> str:
    """模板配置实体 → 稳定版本指纹（语义字段，不含 id/时间戳）。"""
    payload = {
        "templateKey": template.template_key,
        "templateName": template.template_name,
        "locatePhrases": list(template.locate_phrases or []),
        "columnMap": template.column_map,
        "stepBandRule": template.step_band_rule,
        "figurePattern": template.figure_pattern,
        "enabled": bool(template.enabled),
    }
    encoded = json.dumps(
        payload, sort_keys=True, ensure_ascii=False, default=str
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()[:32]


def readWorkbookConfig(run: DocumentParseRun | None) -> dict | None:
    if run is None:
        return None
    coverage = run.coverage if isinstance(run.coverage, dict) else {}
    config = coverage.get(WORKBOOK_CONFIG_KEY)
    return dict(config) if isinstance(config, dict) else None


def buildWorkbookConfig(
    template: WorkbookTemplate,
    *,
    source: str,
    extra: dict | None = None,
) -> dict:
    config: dict[str, Any] = {
        "templateKey": template.template_key,
        "configVersion": templateConfigVersion(template),
        "source": source,
        "updatedAt": datetime.now(UTC).isoformat(),
    }
    if extra:
        config.update(extra)
    return config


def applyWorkbookConfig(run: DocumentParseRun, config: dict) -> None:
    """不可变更新 coverage（新 dict）并写回 run。"""
    current = run.coverage if isinstance(run.coverage, dict) else {}
    updated = dict(current)
    updated[WORKBOOK_CONFIG_KEY] = dict(config)
    run.coverage = updated


async def findPreviousWorkbookConfig(
    session: AsyncSession,
    *,
    versionId: int,
    beforeRunId: int,
) -> tuple[dict, int] | None:
    """同版本更早 READY run 的模板配置（按 run id 倒序最近一条）。"""
    rows = list(
        (
            await session.execute(
                select(DocumentParseRun)
                .where(
                    DocumentParseRun.version_id == versionId,
                    DocumentParseRun.id != beforeRunId,
                    DocumentParseRun.id < beforeRunId,
                    DocumentParseRun.quality_status == PARSE_STATUS_READY,
                )
                .order_by(DocumentParseRun.id.desc())
                .limit(20)
            )
        ).scalars()
    )
    for row in rows:
        config = readWorkbookConfig(row)
        if config and config.get("templateKey"):
            return config, row.id
    return None


async def findTemplateByKey(
    session: AsyncSession, templateKey: str
) -> WorkbookTemplate | None:
    return (
        (
            await session.execute(
                select(WorkbookTemplate).where(
                    WorkbookTemplate.template_key == templateKey
                )
            )
        )
        .scalars()
        .first()
    )


@dataclass(frozen=True)
class TemplateResolution:
    """模板选择解析结果（显式优先 / 兼容继承 / 冲突待确认 / 自动识别）。"""

    status: str
    template: WorkbookTemplate | None
    source: str | None
    config: dict | None
    score: float = 0.0
    candidates: list[tuple[str, float]] = field(default_factory=list)
    conflictDetail: dict | None = None


def _byKey(templates: list[WorkbookTemplate], key: str | None) -> WorkbookTemplate | None:
    if not key:
        return None
    return next((item for item in templates if item.template_key == key), None)


async def resolveTemplateForRun(
    session: AsyncSession,
    *,
    run: DocumentParseRun,
    versionId: int,
    blocks: list[Any],
    templates: list[WorkbookTemplate],
    explicitKey: str | None,
) -> TemplateResolution:
    """按「显式 > 同 run 已固化 > 兼容继承 > 自动识别」解析模板配置。"""
    if explicitKey is not None:
        selected = _byKey(templates, explicitKey)
        if selected is None:
            return TemplateResolution(
                status="TEMPLATE_NOT_FOUND",
                template=None,
                source=None,
                config=None,
            )
        return TemplateResolution(
            status=SOURCE_REASSIGNED,
            template=selected,
            source=SOURCE_REASSIGNED,
            config=buildWorkbookConfig(selected, source=SOURCE_REASSIGNED),
        )

    currentConfig = readWorkbookConfig(run)
    if currentConfig and currentConfig.get("source") in EXPLICIT_SOURCES:
        selected = _byKey(templates, currentConfig.get("templateKey"))
        if selected is not None:
            if currentConfig.get("configVersion") == templateConfigVersion(selected):
                return TemplateResolution(
                    status=currentConfig.get("source") or SOURCE_REASSIGNED,
                    template=selected,
                    source=currentConfig.get("source") or SOURCE_REASSIGNED,
                    config=dict(currentConfig),
                )
            detail = {
                "status": RESOLUTION_CONFLICT,
                "templateKey": currentConfig.get("templateKey"),
                "previousConfigVersion": currentConfig.get("configVersion"),
                "currentConfigVersion": templateConfigVersion(selected),
                "reason": "explicit_config_changed",
            }
            conflictConfig = {
                **currentConfig,
                "source": SOURCE_CONFLICT,
                "updatedAt": datetime.now(UTC).isoformat(),
                "previousConfigVersion": detail["previousConfigVersion"],
                "currentConfigVersion": detail["currentConfigVersion"],
            }
            return TemplateResolution(
                status=RESOLUTION_CONFLICT,
                template=None,
                source=SOURCE_CONFLICT,
                config=conflictConfig,
                conflictDetail=detail,
            )

    previous = await findPreviousWorkbookConfig(
        session, versionId=versionId, beforeRunId=run.id
    )
    if previous is not None:
        previousConfig, previousRunId = previous
        previousKey = str(previousConfig.get("templateKey") or "")
        selected = _byKey(templates, previousKey)
        currentVersion = (
            templateConfigVersion(selected) if selected is not None else None
        )
        if (
            selected is not None
            and previousConfig.get("configVersion") == currentVersion
        ):
            return TemplateResolution(
                status=SOURCE_INHERITED,
                template=selected,
                source=SOURCE_INHERITED,
                config=buildWorkbookConfig(selected, source=SOURCE_INHERITED),
            )
        detail = {
            "status": RESOLUTION_CONFLICT,
            "templateKey": previousKey,
            "previousConfigVersion": previousConfig.get("configVersion"),
            "currentConfigVersion": currentVersion,
            "previousRunId": previousRunId,
            "reason": "template_config_changed",
        }
        conflictConfig = {
            **previousConfig,
            "source": SOURCE_CONFLICT,
            "updatedAt": datetime.now(UTC).isoformat(),
            "previousConfigVersion": detail["previousConfigVersion"],
            "currentConfigVersion": detail["currentConfigVersion"],
        }
        return TemplateResolution(
            status=RESOLUTION_CONFLICT,
            template=None,
            source=SOURCE_CONFLICT,
            config=conflictConfig,
            conflictDetail=detail,
        )

    identification = identifyTemplate(blocks, templates)
    if identification.status == MATCHED and identification.template is not None:
        return TemplateResolution(
            status=MATCHED,
            template=identification.template,
            source=SOURCE_AUTO,
            config=buildWorkbookConfig(
                identification.template, source=SOURCE_AUTO
            ),
            score=identification.score,
            candidates=list(identification.candidates),
        )
    return TemplateResolution(
        status=identification.status,
        template=None,
        source=None,
        config=None,
        score=identification.score,
        candidates=list(identification.candidates),
    )
