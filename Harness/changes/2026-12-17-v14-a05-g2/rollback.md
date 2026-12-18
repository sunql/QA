# A05 · P0-05 回退与入口核查（V1.4 W1 首日）

## 1. 回退对象（按任务书 §6：先停候选流量，再复核旧路径与持久化次数）

本轮**没有**改动任何生产/编排代码路径：运行器是 `backend/scripts/eval/` 下的独立
评估 CLI，不挂路由、不改 `chat_service.py` / `chat_document_context.py` /
`unified_retrieval.py`（A01/A02 主责文件未触碰）。回退 = 回滚本分支提交：

```bash
git revert 4bc4170d   # 移除运行器与测试（无数据迁移、无 schema 变更）
```

## 2. 持久化与副作用盘点

| 写入点 | 位置 | 回退方式 |
|---|---|---|
| 夹具表 `v14a05_proc.proc_order_line` | 专用测试库 qa_metadata_test_v14a05 | `dropProcurementFixture(url)`（脚本内提供；库本身可整体销毁） |
| SQL_QUERY evidence 旁路行 | 同一测试库 `evidence` 表（best-effort，`session_id=NULL`、`source_type='SQL_QUERY'`、payload 含 sql/result_hash） | 可按 `payload->>'sql' LIKE '%v14a05_proc%'` 清理；库可销毁 ⇒ 无需单独回退 |
| runs.jsonl / mode-diff.csv | `Harness/changes/2026-12-17-v14-a05-g2/artifacts/` | git 层面删除目录即可 |
| 生产 / 共享实例 | **零写入**（`resolveDbUrl` 拒绝非回环 + 非 `qa_metadata_test*` 库 + `APP_ENV=production`，exit 2 有单测） | — |

## 3. 入口覆盖（任务书：入口覆盖另表，不重复计算）

| 入口 | 本轮状态 |
|---|---|
| Chat 同步 / 流式 | 未执行（LLM 不可用；A02 分流开关本轮全 legacy，未触碰） |
| Agent 编排 / 直调 | 未执行（同上） |
| doc_qa / wiki_qa | 未执行（C01 原文真值未到） |
| 评估 CLI（本包） | 已执行并留痕（runs.jsonl 35 条主记录） |

正式 40×4 的 Chat/Agent/API 三入口回放按总控排期在 W2 联调执行；回退后
「不重复落库」由主记录唯一键 + `p1_09_review score` 的 MULTIPLE_MAIN_RECORDS
拦截共同保证。
