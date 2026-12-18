# A05 · P0-05 设计（V1.4 四模式融合问答运行器）

分支 `feat/v14-a05`（基线 origin/main `712dc73a`）；运行器代码提交 `4bc4170d`。

## 1. 组件与职责（全部新增于 backend/scripts/eval，不复制既有服务）

| 文件 | 职责 |
|---|---|
| `fusion/main_record.py` | 唯一主记录结构与台账。主记录键 = `(batch, question_id, mode)`，`attempt==1` 恒唯一；重试 `attempt>=2` 单列（`withRetry` 派生新行，不改主记录）⇒ 「重试挑最高分」在结构上不可表达。字段 = 任务书 §3 建议字段 ∪ 总控 §4 最低字段集（task_id/case_id/commit/environment/fixture_hash/expected/observed/status/evidence/owner）。`status` ∈ PASS/FAIL/BLOCKED/NA。 |
| `fusion/mode_flags.py` | 模式位 ↔ 开关唯一口径：`00`→两开关全关、`10`→`CHAT_DOC_CONTEXT=1`、`01`→`CHAT_DOC_CONTEXT_SQL=1`、`11`→均开；`CHAT_DOC_CONTEXT_UNIFIED` 独立记录（本轮恒 0 ⇒ `unified_adapter_engaged=false` 如实登记）。会话号 `v14a05::<batch>::<题>::<模式>`、缓存键 `fusion:<题>#<模式>@<快照>` 均含模式 ⇒ **严禁跨模式复用回答缓存**（总控 §4）在结构上不可表达。 |
| `fusion/procurement_db_fixture.py` | D1–D7 真实 PG 夹具（独立 schema `v14a05_proc.proc_order_line`，行数据逐字取自 `fusion/procurement_fixture.py`）+ 00 模式冻结检查（每样例确定性只读 SQL + 期望；期望值全部由夹具聚合导出，不手写数字）。 |
| `run_fusion.py` | CLI：`plan`（160 主记录槽位 = 40 题 × 4 模式，计划非结果）/ `smoke`（真实执行，--modes/--batch/--out-dir/--samples 重放指定样例/--resume 断点续跑）/ `diff`（10/01/11 vs 00 对照 → mode-diff.csv）。退出码 0/1/2/3/4。 |

## 2. 执行链（smoke）

```
resolveDbUrl（回环 + qa_metadata_test* + 非生产，否则 exit 2）
→ os.environ["DATABASE_URL"] = url（旁路 evidence 落库钉死在同一测试库）
→ seedProcurementFixture（幂等：建 schema/表 + 清后插 D1–D7）
→ build_adapter(postgresql) + RequestScope(system)
→ adapter.execute_read_only（只读守卫 + SET TRANSACTION READ ONLY 库侧兜底）
→ evaluateObserved（逐别名逐键对照期望）
→ MainRecord（独立 execution_id、sql_digest、flags_effective 回读实际环境值）
→ runs.jsonl 追加（先台账唯一性校验后写盘）
```

## 3. 复用与分工（不重造）

- 题库契约/校验/评分/清单：A04 的 `fusion/schema.py`、`fusion/approval.py`、`fusion/scoring.py`、CLI `p1_09_review.py` —— 本轮实测其 `score` 对空批准集的正确行为（EMPTY_DENOMINATOR + accuracy=None + exit 3）。
- 分母：A03 `coverage-denominator.json`（七组样例口径；业务题分母由 A04 批准集给出，当前 = 0）。
- 执行号契约：A02 `event-contract.md` —— 主记录 `execution_id` 每条独立取号（UUID）；正式链路接入时按该契约从编排层取号。
- 开关与统一适配器口径：A01 `entry-map.csv`（`CHAT_DOC_CONTEXT_UNIFIED` 叠加语义）、D04 `route-policy.csv`。

## 4. 边界与已知限制（如实声明）

1. **LLM 生成/答案阶段未执行**：本地 ollama 不可达（`http://localhost:11434` 探活失败）、DEEPSEEK_API_KEY 为空 ⇒ keyless 路由按既有经验返回 500。冒烟执行的是**确定性数据路径**（真实 PG + 只读守卫 + 冻结 SQL）；冻结 SQL 代表 NL2SQL 在该问题下应产出的查询形态，其 `sql_digest` 入主记录保证可复现。
2. **不走表级 ACL user 作用域**：组织隔离由 SQL 谓词体现（`org_code='A'`）；权限面归 D 线核对（D01/D02）。冒烟不注册元数据库 DataSource。
3. 10/01/11 模式本轮只验证「开关登记正确 + 数据路径不变」，**不构成**条款/计划增强语义生效的证据。
