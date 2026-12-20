"""生成 ONT-06 脱敏演示素材：制度 PDF v1/v2 + Excel 附表 v1/v2。

内容只说明逾期判定口径，不虚构任何处罚；不含真实组织/供应商/订单敏感正文。
产物：`fixtures/ont06_policy_v1.pdf` / `ont06_policy_v2.pdf` /
`ont06_appendix_v1.xlsx` / `ont06_appendix_v2.xlsx` + `fixture-versions.json`。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
FIXED_DT = datetime(2026, 12, 1, 0, 0, 0)

PAGES: dict[str, list[list[str]]] = {
    "v1": [
        [
            "采购订单逾期判定制度（脱敏演示版） v1",
            "生效日期：2026-12-01（工厂当地日期）",
            "第一条 本制度仅说明逾期判定口径，不虚构或规定任何处罚。",
            "第二条 承诺到货日期早于工厂当地当天，且未交数量大于 0 的订单行，判定为逾期。",
            "第三条 未交数量 = 订单数量 - 净收货数量（最低为 0）；净收货扣减冲销。",
        ],
        [
            "第四条 承诺到货日期为空的订单行，列为日期异常，不计入逾期。",
            "第五条 已关闭订单行不纳入统计；不同计量单位不直接加总。",
        ],
    ],
    "v2": [
        [
            "采购订单逾期判定制度（脱敏演示版） v2",
            "生效日期：2026-12-15（工厂当地日期）",
            "第一条 本制度仅说明逾期判定口径，不虚构或规定任何处罚。",
            "第二条 承诺到货日期早于工厂当地当天（按日比较），且未交数量大于 0 的订单行，判定为逾期。",
            "第三条 未交数量 = 订单数量 - 净收货数量（最低为 0）；净收货扣减冲销。",
        ],
        [
            "第四条 承诺到货日期为空的订单行，列为日期异常，不计入逾期。",
            "第五条 已关闭订单行不纳入统计；不同计量单位不直接加总。",
            "第六条（v2 修订）净收货按来源、组织、订单号、行号汇总后再关联订单行。",
        ],
    ],
}

APPENDIX_ROWS = [
    ("样本", "组织", "订单行", "供应商", "承诺日", "订单量", "收货", "未交", "状态"),
    ("D1", "A", "PO01-10", "甲", "2026-12-13", 100, "40+30", 30, "逾期"),
    ("D2", "A", "PO01-20", "甲", "2026-12-14", 50, "10", 40, "未逾期"),
    ("D3", "A", "PO02-10", "乙", "2026-12-12", 60, "60", 0, "已交齐"),
    ("D4", "A", "PO03-10", "乙", "", 20, "0", 20, "日期异常"),
    ("D5", "B", "PO01-10", "甲", "2026-12-12", 100, "20", 80, "逾期"),
    ("D6", "A", "PO04-10", "乙", "2026-12-11", 80, "60-10", 30, "逾期"),
    ("D7", "A", "PO05-10", "乙", "2026-12-10", 20, "0", 0, "已关闭排除"),
]


def _buildPdf(version: str) -> Path:
    target = FIXTURES / f"ont06_policy_{version}.pdf"
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    pdf = canvas.Canvas(str(target), invariant=1)
    pdf.setTitle(f"ONT-06 policy {version}")
    pdf.setAuthor("ont06-fixture")
    for lines in PAGES[version]:
        y = 800
        for index, line in enumerate(lines):
            pdf.setFont("STSong-Light", 14 if index == 0 else 11)
            pdf.drawString(50, y, line)
            y -= 28
        pdf.showPage()
    pdf.save()
    return target


def _buildXlsx(version: str, effective: str) -> Path:
    target = FIXTURES / f"ont06_appendix_{version}.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "逾期明细"
    for rowIndex, row in enumerate(APPENDIX_ROWS, start=1):
        for columnIndex, value in enumerate(row, start=1):
            ws.cell(row=rowIndex, column=columnIndex, value=value)
    ws.cell(row=10, column=1, value="版本")
    ws.cell(row=10, column=2, value=version)
    ws.cell(row=11, column=1, value="生效日")
    ws.cell(row=11, column=2, value=effective)
    wb.properties.created = FIXED_DT
    wb.properties.modified = FIXED_DT
    wb.active = 0
    wb.save(target)
    return target


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main() -> int:
    FIXTURES.mkdir(parents=True, exist_ok=True)
    pdfV1 = _buildPdf("v1")
    pdfV2 = _buildPdf("v2")
    xlsxV1 = _buildXlsx("v1", "2026-12-01")
    xlsxV2 = _buildXlsx("v2", "2026-12-15")
    manifest = {
        "sanitized": True,
        "note": "内容仅说明逾期判定口径，不虚构处罚；无真实敏感正文。",
        "timezone": "Asia/Shanghai（工厂当地日期）",
        "documents": {
            "policyV1": {
                "file": pdfV1.name,
                "sha256": _sha256(pdfV1),
                "version": "v1",
                "effectiveDate": "2026-12-01",
                "locator": {
                    "page": 1,
                    "section": "第二条",
                    "text": "承诺到货日期早于工厂当地当天，且未交数量大于 0 的订单行，判定为逾期。",
                },
            },
            "policyV2": {
                "file": pdfV2.name,
                "sha256": _sha256(pdfV2),
                "version": "v2",
                "effectiveDate": "2026-12-15",
                "locator": {
                    "page": 1,
                    "section": "第二条",
                    "text": "承诺到货日期早于工厂当地当天（按日比较），且未交数量大于 0 的订单行，判定为逾期。",
                },
                "diff": "第二条增补『按日比较』；第六条新增净收货按来源/组织/订单号/行号汇总。",
            },
            "appendixV1": {
                "file": xlsxV1.name,
                "sha256": _sha256(xlsxV1),
                "version": "v1",
                "effectiveDate": "2026-12-01",
                "locator": {
                    "sheet": "逾期明细",
                    "cells": {"B2": "A", "C2": "PO01-10", "E2": "2026-12-13", "H2": 30},
                },
            },
            "appendixV2": {
                "file": xlsxV2.name,
                "sha256": _sha256(xlsxV2),
                "version": "v2",
                "effectiveDate": "2026-12-15",
                "locator": {
                    "sheet": "逾期明细",
                    "cells": {"B10": "v2", "B11": "2026-12-15"},
                },
            },
        },
    }
    (FIXTURES / "fixture-versions.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
