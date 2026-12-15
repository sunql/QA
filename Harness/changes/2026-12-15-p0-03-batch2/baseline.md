# P0-03 PDF 混合解析 —— 基线（baseline）

> 分支 `feat/p0-03-pdf-parsing`（基点 `6bbbcb82`）· 工作区 `.worktrees/b2-p003/`
> 专用测试库 `qa_metadata_test_p003`（5433，alembic head `0213`）

## 1. 现状路径（只读定位实测）

| 组件 | 路径 | 作用 |
|---|---|---|
| 页级路由 | `backend/app/services/document_parser_routing.py`（`parsePdfRouted` / `_mergeRoutedResult`） | 批 2b-i 的逐页路由：**有文字层**的页整页走文字抽取，**无文字层**的页整页送引擎 OCR |
| 引擎客户端 | `backend/app/services/parse_engine_client.py` | sidecar（Paddle，`PARSE_ENGINE_URL`） |
| 区域路由（本包新增） | `pdf_region_router.py` / `pdf_region_crop.py` / `document_region_service.py` | 逐页量测版面 → 缺文字的图片框才 OCR → 坐标逆变换回原页 → 合并去重 |

## 2. 缺口（现状）

批 2b-i 是**页级**路由：混排页（原生文字 + 内嵌扫描批注）整页走文字抽取 ⇒
图片区域被整体丢弃 ⇒ 批注里的合同编号/金额整体消失。

## 3. 与评估点差异

- 基线评估点 `009a6c1d` / `5940180d` 已含按页提取、pdfplumber 补读、OCR 回退；
- 本包在 **同一入口**（`parsePdfRouted`）上补区域路由，不新建调用链；
- 发布 / 指针 / 退役仍由 P0-02 负责（本包不碰）。

## 4. 环境事实

- 本地栈：`qa-parse-engine`（Paddle sidecar）healthy；
- 区域样本集：本包新增 `scripts/eval/pdf_region_corpus.py` 合成 30 份（五组各 6 份，固定种子 ⇒ 可复现哈希），
  `manifest.csv` 带 sha256 与真值。
