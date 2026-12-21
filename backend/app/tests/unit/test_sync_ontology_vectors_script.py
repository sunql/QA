"""seed 后本体向量回填脚本的单测（**不连 Milvus、不连 PG、不调 embedding**）。

覆盖脚本的纯逻辑部分：
- 生产写目标闸门（``default`` 必须显式 ``--allow-prod``）；
- 摘要抽取（缺字段补 0、只回传计数不回传实体内容）；
- 人读摘要的失败告警口径（**失败数 > 0 时必须说「集合已建但向量不全 ⇒ 召回仍是降级态」**，
  否则运维会以为「跑完了就恢复了」）。

⚠️ import 路径必须是 ``scripts.sync_ontology_vectors``（包内导入）。
"""

from __future__ import annotations

from typing import Any

import pytest

from scripts import sync_ontology_vectors as sov


class Test写目标闸门:
    def test_生产库默认拒绝(self) -> None:
        with pytest.raises(SystemExit) as exc:
            sov.resolveTargetDb("default", allowProdWrite=False)
        assert "allow-prod" in str(exc.value)

    def test_拒绝文案必须提示本地也要显式放行(self) -> None:
        """本地 compose 与生产 compose 同服务名同库名 ⇒ 操作者只能自己核对实例。

        拒绝文案若不说明这点 ⇒ 本地开发者会以为闸门误判而绕过闸门。
        """
        with pytest.raises(SystemExit) as exc:
            sov.resolveTargetDb("default", allowProdWrite=False)
        assert "本地" in str(exc.value)
        assert "host:port" in str(exc.value)

    def test_生产库显式放行(self) -> None:
        assert sov.resolveTargetDb("default", allowProdWrite=True) == "default"

    def test_测试库免optin(self) -> None:
        assert sov.resolveTargetDb("qa_test", allowProdWrite=False) == "qa_test"

    def test_空库名归一为生产库并被拒(self) -> None:
        with pytest.raises(SystemExit):
            sov.resolveTargetDb("", allowProdWrite=False)


class Test摘要抽取:
    def test_缺字段补零(self) -> None:
        summary = sov.summarize({"totalClasses": 46})
        assert summary["totalClasses"] == 46
        assert summary["syncedCount"] == 0
        assert summary["failedPropertyCount"] == 0

    def test_只回传计数不回传实体内容(self) -> None:
        """失败详情可能含类名/描述 ⇒ 不进摘要（避免进部署日志）。"""
        summary = sov.summarize(
            {"totalClasses": 2, "failures": [{"className": "供应商", "error": "boom"}]}
        )
        assert "failures" not in summary
        assert set(summary) == set(sov.SUMMARY_FIELDS)

    def test_负值透传用于dry_run的未统计标记(self) -> None:
        summary = sov.summarize({"missingCount": -1})
        assert summary["missingCount"] == -1


class Test人读摘要:
    def _summary(self, **overrides: Any) -> dict[str, Any]:
        base = {field: 0 for field in sov.SUMMARY_FIELDS}
        base.update(overrides)
        return base

    def test_无失败时报成功(self) -> None:
        text = sov.renderSummary(self._summary(syncedCount=26), dryRun=False)
        assert "✅ 无失败" in text
        assert "⚠️" not in text

    def test_有失败时必须点明召回仍是降级态(self) -> None:
        """关键口径：跑完脚本 ≠ 恢复召回（向量不全就还是降级）。"""
        text = sov.renderSummary(self._summary(failedPropertyCount=3), dryRun=False)
        assert "⚠️" in text
        assert "召回仍是降级态" in text
        assert "1024" in text  # 维度提示

    def test_类与属性失败都要计入失败总数(self) -> None:
        text = sov.renderSummary(
            self._summary(failedCount=2, failedPropertyCount=3), dryRun=False
        )
        assert "有 5 条失败" in text

    def test_dry_run标注不生成向量(self) -> None:
        text = sov.renderSummary(self._summary(), dryRun=True)
        assert "dry-run" in text
