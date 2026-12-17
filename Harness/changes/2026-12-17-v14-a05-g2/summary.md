# A05 · P0-05 摘要（V1.4 W1 首日 · 四模式融合问答运行器 + D1–D7 00 模式实跑）

日期：2026-12-18（目录沿用派单指定名 `2026-12-17-v14-a05-g2`）
分支：`feat/v14-a05`（基线 origin/main `712dc73a`）· 运行器提交：`4bc4170d` · 未 push、未开 PR（按隔离纪律，合并由负责人执行）

## 复用（不重造）

- A04：`fusion/` 契约与评分器（schema/approval/scoring/manifest/association）、CLI `p1_09_review.py`、40 题题库 `fixtures/fusion/cases.jsonl`；
- A02：`event-contract.md`（执行号/幂等/attempt 契约，主记录字段对齐）；
- A03：`coverage-denominator.json`（分母口径）；
- A01：`entry-map.csv`（开关与统一适配器口径）；D04：`route-policy.csv`；
- 夹具真值：`fusion/procurement_fixture.py`（D1–D7，sha256 `e004c819…`）。

## 新增（文件 → 职责）

| 文件 | 内容 |
|---|---|
| `backend/scripts/eval/fusion/main_record.py` | 唯一主记录（batch+question_id+mode，attempt==1）+ 台账唯一性 + 重试单列 |
| `backend/scripts/eval/fusion/mode_flags.py` | 四模式 ↔ 开关映射 + 模式隔离会话/缓存键 |
| `backend/scripts/eval/fusion/procurement_db_fixture.py` | D1–D7 真实 PG 夹具 + 冻结只读检查（期望值全取自夹具） |
| `backend/scripts/eval/run_fusion.py` | plan / smoke / diff CLI；拒绝生产配置；断点续跑 |
| `backend/app/tests/unit/test_v14_a05_main_record.py`（20）· `backend/app/tests/integration/test_v14_a05_runner.py`（14） | 单元 + 真实 PG 集成测试 |

## 实测结论（逐项）

1. **D1–D7 × 00 模式：7/7 PASS**（exit 0）——D1 逾期 30、D2 今日不逾期、D3 结清、D4 单列异常、**D5 A 组织不可见（matched_rows=0）且 A 聚合 2 行/60 件**、D6 冲销后逾期 30、D7 已关闭排除。
2. **四模式冒烟：28/28 PASS**；mode-diff 21 行全 SAME（口径限定：数据路径不变，非增强语义生效）。
3. **A04 消费**：precheck exit 3（批准=0）、manifest 空集哈希、checklist 160 行、score 门禁正确拒绝。
4. **主记录结构**：35 条实测记录 + 160 槽位计划，唯一键验证、执行号独立、开关登记逐条可复核。
5. 未执行项（真实 LLM 管道、冲突/撤权场景、正式 160 条、C06 指标）全部 BLOCKED/NA 并给出复跑命令，未填本轮通过。

## 三判定

- **能否交接：能**（代码 + 测试 + 归档 + 复跑脚本齐备；边界如实声明）。
- **能否验收：本轮口径能**（A05-C01 数据面 + A05-C04 结构层通过；C02 部分；C03/C05/C06 明确 BLOCKED 依赖外部签核与 LLM 环境，不代签）。
- **能否启用：技术执行判定可作候选预跑基线；正式评分/切流不可启用**（批准=0 + LLM 答案阶段未验证，按总控 §5「未满足时只演示已验证范围」执行）。

## 阻塞与下一动作

| 阻塞 | 责任方 | 解除后动作 |
|---|---|---|
| 本地/授权 LLM 不可用（11434 探活失败、key 空） | 执行环境/负责人 | 起 ollama 或注入授权 key → 接入 chat 管道按 A05.03 全口径重放 |
| 业务批准 = 0 | 业务负责人（A04 配合） | 批准集非空 → 正式 160 条实测 + `p1_09_review score` 正式口径 |
| C01 原文真值未到 | C01 | 交付后补 A05-C03 撤权/冲突场景 |
