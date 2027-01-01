# Q4-D06 · tasks ｜ 执行分解与状态

| # | 任务 | 状态 | 备注 |
|---|---|---|---|
| T1 | 只读核查 main/worktree/上游 D05+A05 交付 | ✅ | 基点 `c04a78ac`；D05 规则/摘要、A05 交接已读 |
| T2 | 克隆 5433 → 隔离 5434 `qa_metadata_test_q4d06`（只读 pg_dump） | ✅ | 19MB dump；`/tmp/q4d06/` |
| T3 | 克隆态「待到货」422 探针（原因/影响记录） | ✅ | `BINDING_MISSING_STATUS`；`evidence/pending_delivery_422.json` |
| T4 | 种入 D06 世界（身份/组织/角色/KPI/快照/双数据集/对象）+ ONT-04 下钻替身（仅 5434） | ✅ | `tools/setup_world.py`；`evidence/setup_world.json` |
| T5 | 两真实应用经设计器建/发/试运行（第 1 行） | ✅ | `procurement-readonly@v1` 绑规则 v1；`production-plan-attainment@v1` 无规则；负例 422 |
| T6 | L1.02 并发修订/旧批准失效/灰度撤灰（第 2–3 行） | ✅ | 2 管理员并发 `[200,409]`；旧评测 `EVAL_REPORT_CANDIDATE_MISMATCH`；灰度甲/乙/丙 + 旧灰度会话 |
| T7 | L1.03/L1.04 入口、选择器、真值、筛选、下钻/收藏/报告（第 4–9 行） | ✅ | A 2 行 60；甲 1 行 30；A+B 3 行 140；D2/D4/D5/D7 边界；下钻 409 篡改；收藏只存定义；报告可恢复 |
| T8 | 六份独立回执（两应用 × UI/REST/MCP，第 10–15 行） | ✅ | 6 份 `evidence/receipt_*.json` + `deliverables/six-receipts.csv`；三端事实/版本/权限/DB 快照一致且 runId/executionId 独立 |
| T9 | 延迟回包不串 + 生产口径（第 16–17 行） | ✅ | 1.2s 延迟采购 + 生产先完成 73.33；零计划「无数据」；跨期排除；非行比例平均 70% |
| T10 | 统一入口关闭显式降级/恢复（第 18 行） | ✅ | 关⇒`UNIFIED_QUERY_NOT_BOUND` 显式；开⇒`unifiedQuery` 追溯；factsDigest 一致 |
| T11 | 登出重登恢复（第 19 行） | ✅ | 真实口令登录；只读恢复不新增会话/运行 |
| T12 | 撤组织 B / 撤应用授权 / 回退版本（第 20–22 行） | ⚠️ 失败（3 行） | 契约主路径通过；**发现并复现缺陷 D-Q4D06-01（旧运行详情泄漏旧 140）与 D-Q4D06-02（撤应用授权后分析面旧链接/报告/复制仍可读）**，按纪律只登记不改产品 |
| T13 | 第 23 行脱敏标识交 D07 | ✅ | `deliverables/d07-l3-handoff-identifiers.json/.md`；扫描 0 命中 |
| T14 | 汇总 23 行实测表 + 六回执 + 审计证据 + 缺陷/交接 | ✅ | `deliverables/l1-d06-actual-table.csv`、`six-receipts.csv`、`audit-evidence.json`、`defects-d06.md`、`handoff-d07-d08.md` |
| T15 | 前端契约 vitest | ✅ | 2 文件 36 passed，exit 0 |
| T16 | `git diff --check` + 本地提交 | ✅ | 仅新增本包目录；不 push/不合并 |

**结果**：23 行 **通过 20 / 失败 3 / 待验 0 / BLOCKED 0**；6 份独立回执齐；共享 5433 零写入；采购业务表零写入；零外发。
