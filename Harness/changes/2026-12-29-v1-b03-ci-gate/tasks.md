# B03 · CI 与 Merge Gate 独立复核 — tasks

| # | 任务（任务书 §2） | 状态 | 证据 / 备注 |
|---|---|---|---|
| 1 | 重新拉取 #380 head、main SHA、必需检查与 actions run | DONE | `baseline.md` §1.3–1.4；`artifacts/pr380*.json`、`branch-protection-main.json` |
| 2 | 验证失败归因（代码/超时/取消/环境/检查关联） | DONE | `design.md` §3 根因分类表；PR #380 gate = 检查关联（CI 面策略），非代码失败 |
| 3 | G380 逐条件结论 | DONE（main CI 结果见 verification §2） | `verification.md` §1 |
| 4 | 判断并完成（或回退）上一位「gate title」改动 | DONE | 判定为真实呈现缺陷修复；补完 workflow 采用条件与提示二选一；见 `design.md` §4 |
| 5 | 独立验证 5 条线索 | DONE | `design.md` §2.1–2.5（exit 语义 / exit 6 成因 / 分片时序 / concurrency / CI 面清单） |
| 6 | #375–#379 无遗留独有变更复核 | DONE | `baseline.md` §1.5（逐文件与 origin/main 零差异） |
| 7 | 影响测试表（#333–342、#369–374、#380、#381） | DONE | `impact-test-matrix.md` |
| 8 | 修复真实门禁缺陷（最小改动 + 可回退） | DONE | 4 文件；`artifacts/fix.diff`；`rollback.md` |
| 9 | 本地门禁相关单测回归 | DONE | `verification.md` §3（6/6 新用例 + 既有 CI 套件） |
| 10 | R18 G1 11 项 + J04/J07/J08 证据整理 | DONE | `verification.md` §4；引用原 INT-07 `G1.md`/`J04-decision.md`/R14 `J07-J08.md` |
| 11 | K 冻结后同 SHA 三次完整 CI | NOT_RUN（计划已交） | 计划见 `design.md` §7；K 未冻结，不伪造运行 |
| 12 | 提交并推送分支（不开 PR、不合并） | 见 `summary.md` | `feat/b03-ci-gate-review` → `origin`；控制器负责 PR/合并 |
| 13 | 六项交付（baseline/design/tasks/verification/rollback/summary） | DONE | 本目录 |

## 不做 / 边界

- 不改分支保护、不自动合并、不推生产、不改 concurrency/超时阈值/CI 面清单（只上报建议）。
- 不重复 B05 性能（R20 12 组）、不替代 D 线业务路径（L1/L2/L3）或 D06 最终签认。
- 不替 #381/#382 裁决。
