# Q4-B09 · rollback

## 1　本包改了什么（可回退范围）

| 类别 | 内容 | 回退办法 |
|---|---|---|
| **产品代码** | **零改动** | — |
| **CI 定义 / 判据文件** | **零改动** | — |
| **5433（dev/prod 同库）** | **零写入**（全程只读 SELECT） | 无需回退 |
| 包内证据与工具 | `evidence/`、`tools/`（含 2 个 playwright/vite 配置在 `frontend/`） | 删目录即回退 |
| 已提交的 e2e 改动 | `frontend/e2e/admin-menu-tree.spec.ts` 的 `BASE` 改为 `process.env.E2E_BASE_URL ?? "http://localhost:5173"`（**默认不变**，良性） | `git checkout -- frontend/e2e/admin-menu-tree.spec.ts` |

## 2　回退步骤（若探针节点残留）

1. **API 层残留**：删除探针节点 `group.q4b09probe` / `group.q4b09raceb` / `group.q4b09cycleb`
   （B09-RESTORE-01/02 已验证：删除后 `menu_config` 行集合恢复至 **125** 行基线）
2. **授权残留**：按 `evidence/fixture_snapshot_before.json` 的 `favorites` / `grants` 摘要逐项比对回写
3. **UI 层残留**：跑 `tools/menu_admin_ui_q4b09_authed.spec.ts` 的 U8（清理探针节点 → 预览摘要回到 125 节点）
   —— ⚠️ U8 目前 **skipped**，需先解除 skip 才能作为回退手段
4. **数据库级兜底**：本包专用库 `qa_metadata_test_q4b09` 可整体 drop 后重建
   （**5433 不可用此法** —— 它是 dev/prod 同库）

## 3　取证失败时的处置

保留失败现场（`tools/test-results/*.json` 原样不动），停止相关写入，
按 §2 逐项恢复，**不得**为了让报告好看而改写已落盘的 evidence。

## 4　不得回退的东西

- 已落盘的 13 份 evidence 与 43 条断言读数 —— 它们是证据，改写即伪造
- 存量口径归因（`baseline.md` §2）—— 是实测结果
