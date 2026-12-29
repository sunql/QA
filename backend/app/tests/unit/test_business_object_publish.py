"""业务对象发布指针与状态派生单元测试（UI-B03 · V1.3 · 迁移 0234）。

覆盖：
- **唯一映射表**：``semantic_release.status`` → 对外卡片状态（不新造生命周期）；
- 未知状态字面量 ⇒ **未知保持未知**（不回落成「已发布」）；
- manifest 里业务对象编码的提取（去重 / 容错 / 结构异常）。
"""

from __future__ import annotations

import pytest

from app.domain.enums import SemanticReleaseStatus
from app.services.business_object_publish import (
    PUBLISH_STATUS_BY_RELEASE_STATUS,
    PublishInfo,
    derivePublishStatus,
    manifestBusinessObjectCodes,
)


class TestDerivePublishStatus:
    """状态派生：**唯一**映射表。"""

    def test_active_maps_to_published(self) -> None:
        assert derivePublishStatus(SemanticReleaseStatus.ACTIVE.value) == "PUBLISHED"

    def test_archived_maps_to_archived(self) -> None:
        assert derivePublishStatus(SemanticReleaseStatus.ARCHIVED.value) == "ARCHIVED"

    def test_validated_maps_to_pending(self) -> None:
        assert derivePublishStatus(SemanticReleaseStatus.VALIDATED.value) == "PENDING"

    def test_draft_maps_to_draft(self) -> None:
        assert derivePublishStatus(SemanticReleaseStatus.DRAFT.value) == "DRAFT"

    def test_mapping_covers_every_release_status(self) -> None:
        """映射表必须覆盖 ``SemanticReleaseStatus`` 的**全部**取值。

        新增发布状态而忘了补映射 ⇒ 对象会被静默读成「未知」⇒ 这里钉住。
        """
        for status in SemanticReleaseStatus:
            assert status.value in PUBLISH_STATUS_BY_RELEASE_STATUS, (
                f"发布状态 {status.value} 缺少对外映射"
            )

    def test_unknown_status_stays_unknown(self) -> None:
        """未知状态 ⇒ 未知（**不**回落成「已发布」，也**不**吞掉原文）。"""
        assert derivePublishStatus("SOMETHING_NEW") is None

    def test_none_status_stays_unknown(self) -> None:
        assert derivePublishStatus(None) is None


class TestPublishInfo:
    def test_default_is_unknown(self) -> None:
        info = PublishInfo()
        assert info.status is None
        assert info.releaseId is None
        assert info.releaseVersion is None


class TestManifestBusinessObjectCodes:
    def test_reads_codes_in_order(self) -> None:
        manifest = {
            "businessObjects": [
                {"code": "SUPPLIER"},
                {"code": "MATERIAL"},
            ]
        }
        assert manifestBusinessObjectCodes(manifest) == ["SUPPLIER", "MATERIAL"]

    def test_deduplicates_preserving_order(self) -> None:
        manifest = {
            "businessObjects": [
                {"code": "SUPPLIER"},
                {"code": "SUPPLIER"},
                {"code": "MATERIAL"},
            ]
        }
        assert manifestBusinessObjectCodes(manifest) == ["SUPPLIER", "MATERIAL"]

    @pytest.mark.parametrize(
        "manifest",
        [
            None,
            {},
            {"businessObjects": None},
            {"businessObjects": "not-a-list"},
            {"businessObjects": ["not-a-dict"]},
            {"businessObjects": [{"code": ""}]},
            {"businessObjects": [{"code": 123}]},
            {"businessObjects": [{"noCode": "x"}]},
            "not-a-dict",
        ],
    )
    def test_malformed_manifest_yields_empty_list(self, manifest: object) -> None:
        """结构异常 ⇒ 空列表（**不抛异常**：发布写路径不能被快照噪声打断）。"""
        assert manifestBusinessObjectCodes(manifest) == []
