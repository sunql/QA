# C02 · 文档清理与知识复核 — 任务记录（Harness V1.4）

- **日期**：2026-12-19　|　**工作区**：`.worktrees/v14-c02`（分支 `feat/v14-c02`，基线 origin/main `85d10606`）
- **任务书**：`docs/1211/1214/QA_Harness_V1.4_W1-W4/C_文档与知识/C02_文档清理与知识复核_Harness_V1.4.md`
- **FIX-05**：V18、V19、V20、V37 → C02（总控 `00_总控与派单顺序.md` §3）

## 执行清单与登记

| 项 | 登记 | 结论 |
|---|---|---|
| C02.01 四维对账（目录/版本/运行/实体键）+ 失败补偿 | **已有证据为主 + 仅补测**（3 个新用例） | 已生效尾斜杠保护未重写；相邻前缀/多版本/失败恢复全 PASS；无自动重试队列挂账 D07 |
| C02.02 重复导入/同键不同指纹/删除重建/分类失败重试 | **已有证据 + 1 处实证修复 + 3 块缺口补测** | page_id 内容派生公式被钉住；无静默覆盖、无漏分类；**修复向量同步双重调用缺陷**（RED→GREEN） |
| C02.03 两种关联审核路径复核 | **已有证据 + 仅补测**（5 个新用例） | 终态/操作者完备；路径 A 零审计（V20 缺口固化）；REJECTED 重进队取证；路径 B 审计/四眼完备；MERGED 死状态占分母 |
| C02.04 建议变更全留痕 + 高风险双人复核 | **V37 决策单（建议稿）** | 风险分级 + 前后差异交审批人；未批准不实现（零权限面/流程面改动） |

## 验收矩阵（任务书 §4）

| 用例 | 判定 | 证据 |
|---|---|---|
| C02-C01 删除 run 1 ⇒ run 10 完整、版本/目录独立序列正确 | **PASS** | `test_prune_prefix_does_not_touch_other_runs`（已有）+ `test_cleanup_reconciles_four_dimensions_without_adjacent_prefix_bleed`（本轮：目录 1000001 vs 10000010、版本 1/11、运行 1/10 三组字符串前缀相邻） |
| C02-C02 对象存储失败后恢复：可重试、不误删保留原件、残留逐项解释 | **PASS** | `test_artifact_cleanup_failure_compensation_and_retry`（残留①派生产物=可重试回收；②源原件=设计永不删，重试后字节不变） |
| C02-C03 相同输入重试与冲突指纹：统计一致、不误覆盖 | **PASS** | dedup_api/retry_api（已有）+ `test_rerun_all_skipped_batch_status_succeeded`、`test_same_page_id_different_fingerprint_never_overwrites`（本轮：content_hash/正文/标题/维度四证不覆盖） |
| C02-C04 拒绝后重新抽取：按既定规则处理、可追溯、禁止无痕复活 | **FAIL（现状取证）→ 决策单** | `test_rejected_triple_is_requeued_by_next_extraction`：旧行保留 REJECTED+reviewedBy（可追溯、非无痕），但同三元组重新进队且新旧行无关联键；修复方向二选一已写入 V37 决策单 |

## 红线遵守

1. **未重写已生效保护**：`document_artifact_cleanup.deleteParseArtifacts` 尾斜杠保护原样消费（diff 中该文件零改动）；CLI prune/verify/rebuild 未动。
2. **删除测试只在专用数据副本**：全部落 `qa_metadata_test_v14c02`（localhost:5434，alembic head `0218`）+ 真 MinIO（测试专用随机 catalog id）+ Milvus 独立库 `qa_v14c02`（本轮新建，仅记录型打桩断言 run 级回收，不插向量、不 drop 任何既有集合）+ Neo4j `bolt://localhost:7688`。未触碰 `qa_metadata`/`qa_metadata_test`/其它 `qa_metadata_test_v14*`。
3. **边界**：索引语义完全遵循 B01 handoff manifest（`v14-b01-version-manifest-v1`）；生效绑定归 D03（未动）；`app/api/v1/router.py`（D09 判定死代码）未挂载。

## 交付物（→ B01/D07）

- `deliverables/cleanup-diff.csv`（7 行）
- `deliverables/wiki-retry.csv`（9 行）
- `deliverables/review-audit.csv`（11 行）
- `deliverables/V37决策单.md`（建议稿，未批准）

## 未执行项

- 无（任务书 §3 四项全部执行；§5 起始回归与定向套件全部实跑，见 verification.md）。
