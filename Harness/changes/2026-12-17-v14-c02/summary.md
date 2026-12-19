# C02 · 交接摘要（Harness V1.4 · FIX-05：V18、V19、V20、V37）

- **日期**：2026-12-19　|　**分支**：`feat/v14-c02`（基线 origin/main `85d10606`，未 push、未开 PR）
- **六件套**：task.md / design.md / verification.md / rollback.md / summary.md / deliverables/（cleanup-diff.csv、wiki-retry.csv、review-audit.csv、V37决策单.md）

## 一句话结论

**C02.01-C02.04 全部执行完毕：1 处实证缺陷修复（wiki 向量同步双重调用）+ 12 个新用例全绿 + 全量定向回归 225 passed (exit 0)；既有保护零重写；删除类测试全部落在专用副本；V37 风险分级已交决策单，未批准零流程/权限面落地。能否交接=是；能否验收=是（C02-C04 为现状取证 FAIL→决策单，符合任务书"按实证修复或登记"口径）；允许启用=是（对 wiki 向量同步修复，可独立启用）。**

## 提交清单

| 提交 | 内容 |
|---|---|
| `78c29ad0` | C02.01 四维对账补测（3 用例） |
| `2b5ee34c` | C02.02 向量同步修复 + 3 缺口用例（RED→GREEN） |
| `fab50abe` | C02.03 审核路径 5 用例 |
| C02.04 提交 | V37决策单 + 三 CSV 交付物 |
| 归档提交 | 六件套 |

## 逐项结论

| 项 | 登记 | 结论 |
|---|---|---|
| C02.01 | 已有证据为主 + 仅补测 | 相邻前缀（目录 1000001/10000010、版本 1/11、运行 1/10）三组字符串前缀相邻全隔离；多版本指针解除→v1/v2向量→图→产物→DB 单次提交顺序链可观测；对象存储失败补偿：审计标记 + 按前缀重试不误删源原件。**数字**：本目录对象计数 ≥2、相邻目录 0 波及、残留 2 类逐项解释（cleanup-diff.csv）。**挂账**：影子侧失败无自动重试队列（现状：审计标记 + 手工 CLI）→ D07 |
| C02.02 | 已有证据 + 1 修复 + 3 补测 | page_id=PAGE-{SLUG}-{8hex}（sha256(sourceRef,title,content) 长度前缀），重复导入=skip/SUCCEEDED、同键不同指纹=显式失败四证不覆盖、删除重建=同键新行无 tombstone、分类失败=页导入 dimension=None+缺口入 error_message（0 页级重试，LLM 主→备 1 次）。**修复**：wiki_import_service 收尾段开关内 1 次+无条件 1 次 ⇒ 开=2/关=1（RED 实测）→ 删无条件调用 ⇒ 开=1/关=0（GREEN） |
| C02.03 | 已有证据 + 仅补测 | 路径 A（文档关联）：终态/操作者/CAS 完备；**审计零行**（V20 缺口，零值断言固化）；REJECTED 不在 dedupe 集 ⇒ 同三元组重进队（旧行可追溯、非无痕，但新旧行无关联键）；partial 索引不含 relation_type（已有证据）。路径 B（合同条款）：审计全留痕（本轮补钉成功链路 APPROVE/REJECT 行 + actor + decisionNote）、四眼强制、MERGED **死状态占 acceptanceRate 分母**（ops_dashboard 归属 D 线）。异常明细全量在 review-audit.csv |
| C02.04 | 建议稿（V37决策单） | 风险分级：条款 ACCEPT 与文档删除=**HIGH（建议双人）**（图侧不可逆 / 授权面缺口：删除路由 getCurrentUser+密级闸不生效——取证见 review-audit.csv V37 行）；路径 A 复核=MEDIUM（先补审计+四眼）；导入/重跑/CLI=LOW 全留痕即可。**前后差异 6 项** + R-A01-01/02 登记在决策单；未批准未实现任何一项 |

## 下游接收

- **B01**：产物清理/向量回收已按 `v14-b01-version-manifest-v1` 口径对账（chunk_id `v{vid}r{run}s{seq:04d}`、run 级回收）；B01 合并 main 时其 handoff-manifest.json 应随迁。
- **D07**：cleanup-diff.csv 的自动重试队列挂账 + review-audit.csv 的 V20/MERGED/删除授权面三项风险取证（G1 输入）。
- **B03/B05**：新增 3 个 integration 测试文件 ⇒ integration 分片（排序后下标 mod 4）归属右移，见 verification.md §6。
- **A01**：R-A01-01 落地后请改写两条固化现状用例（role-boundary.md §4）。
- **审批人**：V37决策单.md（建议稿，逐项待裁决）。

## 未执行 / 阻塞

- 无未执行项。环境依赖（PG 5434 / Milvus 19530 / Neo4j 7688 / MinIO）本轮全部实测可用；复跑命令见 verification.md §4/§7。
- 数字 unknown 项：无（全部计数实测）；**未伪造任何审核/签核记录**（V37 决策单明确标注"建议稿/未批准"）。
