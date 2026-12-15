# P0-03 PDF 混合解析 —— 设计（design）

> 分支 `feat/p0-03-pdf-parsing`（基点 `6bbbcb82`）

## 1. 数据契约

- 区域位置落在 `document_block.locator.pdfRegion`（原页归一化 bbox，含旋转逆变换）；
- 块结构沿用既有 `TextBlock`（不新建表、**无迁移**）；
- 页码对外从 1 开始。

## 2. 流程

```
parsePdfRouted
  ├─ 页级路由（既有）：有文字层 → 文字提取；无文字层 → 整页 OCR
  └─ 区域路由（本包）：
       detectRegionTargets  （逐页量测：文字覆盖 / 图片框 / 空白页 / 已有 OCR 层）
       → pdf_region_crop    （/Rotate 烘焙进内容后再 crop —— 否则裁错区域）
       → sidecar OCR
       → 坐标逆变换回原页
       → 合并去重（坐标重叠 且 文本相似 且 关键数字一致 ⇒ 判重复，保留原生文字）
```

- **整页 OCR 与区域 OCR 两条路径并存**：整页只处理无文字层的页，区域只处理有文字层的页的缺字区域；
- 旋转处理：先把 `/Rotate` **烘焙进内容**再裁剪（旋转是显示属性，直接设 cropbox 会裁错区域）。

## 3. 依赖方 / 配置

- 引擎：`PARSE_ENGINE_URL`（sidecar 不可达 ⇒ **不静默降级**，退出码非 0）；
- 下游：P1-03（证据定位）、P0-05（融合验证）。

## 4. 迁移决定

**无迁移**（沿用既有 `document_block` 结构，区域位置进 locator JSON）⇒ 与批次内其它包无迁移号冲突。
