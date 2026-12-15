# P0-03 PDF 混合解析 —— 任务台账（tasks）

| T 节点 | 状态 | 改动文件 | 证据 |
|---|---|---|---|
| T01 取样标注 | **部分满足** | `backend/scripts/eval/pdf_region_corpus.py` | 30 份**合成**样本（五组各 6 份）+ `evidence-eval/manifest.csv`（sha256/分组/真值）；⚠️ 非真实脱敏业务件，需业务确认是否接受合成样本 |
| T02 基线重放 | **部分满足** | 同上 + `run_pdf_region_eval.py` / `pdf_region_metrics.py` | 改造前后可对照（见 `verification.md` §2） |
| T03 区域路由 | **完成** | `pdf_region_router.py` / `pdf_region_crop.py` / `document_region_service.py` / `document_parser_routing.py` | `test_pdf_region_router.py`、`test_c02_*`（混排页两区域均有内容与位置）、`test_c03_*` |
| T04 合并去重 | **完成** | `document_region_service.py` | `test_c04_*`（重叠只算一个；金额冲突/异区同值两边保留） |
| T05 恢复表格 | **未完成** | — | 表格结构恢复未做（表格组准确率 0.375，见 §质量）；跨页表头拼接未实现 |
| T06 异常处理 | **部分满足** | `document_parser_routing.py` | C06（空白页/不可达不静默跳过）；页状态覆盖 100%、静默丢页 0 |
| T07 质量验收 | **不通过（未达门槛）** | — | 见 `verification.md` §3：**清晰扫描 97.3% ≥ 95% 达标**；但**混排 87% / 表格 37.5% / 图纸 43.3%** 未达 95% |
| T08 集成交接 | **部分满足** | `page-diff.csv` | 无定位截图（未接前端）；样例解析 JSON 在 `evidence-eval/parsed.json` |

## 关联验收矩阵

| 编号 | 状态 |
|---|---|
| C01 纯文本含页眉 | ✅（text 组 100%） |
| C02 文字页嵌扫描批注 | ✅（混排页两区域均有内容与位置） |
| C03 旋转页与双栏 | ✅（`test_pdf_region_crop` 旋转烘焙） |
| C04 原生文本与 OCR 重叠 | ✅（重叠只算一个） |
| C05 跨页表头/不同表 | ❌ 未做（表格恢复未实现） |
| C06 空白、损坏、超时 | ✅（不静默跳过） |
| C07 受限原件预览与引用 | 未执行（依赖 P0-09 权限窗口） |
