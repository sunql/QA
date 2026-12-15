# P0-03 PDF 混合解析 —— 汇总（batch 2）

> 分支 `feat/p0-03-pdf-parsing`（基点 `6bbbcb82`）· 工作区 `.worktrees/b2-p003/`

## 1. 实际完成（仅复用 / 新增）

- **新增**：`pdf_region_router.py`（版面量测：文字覆盖/图片框/空白页/已有 OCR 层；重叠框合并）、
  `pdf_region_crop.py`（裁剪前把 `/Rotate` 烘焙进内容）、`document_region_service.py`（区域 OCR 目标检测 + 合并去重 + 坐标逆变换）、
  `document_parser_routing.py` 接线（整页 OCR 与区域 OCR 两条路径并存）。
- **工具链**：`scripts/eval/pdf_region_corpus.py`（30 份合成样本 + manifest 真值）、`pdf_region_metrics.py`、`run_pdf_region_eval.py`。
- **测试**：`test_pdf_region_router.py` / `test_pdf_region_crop.py` / `test_pdf_region_corpus.py` / `test_document_region_service.py` + `test_p0_03_acceptance.py`（新增 33 例 + 受影响 124 例，代理提交说明；主控复跑：unit 39 + integration 21 全绿）。

## 2. 质量验收（真实 sidecar 实跑，30 份 / 54 页）

| 组 | 加权准确率 | 门槛 95% |
|---|---:|---|
| text | 1.0000 | ✅ |
| scan（清晰扫描） | 0.9727 | ✅ |
| mixed | 0.8695 | ❌ |
| table | 0.3750 | ❌ |
| drawing | 0.4333 | ❌ |
| 合计 | 0.8336 | — |

页面状态覆盖率 100%、静默丢页 0；**清晰扫描达标，但整体质量验收未通过**（混排/表格/图纸三组不足）。

## 3. 未执行 / 阻塞

| 项 | 原因 |
|---|---|
| T05 恢复表格（行列/合并单元格/跨页表头拼接） | 未实现 ⇒ 表格组准确率 0.375 |
| T07 整体质量 | mixed / table / drawing 未达 95% |
| C07 受限原件预览与引用 | 依赖权限窗口（P0-09） |
| 定位截图 | 未接前端 |
| 全量回归 | 留给 CI |

## 4. 放行意见

**不建议按「已完成」放行**：T03 区域路由本身可用（纯文字 100% / 清晰扫描 97.3% / 混排有产出），
但**混排/表格/图纸质量未达标**，T05 未做 ⇒ 本包以 **DONE_WITH_CONCERNS** 交回，需要下一轮：
① 查表格/图纸漏内容的原因（区域检测裁剪 or 表格恢复缺失）；
② 补 T05 表格结构恢复；
③ 混排 CER 约 0.13 再压。
