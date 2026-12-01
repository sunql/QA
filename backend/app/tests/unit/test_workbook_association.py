"""模板识别 + 关联提取纯函数单测（批 2b-iii-b Task 3）。

夹具按 V0.2 §4.1-4.3 的真实版式压缩列位构造（列字母不重要，**相对栏目
结构与合并语义**才是被测对象）：定位词组、步骤编号列+合并范围、检验栏、
图号（步骤文字 ∪ 绘图层）、制品常见缺陷栏、页脚页码。

契约要点（Task 4 消费）：
- ``steps``/``inspections`` 的字段名 = ORM 列名（snake_case）+ ``source``
  附加定位块；``source`` 含 ``sheet``/``row_start``/``row_end``，Task 4 按
  ``(sheet, row_start)`` 找回批 2b-ii 的行块 id。
- ``relations`` 用 ``graphic_index``（入参顺序）+ ``graphic_ref``
  （sheet/cellRange/objectId）双键引用证据，Task 4 任选其一解析为
  ``graphic_evidence.id``；``step_index`` 引用 ``steps`` 下标。
"""

from __future__ import annotations

from types import SimpleNamespace

from app.services.document_parser import TextBlock
from app.services.workbook_association import (
    AssociationExtract,
    AssociationResult,
    TemplateSpec,
    associateLayout,
    identifyTemplate,
)

# ---------------------------------------------------------------------------
# 夹具构造（表块 = 批 2b-ii adapters 的 table 块形状；字段名 snake_case）
# ---------------------------------------------------------------------------


def _col(n: int) -> str:
    letters = ""
    while n > 0:
        n, remainder = divmod(n - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def _range(r0: int, c0: int, r1: int, c1: int) -> str:
    return f"{_col(c0)}{r0}:{_col(c1)}{r1}"


def _merged(rangeText: str, value: str = "") -> dict:
    return {"range": rangeText, "topLeftValue": value}


def _tableBlock(
    sheet: str,
    header: list[str],
    rows: list[list[str]],
    *,
    merged: list[dict] | None = None,
    topRow: int = 1,
    visible: bool = True,
) -> dict:
    width = max([len(header)] + [len(row) for row in rows])
    lastRow = topRow + len(rows)
    locator = {
        "sheet": sheet,
        "cellRange": _range(topRow, 1, lastRow, width),
        "rowStart": topRow,
        "rowEnd": lastRow,
        "visible": visible,
    }
    return {
        "block_type": "table",
        "text": "",
        "locator": locator,
        "table_data": {
            "header": header,
            "rows": rows,
            "mergedRegions": merged or [],
            "truncated": False,
            "rowsExpanded": True,
        },
    }


def _template(
    key: str,
    phrases: list[str],
    *,
    name: str | None = None,
    enabled: bool = True,
) -> TemplateSpec:
    return TemplateSpec(
        template_key=key,
        template_name=name or key,
        locate_phrases=tuple(phrases),
        column_map=None,
        step_band_rule=None,
        figure_pattern=None,
        enabled=enabled,
    )


STAMPING_TEMPLATE = _template(
    "stamping", ["作业顺序", "图片说明", "控制重点"], name="冲压"
)
INJECTION_TEMPLATE = _template(
    "injection", ["操作步骤", "制品常见缺陷"], name="注塑"
)
ASSEMBLY_TEMPLATE = _template(
    "assembly_packaging",
    ["工步内容", "工序特性规范", "控制方法", "反应计划"],
    name="装配包装",
)


# ---------------------------------------------------------------------------
# 冲压版式（V0.2 §4.1）
# ---------------------------------------------------------------------------


def _stampingBlocks() -> list[dict]:
    header = [
        "作业顺序", "", "图片说明", "", "控制重点",
        "实物对比照片", "", "模具名称",
    ]
    rows = [
        # r2-r3: 步骤 1（A2:B3 合并；控制重点 E2；图片说明 C2:D3）
        ["1、将上工序零件放于模具型腔内", "", "冲压前", "", "对准定位销", "", "", "成型翻边模"],
        ["", "", "", "", "", "", "", ""],
        # r4: 步骤 2
        ["2、按下启动开关冲压零件", "", "冲压后", "", "注意：禁止扔抛零件", "", "", ""],
        # r5: 空行
        ["", "", "", "", "", "", "", ""],
        # r6: 检验栏表头
        ["特性类别", "检验项目", "工序特性规范/执行标准", "样本容量", "检验频率", "负责人", "反应计划", "质量记录"],
        # r7: 合法检验项
        ["产品特性", "零件外观", "无明显压痕", "1件", "100件/次", "操作工", "标识/隔离", "检验记录表"],
        # r8: 缺检验项目（关键字段缺失）
        ["产品特性", "", "目视", "1件", "100件/次", "操作工", "标识/隔离", "检验记录表"],
    ]
    merged = [
        _merged("A1:B1", "作业顺序"),
        _merged("C1:D1", "图片说明"),
        _merged("F1:G1", "实物对比照片"),
        _merged("A2:B3", "1、将上工序零件放于模具型腔内"),
        _merged("C2:D3", "冲压前"),
        _merged("A4:B4", "2、按下启动开关冲压零件"),
        _merged("C4:D4", "冲压后"),
        # 前后对照图区（工序级证据）：F2:G5
        _merged("F2:G5", "冲压前"),
        # 检验项明细纵向合并：A7:A8 / C7:C8（B 列不合并 ⇒ r8 真缺检验项目）
        _merged("A7:A8", "产品特性"),
        _merged("C7:C8", "无明显压痕"),
    ]
    return [_tableBlock("OP20", header, rows, merged=merged)]


# ---------------------------------------------------------------------------
# 注塑版式（V0.2 §4.2）
# ---------------------------------------------------------------------------


def _injectionBlocks(
    sheet: str = "AA版",
    fifthStepText: str = "图5：将产品放到电子秤上称取重量，每箱抽取30PCS",
    *,
    includeDefectGraphics: bool = True,
) -> list[dict]:
    header = ["操作步骤", "", "", "制品常见缺陷"]
    rows = [
        ["图1：产品图。", "", "", ""],
        ["图2：机械手将产品取出。", "", "", ""],
        [fifthStepText, "", "", ""],
        # 材料/工艺 metadata 行
        ["工序名称", "注塑", "工序号", "0070"],
        ["干燥温度", "130℃-140℃", "", ""],
        # 变更履历区（同表内，单独证据）
        ["更改版本号", "更改日期", "更改内容", "", ""],
        ["AA", "2024.06.18", "初版", "", ""],
    ]
    merged = [
        _merged("A1:B1", "操作步骤"),
        _merged("D1:E1", "制品常见缺陷"),
        _merged("A2:B2", "图1：产品图。"),
        _merged("A3:B3", "图2：机械手将产品取出。"),
        _merged("A4:B4", fifthStepText),
        _merged("D2:E7", ""),  # 右侧缺陷区（一条 NG 可多图）
    ]
    return [_tableBlock(sheet, header, rows, merged=merged)]


def _injectionGraphics(sheet: str = "AA版") -> list[dict]:
    return [
        {"sheet_name": sheet, "cell_range": "A2", "object_id": "1", "extracted_text": "图1", "media_key": "m1"},
        {"sheet_name": sheet, "cell_range": "B3", "object_id": "2", "extracted_text": "图2", "media_key": "m2"},
        {"sheet_name": sheet, "cell_range": "B4", "object_id": "3", "extracted_text": "图5", "media_key": "m3"},
        # E245 重复图5：绘图层第二条图5 —— 必须与上一条共存，不覆盖
        {"sheet_name": sheet, "cell_range": "C4", "object_id": "4", "extracted_text": "图5", "media_key": "m4"},
        # 一条 NG 多图：两条 NG 标注 → 两条 defect_evidence
        {"sheet_name": sheet, "cell_range": "D3", "object_id": "5", "extracted_text": "NG", "media_key": "m5"},
        {"sheet_name": sheet, "cell_range": "D5", "object_id": "6", "extracted_text": "NG", "media_key": "m6"},
        # 图号无对应步骤 ⇒ IMAGE_MISMATCH
        {"sheet_name": sheet, "cell_range": "E6", "object_id": "7", "extracted_text": "图9", "media_key": "m7"},
    ]


# ---------------------------------------------------------------------------
# 装配包装版式（V0.2 §4.3）
# ---------------------------------------------------------------------------


def _assemblyMainBlock(*, page: str = "第 1 页") -> dict:
    header = [
        "序号", "特殊特性", "工步内容", "工序特性规范", "评价测量技术",
        "控制方法", "", "反应计划", "质量记录", "设备/工装", "", "参数",
    ]
    rows = [
        # r2: 子表头（容量/频次拆字段）
        ["", "", "", "", "", "容量", "频次", "", "", "设备名称", "设备编号", ""],
        # r3-r5: 工步 1.0（A3:A5 纵向合并），同工步 3 条检验要求
        ["1.0", "", "涂油：限位臂安装孔处涂油", "定量阀锁定无松动", "目测", "1次", "班", "调整", "隔离产品待质检员判定返工或报废", "/", "/", "/"],
        ["", "", "", "拉杆铆钉安装孔自动涂油，油牌Berutox", "目测", "1次", "更换时", "更换", "", "", "", ""],
        ["", "", "", "涂油量：0.02-0.15g", "称重", "2件", "首检", "重新涂油", "", "", "", ""],
        # r6-r8: 工步 2.0（A6:A8），容量/频次纵向合并（同值覆盖全部检验行）
        ["2.0", "", "固定座通过铆钉安装到位", "固定座无变形缺料", "目测", "1.0", "1.0", "标识/隔离", "", "铆接设备", "/", "铆接压力：1-3MPa"],
        ["", "", "", "铆钉外观明显无划伤压痕", "目测", "", "", "", "", "", "", "铆接时间：3.0±0.5"],
        ["", "", "", "固定座无装反", "目测", "", "", "", "", "", "", "/"],
        # r9: 页码
        ["", "", "页码", page, "", "", "", "", "", "", "", ""],
    ]
    merged = [
        _merged("F1:G1", "控制方法"),
        _merged("J1:K1", "设备/工装"),
        _merged("A3:A5", "1.0"),
        _merged("A6:A8", "2.0"),
        _merged("C3:C5", "涂油：限位臂安装孔处涂油"),
        _merged("C6:C8", "固定座通过铆钉安装到位"),
        _merged("F6:F8", "1.0"),
        _merged("G6:G8", "1.0"),
    ]
    return _tableBlock("OP30", header, rows, merged=merged)


def _assemblyChangeHistoryBlock() -> dict:
    return _tableBlock(
        "变更履历",
        ["序号", "更改工序号", "修改内容", "修改日期", "版本号"],
        [["1.0", "所有工序", "新制", "2024-01-01", "1.0"]],
    )


# ---------------------------------------------------------------------------
# 模板识别
# ---------------------------------------------------------------------------


def test_identify_stamping_synthetic() -> None:
    result = identifyTemplate(
        _stampingBlocks(),
        [STAMPING_TEMPLATE, INJECTION_TEMPLATE, ASSEMBLY_TEMPLATE],
    )
    assert isinstance(result, AssociationResult)
    assert result.status == "MATCHED"
    assert result.template is STAMPING_TEMPLATE
    assert result.score == 1.0
    assert dict(result.candidates)["stamping"] == 1.0


def test_identify_injection_synthetic() -> None:
    result = identifyTemplate(
        _injectionBlocks(),
        [STAMPING_TEMPLATE, INJECTION_TEMPLATE, ASSEMBLY_TEMPLATE],
    )
    assert result.status == "MATCHED"
    assert result.template is INJECTION_TEMPLATE
    assert result.score == 1.0


def test_identify_assembly_synthetic() -> None:
    result = identifyTemplate(
        [_assemblyMainBlock(), _assemblyChangeHistoryBlock()],
        [STAMPING_TEMPLATE, INJECTION_TEMPLATE, ASSEMBLY_TEMPLATE],
    )
    assert result.status == "MATCHED"
    assert result.template is ASSEMBLY_TEMPLATE
    assert result.score == 1.0


def test_identify_normalizes_internal_whitespace() -> None:
    blocks = _injectionBlocks()
    header = blocks[0]["table_data"]["header"]
    header[0] = "操 作 步 骤"
    result = identifyTemplate(
        blocks, [STAMPING_TEMPLATE, INJECTION_TEMPLATE, ASSEMBLY_TEMPLATE]
    )
    assert result.template is INJECTION_TEMPLATE
    assert result.score == 1.0


def test_identify_unknown_when_no_phrase_hits() -> None:
    unrelated = _tableBlock("SHEET1", ["姓名", "部门"], [["张三", "质量部"]])
    result = identifyTemplate(
        [unrelated], [STAMPING_TEMPLATE, INJECTION_TEMPLATE, ASSEMBLY_TEMPLATE]
    )
    assert result.status == "UNKNOWN"
    assert result.template is None
    assert result.score == 0.0
    assert all(score == 0.0 for _, score in result.candidates)


def test_identify_low_confidence_on_tie() -> None:
    templateA = _template("layout_a", ["作业顺序", "图片说明"])
    templateB = _template("layout_b", ["作业顺序", "图片说明"])
    result = identifyTemplate(_stampingBlocks(), [templateA, templateB])
    assert result.status == "AMBIGUOUS"
    assert result.template is None
    assert result.score == 1.0
    assert sorted(dict(result.candidates).items()) == [
        ("layout_a", 1.0),
        ("layout_b", 1.0),
    ]


def test_identify_threshold_inclusive_and_disabled_excluded() -> None:
    thresholdTemplate = _template(
        "five_phrase", ["甲", "乙", "丙", "丁", "戊"]
    )
    grid = _tableBlock("S", ["甲", "乙", "丙"], [["1", "2", "3"]])
    result = identifyTemplate([grid], [thresholdTemplate])
    assert result.status == "MATCHED"
    assert result.score == 0.6

    disabled = _template(
        "disabled_full", ["作业顺序", "图片说明"], enabled=False
    )
    resultDisabled = identifyTemplate([grid], [disabled])
    assert resultDisabled.status == "UNKNOWN"
    assert resultDisabled.candidates == []


def test_textblock_input_contract() -> None:
    block = _stampingBlocks()[0]
    textBlock = TextBlock(
        text="",
        page_number=None,
        section_name="OP20",
        paragraph_no=1,
        block_type="table",
        table_data=block["table_data"],
        locator=block["locator"],
    )
    result = identifyTemplate(
        [textBlock],
        [STAMPING_TEMPLATE, INJECTION_TEMPLATE, ASSEMBLY_TEMPLATE],
    )
    assert result.template is STAMPING_TEMPLATE


def test_identify_accepts_workbook_template_orm_like_row() -> None:
    row = SimpleNamespace(
        template_key="stamping",
        template_name="冲压",
        locate_phrases=["作业顺序", "图片说明", "控制重点"],
        column_map={"version": 1},
        step_band_rule={"version": 1},
        figure_pattern=None,
        enabled=True,
    )
    result = identifyTemplate(_stampingBlocks(), [row])
    assert result.status == "MATCHED"
    assert result.template is row


def test_associate_honours_structured_column_map_override() -> None:
    spec = TemplateSpec(
        template_key="stamping",
        template_name="冲压",
        locate_phrases=("作业顺序", "图片说明", "控制重点"),
        column_map={
            "version": 1,
            "fields": {
                "stepText": ["作业顺序"],
                "controlPoint": ["控制重点"],
            },
            "inspectionFields": {},
            "requiredInspectionFields": [],
            "inspectionScope": "none",
        },
    )
    extract = associateLayout(_stampingBlocks(), spec)
    assert len(extract.steps) == 2
    assert extract.steps[0]["control_point"] == "对准定位销"
    assert extract.inspections == []  # 配置关闭检验栏读取


# ---------------------------------------------------------------------------
# 冲压关联
# ---------------------------------------------------------------------------


def test_stamping_steps_bands_and_process_photo() -> None:
    graphics = [
        {
            "sheet_name": "OP20",
            "cell_range": "F2:G5",
            "object_id": "photo-1",
            "extracted_text": "",
            "media_key": "media/photo-1.png",
        }
    ]
    extract = associateLayout(
        _stampingBlocks(), STAMPING_TEMPLATE, graphics=graphics
    )
    assert isinstance(extract, AssociationExtract)
    assert len(extract.steps) == 2

    first = extract.steps[0]
    assert first["step_text"].startswith("1、")
    assert first["step_text_normalized"].startswith("将上工序")
    assert first["control_point"] == "对准定位销"
    assert first["equipment"] == "成型翻边模"
    assert first["source"]["sheet"] == "OP20"
    assert first["source"]["row_start"] == 2
    assert first["source"]["row_end"] == 3

    second = extract.steps[1]
    assert second["source"]["row_start"] == 4
    assert second["warning"] and second["warning"].startswith("注意")

    # 前后对照图区 = 工序级证据（step_index None + process_photo）
    assert len(extract.relations) == 1
    relation = extract.relations[0]
    assert relation["step_index"] is None
    assert relation["role"] == "process_photo"
    assert relation["match_basis"] == "process_region"
    assert relation["graphic_index"] == 0
    assert relation["graphic_ref"]["cell_range"] == "F2:G5"
    assert relation["review_status"] == "CANDIDATE"

    # 检验项：样本容量/检验频率分别读取；缺检验项目 ⇒ MISSING_FIELD
    assert len(extract.inspections) == 1
    inspection = extract.inspections[0]
    assert inspection["item_name"] == "零件外观"
    assert inspection["sample_size"] == "1件"
    assert inspection["frequency"] == "100件/次"
    assert inspection["parent_step_index"] is None
    missing = [i for i in extract.issues if i["issue_code"] == "MISSING_FIELD"]
    assert len(missing) == 1
    assert missing[0]["detail"]["field"] == "item_name"
    assert missing[0]["detail"]["sheet"] == "OP20"


# ---------------------------------------------------------------------------
# 注塑关联
# ---------------------------------------------------------------------------


def test_injection_relations_figure_numbers_and_duplicate_figure5() -> None:
    extract = associateLayout(
        _injectionBlocks(),
        INJECTION_TEMPLATE,
        graphics=_injectionGraphics(),
    )
    assert len(extract.steps) == 3
    assert extract.steps[0]["source"]["figure_nos"] == ["图1"]
    assert extract.steps[2]["source"]["figure_nos"] == ["图5"]

    # E245 重复图5：同一步骤两条 relation，graphic_index 不同 —— 不覆盖
    figureFive = {
        (r["graphic_index"], r["figure_no"])
        for r in extract.relations
        if r["match_basis"] == "figure_no" and r["figure_no"] == "图5"
    }
    assert figureFive == {(2, "图5"), (3, "图5")}
    assert len({r["step_index"] for r in extract.relations if r["figure_no"] == "图5"}) == 1

    # 一条 NG 多图：两条 defect_evidence relation
    defects = [r for r in extract.relations if r["role"] == "defect_evidence"]
    assert len(defects) == 2
    assert {r["graphic_index"] for r in defects} == {4, 5}
    assert all(r["match_basis"] == "defect_label" for r in defects)

    # 图号无对应步骤 ⇒ IMAGE_MISMATCH（图9）
    mismatch = [i for i in extract.issues if i["issue_code"] == "IMAGE_MISMATCH"]
    assert mismatch
    assert mismatch[0]["detail"]["figure_no"] == "图9"


def test_injection_param_conflict_same_figure_different_text() -> None:
    blocks = _injectionBlocks("2024.01.20")
    blocks += _injectionBlocks(
        "2025.08.22",
        "图5：每 1 个小时将产品放到电子秤上称取重量",
    )
    extract = associateLayout(blocks, INJECTION_TEMPLATE)
    conflicts = [i for i in extract.issues if i["issue_code"] == "PARAM_CONFLICT"]
    assert conflicts
    assert conflicts[0]["detail"]["figure_no"] == "图5"
    assert conflicts[0]["detail"]["process_name"] == "注塑"
    assert "2024.01.20" in conflicts[0]["detail"]["sheets"]
    assert "2025.08.22" in conflicts[0]["detail"]["sheets"]


def test_injection_change_history_is_auxiliary_evidence() -> None:
    extract = associateLayout(_injectionBlocks(), INJECTION_TEMPLATE)
    history = [a for a in extract.auxiliary if a["kind"] == "change_history"]
    assert len(history) == 1
    assert history[0]["sheet"] == "AA版"
    assert "更改版本号" in history[0]["text"]


# ---------------------------------------------------------------------------
# 装配包装关联
# ---------------------------------------------------------------------------


def test_assembly_parent_steps_and_multiple_inspections() -> None:
    extract = associateLayout(
        [_assemblyMainBlock(), _assemblyChangeHistoryBlock()],
        ASSEMBLY_TEMPLATE,
    )
    assert len(extract.steps) == 2
    assert extract.steps[0]["step_text"].startswith("涂油：")
    assert extract.steps[0]["source"]["row_start"] == 3
    assert extract.steps[0]["source"]["row_end"] == 5
    assert extract.steps[1]["source"]["row_start"] == 6
    assert extract.steps[1]["source"]["row_end"] == 8
    assert extract.steps[1]["equipment"] == "铆接设备"
    assert extract.steps[1]["parameter"] == "铆接压力：1-3MPa"

    stepOneItems = [i for i in extract.inspections if i["parent_step_index"] == 0]
    stepTwoItems = [i for i in extract.inspections if i["parent_step_index"] == 1]
    assert len(stepOneItems) == 3
    assert len(stepTwoItems) == 3

    # 容量/频次拆字段；纵向合并值覆盖同工步多条检验行
    first = stepOneItems[0]
    assert first["item_name"] == "定量阀锁定无松动"
    assert first["sample_size"] == "1次"
    assert first["frequency"] == "班"
    assert first["reaction_plan"] == "调整"
    assert first["record_requirement"] == "隔离产品待质检员判定返工或报废"
    assert stepOneItems[1]["frequency"] == "更换时"
    assert stepOneItems[2]["sample_size"] == "2件"
    assert all(item["sample_size"] == "1.0" for item in stepTwoItems)
    assert all(item["frequency"] == "1.0" for item in stepTwoItems)


def test_assembly_change_history_is_separate_auxiliary_evidence() -> None:
    extract = associateLayout(
        [_assemblyMainBlock(), _assemblyChangeHistoryBlock()],
        ASSEMBLY_TEMPLATE,
    )
    history = [a for a in extract.auxiliary if a["kind"] == "change_history"]
    assert len(history) == 1
    assert history[0]["sheet"] == "变更履历"
    assert history[0]["row_start"] == 1
    assert "新制" in history[0]["text"]


# ---------------------------------------------------------------------------
# 问题代码（§4.4 五类中可纯函数判定的四类）
# ---------------------------------------------------------------------------


def test_duplicate_page_and_possible_missing_page() -> None:
    blocks = [
        _assemblyMainBlock(page="第 1 页"),
        _assemblyMainBlock(page="第 1 页"),
    ]
    # 同一工作表名会被 grid 合并？——不同 sheet 名承载重复页码
    blocks[0]["locator"]["sheet"] = "OP10-1"
    blocks[1]["locator"]["sheet"] = "OP10-2"
    duplicateExtract = associateLayout(blocks, ASSEMBLY_TEMPLATE)
    duplicate = [i for i in duplicateExtract.issues if i["issue_code"] == "DUPLICATE_PAGE"]
    assert len(duplicate) == 1
    assert duplicate[0]["detail"]["page_no"] == 1
    assert set(duplicate[0]["detail"]["sheets"]) == {"OP10-1", "OP10-2"}

    gapBlocks = [
        _assemblyMainBlock(page="第 1 页"),
        _assemblyMainBlock(page="第 3 页"),
    ]
    gapBlocks[0]["locator"]["sheet"] = "OP10-1"
    gapBlocks[1]["locator"]["sheet"] = "OP30"
    gapExtract = associateLayout(gapBlocks, ASSEMBLY_TEMPLATE)
    gap = [i for i in gapExtract.issues if i["issue_code"] == "POSSIBLE_MISSING_PAGE"]
    assert len(gap) == 1
    assert gap[0]["detail"]["page_no"] == 2
    assert gap[0]["detail"]["found_pages"] == [1, 3]


def test_hidden_sheets_excluded_from_steps_but_counted_for_page_gaps() -> None:
    visible = _assemblyMainBlock(page="第 1 页")
    hidden = _assemblyMainBlock(page="第 3 页")
    hidden["locator"]["sheet"] = "OP30-HIDDEN"
    hidden["locator"]["visible"] = False
    extract = associateLayout([visible, hidden], ASSEMBLY_TEMPLATE)
    # 隐藏表不产工步
    assert len(extract.steps) == 2
    # 但页码 1、3 ⇒ 缺第 2 页
    gap = [i for i in extract.issues if i["issue_code"] == "POSSIBLE_MISSING_PAGE"]
    assert gap and gap[0]["detail"]["page_no"] == 2
