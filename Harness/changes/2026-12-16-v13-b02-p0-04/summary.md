# B02 · P0-04 Excel 模板图片与换版 — 汇总（summary）

## 工作包信息

```
工作包  B02 · P0-04 Excel 模板图片与换版（QA-Harness V1.3 · B_Excel与索引发布）
基线    origin/main 8234970b（审查基准 9f2ae687 在所属文件无差异）
分支    feat/v13-b02-p0-04（未 push）
代码提交 d45ad098d35f46694f70ef9770cd4756f1bf0fe5
归档    Harness/changes/2026-12-16-v13-b02-p0-04/
结论    可交接；本包范围可验收（机制级）；不可启用（无生产改动/未授权，
        B01 真实 Milvus 换版与业务真值样本待外部条件）
```

## 复用了什么

- 公式原式/缓存三态：`excel_cell_semantics.py`（原式/缓存状态/坐标全部保留，下游行块消费）；
- 表格行级化/合并区/locator/打印区域：`office_adapters.py` 既有口径；
- 绘图/图片提取：`drawing_extractor.py`（原图字节、SHA-256、单点/双点/绝对锚点、页签与原始坐标、隐藏页跳过、预算）；
- 媒体落库与哈希复用：`graphic_persistence.py` + `graphic_evidence`（同图两处=两行 evidence+一份媒体，既有多处证据）；
- 模板配置实体：`workbook_template` 行（三版式 + 可配置字段）；
- 文档受理配置记录：`document_upload_intent.response_ref`（parseProfile）；
- 版本/发布主链：`document_version` / `document_index_run` / `document_catalog` 与既有 P0-02 链（本包未改发布/索引服务）；
- 任务重试/幂等/租约：既有 Worker 与文档处理测试；隐藏页排除复用既有 `is_boilerplate` 切分排除通道（v1/v2 同口径）。

## 改了什么（文件+要点）

| 文件 | 改动 |
|---|---|
| `backend/app/services/excel_header_paths.py`（新） | 多级合并表头行数/路径重建（`headerRows`/`headerPaths`） |
| `backend/app/services/excel_conversion_check.py`（新） | XLS↔xlsx 页签数/绘图对象数核对 + `XlsConversionIncompleteError` |
| `backend/app/services/workbook_config.py`（新） | `workbookConfig` 快照/`configVersion`/显式优先/继承/`CONFIG_CONFLICT` |
| `backend/app/services/office_adapters.py:221-433` | locator 增 `colStart/colEnd`；table_data 增 `headerRows/headerPaths/hidden`；多级表头行不产行块；行块带 `formulaCells`；隐藏页块 `is_boilerplate=true` |
| `backend/app/services/graphic_persistence.py:45,314-352` | XLS 转换后结构核对；不完整抛错阻断；缺引擎/不可用 warning「待验」回退 |
| `backend/app/services/workbook_persistence.py:130-180,190-360` | `readParseProfileForJob` 增 catalogId 兜底；`runWorkbookAssociation` 传 catalogId；接入配置解析与持久化 |
| `backend/app/services/workbook_review.py:256-285,540-560` | 重分配写 `REASSIGNED` 配置；bundle 优先返回持久化模板 |
| `backend/app/api/v1/document_versions.py:142-156,315-322,391,425,509` | 换版 `parseProfile` Form/指纹/回执/intent |
| `backend/app/workers/document_worker.py:606` | 传 `catalogId` 给 `runWorkbookAssociation` |
| 新增测试 | `test_p0_04_v13_excel.py`、`test_p0_04_v13_excel_conversion.py`、`test_p0_04_v13_profile.py`；`test_office_pipeline.py` 新增隐藏页集成用例；`test_document_versions_api.py` 回执契约补 `parseProfile` |
| `backend/scripts/eval/p0_04_v13_deliver.py`（新） | 生成 `pairs.csv` / `anchors.jsonl` / `version-diff.csv` |

## 未执行 / 阻塞（含原因与复跑条件）

1. **B01 真实 Milvus 换版/回滚（B02.07）**：PR #225 在审未合并 ⇒ 按纪律不移植其分支代码；已复用交接文件 `release-fixture.json.handoff`；合并后用 `MILVUS_DB_NAME=qa_v13b02` + 测试库按 5 步配方复跑。
2. **真实业务脱敏样本（B02.01）**：无业务素材/业务人工真值 ⇒ `pairs.csv` 9 对均为合成受控样本（哈希/预期差异/范围/真值已列）。
3. **真实 sidecar `/convert-xls` 联调**：本地未起 parse engine；已用隔离 soffice 探针验证结构核对器，并用打桩覆盖转换成功/失败/不完整路径；起 sidecar 后去桩复跑 `test_workinstruction_biff8.py`。
4. **进程 kill 重启**：以跨 session 的 DB 持久化读取验证（重启等价）；未做真实进程重启脚本。
5. **区域摘要检查点**（T06 增量检查点）：未新建；移图/换图/插行/改名已靠锚点与哈希复测覆盖。
6. **`.xls` 公式原式**：xlrd 2.x 限制，仍标 `formulaSupport=UNAVAILABLE`（未修好，但可辨）。
7. **展示格式 number format**：不在 V1.3 清单（batch2 遗留），未改。

## 风险

- 隐藏页排除复用 `is_boilerplate` 通道：语义上 `is_boilerplate` 原有「页眉页脚」含义混入「隐藏页/默认不发布」，后续若引入独立 `publishable` 列需同步迁移与 v1/v2 切分；当前无审批授权配置，默认 fail-closed。
- 配置快照写 `document_parse_run.coverage` 为复用落点，未新增列；下游若对 coverage 做严格 schema 校验需知悉新增键 `workbookConfig`。
- XLS 图片对象数基于 BIFF8 记录启发式（`max(MSODRAWING, OBJ, 1 if GROUP)`）与转换件 media-bearing 锚点计数；极端写出器形态可能误报（宁可保守待复核）。
- 真实 B01 指针/回收窗口与 B02 配置快照未做真实 Milvus 联验。

## 判定

| 问 | 判定 | 依据 |
|---|---|---|
| 能否交接 | **能** | 代码已提交 `d45ad098`；四项专项文件 + 六份归档齐备且可复跑；R1–R5 全部通过（121 + 7 + 22 + 20 + 17 用例，退出码 0） |
| 能否验收 | **能（限本包范围/机制级）** | C01–C07、X01–X03、V13-01/02 均有自动化节点或真实输出；但真实业务样本、B01 真实 Milvus 换版、go-live 条件未覆盖 ⇒ 不构成生产放行 |
| 是否可启用 | **不可** | 未获发布授权；未改生产配置/流量；B01 真实 Milvus 回退与真实业务样本待验；总控 §5 要求 G1/G2 通过并授权后才逐入口启用 |
