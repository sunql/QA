# P0-03 PDF 混合解析 —— 验证记录（verification）

> 2026-12-15 · 分支 `feat/p0-03-pdf-parsing` · 专用库 `qa_metadata_test_p003`（5433，head `0213`）
> `TEST_NEO4J_URI=bolt://localhost:7688`

## 1. 测试

| 命令 | 结果 |
|---|---|
| `pytest -q -p no:randomly app/tests/unit/test_pdf_region_corpus.py app/tests/unit/test_pdf_region_crop.py app/tests/unit/test_pdf_region_router.py` | **39 passed** in 23.85s |
| `pytest -q -p no:randomly app/tests/integration/test_p0_03_acceptance.py` | 与 unit 合跑：**21 passed** in 18.07s |

## 2. 真实 sidecar 实跑（T07 质量口径）

用 `qa-backend:offline` 镜像（挂载 worktree 的 `app/` 与 `scripts/`）在 `qa-system_default` 网络内、
指向本地 `qa-parse-engine`（Paddle sidecar）实跑 30 份样本：

```bash
python -m scripts.eval.pdf_region_corpus --out /tmp/p003-corpus
PARSE_ENGINE_URL=http://qa-parse-engine:8100 python -m scripts.eval.run_pdf_region_eval \
  --corpus /tmp/p003-corpus/pdf_region_corpus --out /tmp/p003-corpus/parsed.json
python -m scripts.eval.pdf_region_metrics --manifest .../manifest.csv --truth .../truth.json \
  --parsed /tmp/p003-corpus/parsed.json --out /tmp/p003-corpus/quality-report.json
```

- `run_pdf_region_eval`：**样本 30 份，解析成功 30 份**（退出码 0）；
- `pdf_region_metrics`：输出 `evidence-eval/quality-report.md`（54 页）。

### 2.1 质量结果（如实）

| 组 | 页数 | 真值字符 | 加权准确率 (1−CER) | 对 95% 门槛 |
|---|---:|---:|---:|---|
| text 纯文字 | 12 | 768 | **1.0000** | ✅ |
| scan 纯扫描 | 12 | 366 | **0.9727** | ✅ |
| mixed 图文混排 | 12 | 705 | **0.8695** | ❌ |
| table 跨页表格 | 12 | 288 | **0.3750** | ❌ |
| drawing 图纸批注 | 6 | 180 | **0.4333** | ❌ |
| **合计** | **54** | — | **0.8336** | — |

- 页面状态覆盖率 **100.0%**、静默丢页 **0**、空真值页数 0；
- 清晰扫描（scan 组）**97.27% ≥ 95%** ⇒ 任务书 T07 的「清晰扫描准确率≥95%」这一条**达标**；
  但**混排 / 表格 / 图纸三组低于 95%** ⇒ T07 的**整体质量验收未通过**（不得宣称通过）。

### 2.2 已观察到的问题（定性，未修复）

- **表格 / 图纸组**：解析出的文本明显短于真值（如 `P003-table-01` 真值 72 字符、实际只出到一行）
  ⇒ 区域 OCR 的裁剪/区域检测在表格与矢量图纸上漏了内容，或表格结构恢复（T05）未实现导致行列丢失；
- **混排组 87%**：批注区域能出内容，但与真值仍有字符级差异（CER ≈ 0.13）。

## 3. 未取得的证据

- C07（受限原件预览/引用）未执行（依赖权限窗口）；
- 定位截图未产出（未接前端）；
- 全量回归未在本地跑 ⇒ 留给 CI。
