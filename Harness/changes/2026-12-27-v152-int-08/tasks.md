# B5 · INT-08 性能、门禁及候选恢复 · tasks

状态：✅ 完成（有本地/远程证据）｜◐ 部分（小样/守卫完成，全量受阻）｜⛔ 阻塞（外部权限/环境）｜↻ 复用既有证据

## INT-08.T01 建立差异表

- [x] 记录实际 HEAD（`31f910ee`）、开关、隔离环境、迁移头（`0232`）、依赖、角色（`baseline.md` §1；`evidence/environment.txt`）。
- [x] 逐行标记 C01–C09 已满足/缺能力/缺证据/被阻塞、来源与责任人（`baseline.md` §4、`matrix.csv`）。
- [x] 复用既有实现（守卫/清理/批量向量/三方分析器）并只对受影响项回归。

## INT-08.Δ 性能与冻结门禁

- [x] 盘点 #305 以后新增节点：仅 #306/#307 在 3 个既有非核心文件 +11 节点；无新增文件/无核心节点变化/0 轮转（`baseline-diff.csv`、`evidence/core-collect.txt`）。
- [x] 追查独立门禁与工作流结论差异：cancelled→gate exit 3（STALE_RUN）、#934 success/failure 矛盾→gate NEW_FAILURES、success→gate success（`evidence/remote-runs.csv`、`verification.md` §4）。
- [x] 关联失败集合与分片结束标记：#934 shard0 status=1；#963/#964 status=0；main `31f910ee` 8 分片均有标记（`evidence/remote-runs.csv`）。
- [x] 与 C1 重放 Milvus 旧行负例：既有 `test_b0102_legacy_row_without_version_is_not_published` 单跑/重复/同文件回放（见 verification §5；`evidence/pytest/`）。
- [x] 保存实际失败响应（#934 日志摘要）与待验说明；不用模拟成功替代外部证据。

## INT-08.T02 定位断点并先交样例

- [x] 核对 #305 以来收集节点与第十一次 `baseline.csv` 差异：差集 0/0、文件数不变、分片不变（`baseline-diff.csv`）。
- [x] 只对变化重算结论：本轮无需重算；保留分片分配和门槛（未改）。
- [x] 逐项记录 workflow、job、attempt、结束标记与退出码（`evidence/remote-runs.csv`）。
- [x] 交接协议版本（`v1.5.2-int08.1`）与拒绝样例（`evidence/guard/*.err`、`rounds.json`）；标明当前可用范围（单实例/small sample）。

## INT-08.T03 增量接入

- [x] 四组配置矩阵与环境守卫在 31f910ee 重跑（单测 29 passed 含 12 守卫 + 17 B05；CLI 共享拒绝 exit 2、隔离接受 exit 0）。
- [ ] 四组 ABCD、DCBA、BADC 交错执行（12 份分组记录）⇒ ⛔ **阻塞**：本机仅单 PG/Milvus/Neo4j 实例；守卫拒绝共享；需要 4 套隔离服务 + 远程 runner 调度。
- [ ] 分离计时开销与交互影响、核最慢片 ⇒ ⛔ **阻塞**（依赖上项；本包已提供逐片运行脚本与记录列）。
- [x] 隔离集合与 C1 重放 `version_id=0` 负例：本地隔离库/集验证被拒且旧版仍有效（见 verification §5）。
- [x] 「先写暴露差异的断言 + 最小修复」：见 verification §6（测试可见性前提修复；不改断言/生产语义；或按上游缺陷登记）。
- [x] 上游缺陷只交复现与消费端契约测试（`evidence/milvus-visibility-probe.txt` + 既有负例用例）。

## INT-08.T04 异常与恢复

- [ ] 冻结后连续三轮完整 CI，与 12 份分组记录分开 ⇒ ⛔ **阻塞**：不 push/不触发远程 CI；候选未冻结；镜像 digest 未固定。已交付 `rounds.json`（1 轮真实 + 缺轮拒绝）。
- [x] 核独立门禁：记录缺标记/取消/跳过分别记录（`evidence/remote-runs.csv`；main31f 有标记、cancelled 无标记、跳过合计 59）。
- [x] 在独立恢复库验证授权和数据对账：0232 备份→恢复 57/57 PASS；授权/撤权对账 PASS；负例注入 FAIL；重恢复 PASS（`restore.md`、`evidence/restore/`）。
- [x] 分别保存执行前、拒绝时、恢复后的可核查记录（`evidence/restore/before-source.txt`、`auth-reconcile-negative-regrant.*`、`auth-reconcile-after.csv` / `verify-backup-restore-0232.csv`）。

## INT-08.T05 完整走查

- [ ] 分组运行 ABCD、DCBA、BADC 保留 12 份记录 ⇒ ⛔ **阻塞**（同 T03）。
- [ ] 另冻 SHA、镜像、依赖和配置，连续三轮完整 CI，演练回退与恢复 ⇒ ⛔ **阻塞**（三轮）；回退默认值本地已验。
- [x] 无界面任务：交命令、原始摘要和退出码（本包无页面/UI）。

## INT-08.T06 执行场景回归

- [x] 按第 4 节覆盖九行（`matrix.csv`、`verification.md` §8）：先核对已有测试与输入，再补未覆盖正反例（恢复负例、Milvus 可见性复现）。
- [x] 重点验证「同一 SHA、镜像和配置三轮均有完整门禁结论，不能拼历史轮次」：守卫拒绝缺轮/混版；仅 1 轮真实完整结论，已登记阻塞。
- [x] 缺实例、身份或批准记录单列（C04/C05 阻塞；生产未知项不写 0），不降级验收标准。

## INT-08.T07 跨包联验

- [x] 向 D1、D4、发布负责人交付 `baseline-diff.csv`、`matrix.csv`、`rounds.json`、`restore.md`（本分支归档；待推送交接）。
- [x] 记录同一业务样本/版本/运行号与映射（#934/#963/#964/51965449760；`evidence/remote-runs.csv`）。
- [ ] 接收方回执 ⇒ 待交付后由 D1/D4/发布负责人反馈；协作方未就绪时已完成独立验证。

## INT-08.T08 回退与移交

- [x] 交分片耗时（main 31f 各片：3243/3528/4765/3870s，最慢 s2）、交互影响（待四组）、计时开销（待三轮）、覆盖率（CI 无全局覆盖率报告 ⇒ 待验）；独立门禁单列（success 与 failure 场景已记录）。
- [x] 恢复 full 清理及原默认值：`restore-check` exit 0（`full/false/true`）；`selective` 被拒 exit 2；向量同步未关闭。
- [x] 默认恢复后重跑关键正反例（见 verification §7）；保留失败原件（#934 日志、负例注入记录）。
- [x] 不可用依赖保留待验，不修改测试门槛；无越权/泄露/业务写入（本包未触生产）。
