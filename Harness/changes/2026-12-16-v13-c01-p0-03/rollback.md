# C01 · P0-03 —— 回退演练（rollback）

> 2026-12-16 · 分支 `feat/v13-c01-p0-03` · 库 `qa_metadata_test_v13c01`

## 1. 回退对象

| 变更 | 开关 / 动作 | 默认 |
|---|---|---|
| 表格恢复（行列边界 + 跨页续表 + 图形误检过滤） | `PARSE_TABLE_RECOVERY_ENABLED=false` | **开** |
| 区域 OCR 单页重试 | 随区域路由开关（无独立开关，重试失败 ⇒ 自动降级为「不重试」） | 开 |
| 逐页 `status` 字段 | **纯增量字段**（旧消费方忽略即可） | 开 |

## 2. 回退步骤（生产同款）

```bash
# 1) 关新表格策略（容器环境变量）
#    docker/.env 或 compose 的 environment 里加：
#    PARSE_TABLE_RECOVERY_ENABLED=false
# 2) 重建 / 重启后端与 document-worker（三个消费者都跑后端代码）
docker compose up -d --force-recreate backend document-worker
# 3) 复跑本包的自检：旧策略下表格页应回到「逐页 markdown、无 table 块」
cd backend && python -m scripts.eval.run_pdf_region_eval \
  --corpus <语料目录> --out /tmp/p003/parsed-baseline.json
```

## 3. 回退效果（**已实测**）

回退开关关闭后（`parsed-baseline.json`）：

- **不再产出** `block_type='table'` 块 ⇒ 下游 `document_table_blocks.expandTableRows`
  不再展开行级块；
- 表格内容回到「逐页普通文字」（旧行为：跨页表被截断、重复表头进数据、
  跨列合并丢列对齐）；
- 逐页证据的 `status` 字段**仍在**（纯增量，判据可用）。

逐页差异见 `page-diff.csv`（列：`old_*` / `new_*` / `diff`）。

## 4. 「恢复旧发布指针」的责任边界

**发布指针由 B01 独占**（见总控《共享边界》：B01 独占公共发布与版本指针）。
本包**不碰**发布指针，只提供两样东西给 B01 接线：

1. 逐页 `status` 字段（`complete` / `partial` / `blank` / `failed`）；
2. 判据函数 `app.services.pdf_page_status.isPublishable(statuses)`
   ⇒ **存在 failed 页 ⇒ 不可发布**（未通过候选不得发布）。

⇒ **发布指针回退 = B01 的动作**，本包列为「外部待验」（见 `tasks.md`）。

## 5. 失败页保留待审

回退**不丢页**：逐页证据里 `failed` / `partial` 的页仍然出现在 `perPage`
里（带 `chars=0` 与 `status`），供人工待审清单使用；**不存在**「回退后静默
跳过」的情形（`pdf_page_status.classifyPages` 对缺证据的页一律记 `failed`）。

## 6. 冲突项（只列单，不自行合并）

| 冲突 | 涉及方 | 处置 |
|---|---|---|
| 发布指针切换时机与判据接线 | B01（独占发布） | 本包只交付判据与状态字段，等 B01 接线 |
| 公共解析入口的调用点（Worker） | B02 / 公共适配 | 本包**未改** `document_worker.py`；表格恢复在 `parsePdfRouted` 内闭环 |
| 历史会话/引用定位消费 `table_data` | A03 | 新字段与旧字段**同层共存**，旧消费方零改动；A03 可按需读取 `sourcePages` / `frames` |
