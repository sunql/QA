# P0-08 任务清单（T01–T08）

| T | 状态 | 实际改动 | 证据 | 下一步 |
|---|---|---|---|---|
| T01 路径清单 | 完成 | `routes.csv`（22 条路由/面：messages、delete、export、usage、usage/list、hypotheses、chat、stream、resume、doc_qa、wiki_qa、chat-history、sessions、global usage ×3、evidences ×3、suggest、home recentQuestions、research ×3） | `routes.csv` | 复核者按 CSV 抽检 |
| T02 固定旧行为 | 完成 | 旧套件 4 条 `untagged_legacy_*` 改为「拒绝」，2 条 home 用例改为「无主不可见」，evidence ACL 1 条改为 403；保留本人/管理员场景；未删除任何旧测试 | `baseline.md`（RED：9 failed / 16 passed；GREEN：25 passed） | — |
| T03 先封闭历史入口 | 完成 | 统一 `assertSessionOwnership`：登记表 ∪ 消息行归属；无主/冲突/他人拒绝；写入口 `claim=True` 原子认领；列表在分页/计数前过滤；拒绝发生在正文/上下文/模型/文件/台账之前 | `design.md §1–§3`；`test_p0_08_acceptance.py` C01–C04/T06 | — |
| T04 隔离与回填 | 完成（预演+台账；未执行生产回填） | 迁移 0205 三表；`session_ownership_backfill_service` 分类（personal/organization/public/unknown/conflict）、只读 dry-run、批次条件更新；CLI `scripts/session_ownership_backfill.py` | `rollback.md`；`verification.md §回填演练`；`evidence/p008_dryrun.json` | 生产回填由运维包另行批准执行 |
| T05 公共示例和新写约束 | 完成 | `public_example_service`：独立 sessionId + 脱敏副本 + `is_public` 登记；写入口只经守卫认领；管理员访问「有明确归属且自己不在其中」的会话写 `SESSION_ACCESS` 审计 | C04/C06；`test_p0_08_acceptance.py` | 组织归属自动分配需成员授权，登记为待决 |
| T06 验证读写与副作用 | 完成 | 甲/乙三渠道读删导出用量假设/流式；测试替身记录模型调用、消息、费用、附件、PDF 流水前后差 | `test_p0_08_acceptance.py::test_t06_*`、C02 | — |
| T07 验证撤权与恢复 | 完成（P0-07 就绪后闭环） | 历史回放 / 续问 / 导出 / 证据 / 费用读面接入 `sensitive_access_gate.revalidateSessionDataAccess`（失权 403、权威不可用 503）；无法确定影响范围时按消息隔离（历史 SQL 无法归因 / 所需表失权 / 引用文档失权）；恢复授权后再次可见 | `test_p0_08_c05.py`（7 条）；`test_c05_revoked_permission_denies_authoritative_read`；`verification.md` §2 C05 | 安全复核：C05 二次授权与隔离口径 |
| T08 回退回填批次 | 完成（演练） | `rollback` 按批次：插入型删登记行、更新型恢复原归属；版本变化进 conflict；回退后仍使用严格守卫 | `verification.md §回填演练`；`evidence/p008_apply.json`、`evidence/p008_rollback.json` | 生产批次回退在运维包执行 |

## 未决 / 交接

- **C05 已闭环**（P0-07 就绪后）：历史回放 / 续问 / 导出 / 证据按当前权限复核；
  无法确定影响范围时隔离相关回答。残余边界见 `verification.md §6`：
  会话级「任一表授权」闸 + 消息级失权表隔离，**未**逐字重扫保留授权内
  历史正文的聚合数值（新查询已由执行层拒绝）。
- **组织归属**：分类与台账已实现，但「成员授权 → 指定归属者」需组织 ACL 决策；`apply` 默认跳过 organization。
- **相似问法集合**：按命中 sessionId 回查归属已收紧；Milvus 集合本身仍无 `user_id` 字段，长期方案是在写入时落 user_id（需 Milvus schema 变更，另包）。
- **管理员审计量**：仅对登记表归属他人的会话写 `SESSION_ACCESS`，避免对存量无主会话产生海量审计。
