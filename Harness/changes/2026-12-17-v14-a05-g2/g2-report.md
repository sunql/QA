# G2 报告（A05 · 汇总判定）— V1.4 W1 首日

批次：smoke-v14a05-w1-00（7×00）/ smoke-v14a05-w1-4mode（7×4 冒烟）｜
SHA：`4bc4170d`｜环境：`local-pg:qa_metadata_test_v14a05@localhost`｜
夹具哈希：`e004c8193b4f…`｜统计日 2026-12-14。

## 三项判定（任务书 A05.06）

| 判定项 | 结论 | 依据 |
|---|---|---|
| **技术执行** | **通过（本轮口径）** | D1–D7 × 00 模式 7/7 PASS（真实 PG 只读链路）；四模式冒烟 28/28 PASS；主记录 35 条全部唯一键、attempt=1、执行号独立；A05 套件 34 绿 + 起始回归 128 绿。 |
| **正式评分** | **BLOCKED（外部待验）** | 业务批准 = 0（A04 precheck exit 3；approvedSetSha256 = 空集哈希 `e3b0c442…`）；正式 160 条唯一主记录未产生（160 槽位已建）；正确率/引用准确率 = **unknown**（分母为空，不写 0）。 |
| **业务批准** | **未获得（不代签）** | 签核唯一来源 = cases.jsonl 的 review_status/reviewer_ref，当前全 candidate；待业务负责人。 |

## 边界声明

1. 技术执行判定覆盖**数据路径**（真实 PG + 只读守卫 + 确定性 SQL + 期望对照）；
   LLM 生成/答案/引用阶段未验证（本地模型不可达 + key 为空）——该边界在
   runs.jsonl 每条主记录的 `flags_effective` / `unified_adapter_engaged` /
   `sql_digest` 中可复核。
2. `mode-diff.csv` 的 SAME 仅证明「模式开关登记正确 + 数据路径不变」；
   条款增强语义（10/01/11 的增强效果）待 LLM 可用后按 A05-C02 全口径复验。
3. D5「A 组织正文及证据均不可见」本轮交付的是**数据面**证据
   （A 组织谓词下 matched_rows=0、A 聚合不含 D5）；答案正文语义待答案阶段。

## 下游接收

- **D07/业务负责人**：runs.jsonl、mode-diff.csv、本报告、replay.sh、失败与重试记录。
- **A04/业务**：批准集非空后即可启动正式 160 条实测（复跑命令见 replay.sh）。
- **A01/A02**：正式批次需按 event-contract 接入真实执行号（本轮主记录执行号为
  运行器自取号，已如实标注）。
