# P0-03 PDF 混合解析 —— 回退与恢复（rollback）

> 分支 `feat/p0-03-pdf-parsing`（基点 `6bbbcb82`）

## 1. 本包改了什么

| 项 | 性质 | 回退方式 |
|---|---|---|
| **迁移** | **无**（沿用既有 `document_block.locator`） | 不适用 |
| 新增模块 | `pdf_region_router.py` / `pdf_region_crop.py` / `document_region_service.py` | `git revert` |
| 行为接线 | `document_parser_routing.py`（区域路由与整页路由并列） | `git revert`（关闭区域路由即回到页级路由现状） |
| 评估工具 | `scripts/eval/pdf_region_*.py` | `git revert` |

## 2. 回退触发条件

- 出现静默丢页 / 区域 OCR 覆盖原件正文 / 越权读取未授权原件；
- 质量指标在真实业务件上低于基线。

## 3. 回退步骤

```bash
# ① 备份
docker exec qa-postgres sh -c 'pg_dump -U "$POSTGRES_USER" "$POSTGRES_DB"' > pg_pre_p0-03_$(date +%Y%m%d_%H%M).sql
# ② 代码回退（无迁移 ⇒ 不需要 downgrade）
git revert --no-commit <本包提交列表>
git commit -m "revert(p003): PDF 区域路由回退"
# ③ 重建（worker 与 backend 同镜像）
qa_compose up -d --no-build --no-deps --force-recreate backend document-worker
# ④ 复核
curl -fsS http://localhost:8000/api/v1/health
```

## 4. 恢复后的核对

- 回退后解析走**页级路由**（批 2b-i 现状，行为与基线一致）；
- 已落库的 `document_block` 行若含 `pdfRegion` locator，回退后读取侧按既有 locator 解析兼容（无迁移 ⇒ 列不变）；
- **不得用低质量 OCR 结果覆盖原件**（任务书 §6）：回退不删除 MinIO 原件。
