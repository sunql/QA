# INT-08 · B03-QA 性能归因与发布恢复 · tasks

状态图例：✅ 完成（有本地实测证据）｜◐ 部分完成（小样/守卫完成，全量受阻）｜⛔ 阻塞（依赖外部权限/环境）
｜↻ 复用既有证据（同版/已合并，仅登记）

## Δ 首项差异验证

- [x] 逐组登记 #282 方案对应开关、实际依赖、集合与计时字段（见 `design.md` §1 / `baseline.md` §2）。
- [x] 复核 #279 兼容范围：`pymilvus 2.4.15` 下 B03-MV 删除/查询/超时路径真实 Milvus 复验（小样通过）。
- [x] 实现四组环境指纹与冻结三轮同版校验守卫（`scripts/ci/b03_experiment_guard.py` + 单测）；
      四组「仅批准变量不同」与缺轮/混版拒绝有本地实测（见 `verification.md`）。
- [ ] 四组真实隔离服务的实际环境指纹比对（需四组独立 PG/Milvus/Neo4j + CI 权限）⇒ **阻塞**。

## T01 建立差异表

- [x] B03-PG / B03-MV / B05 分析器的入口、调用链、数据读写、权限、开关、测试与既有证据逐行登记（`design.md` §1）。
- [x] 冻结本包样本与比较基线（`baseline.md`；旧 SHA `29e189eb` 三轮仅诊断、不拼轮）。
- [x] 初始缺口表（`baseline.md` §5）：守卫、跨域同名、200 页残留断言缺；四组全分片/冻结三轮/迁移恢复阻塞。
- [x] 既有实现复用结论：默认 `full` / `false` / 向量同步 `true` 保持保守，不重写已合并实现。

## T02 核对开关与实验目录

- [x] 核对真实开关与优先级（`QA_TEST_PG_RESET`、`WIKI_BATCH_VECTOR_DELETE_ENABLED`、`WIKI_VECTOR_SYNC_ENABLED`）。
- [x] 固定「不同组共用库或向量集合 ⇒ 拒绝运行，输出独立环境标识」的输入与断言（单测 + CLI 实测）。
- [x] 输出独立脱敏环境标识（`group --json` / `matrix --json`；拒绝共享 PG 库/服务、Milvus 库/集合/服务、Neo4j 服务）。
- [x] 单组驱动脚本 `tools/run_b03_group.sh`（先过守卫再跑 pytest，落盘 env/files/phases/operations/exit-code）。
- [ ] 四组同时隔离的实验目录/服务准备（本机仅单 Milvus 实例 + 单 PG 5434）⇒ **阻塞**（见 `summary.md` 阻塞清单）。

## T03 比较 A/B 并核清理范围和序列

- [x] 小样实测：同一独占库交替 full / selective 各 5 轮（稀疏 1 行），输出真实表数与耗时（`evidence/pg-reset-samples.json`）。
- [x] `test_b03_pg_reset.py` 针对性回归（PG 基线与序列/闭包/顺序/计量）在当前 main 上复跑（见 `verification.md`）。
- [x] `PG01–PG08` 覆盖矩阵复用既有归档 PASS 证据（`2026-12-18-v14-b03-pg/reset-matrix.csv`）。
- [ ] 全分片 A/B 累计执行器降幅 ≥15% 与最慢片中位数不增加 ⇒ **阻塞**（需四组隔离 + 完整 4 分片运行）。

## T04 比较 A/C 并核真实向量

- [x] 补跨域同名断言：`test_int08_cross_domain_same_name_only_target_removed`（同标题跨维度/近似 ID 保留页不误删）。
- [x] 补 200 页真实 Milvus 残留断言（MV02[200]：1 delete + 1 flush + refresh 后目标 `page_id` 残留 0）。
- [x] 真实 Milvus 小样：200 页命中、空命中、跨域同名、10 页开关交替（`evidence/pytest-targeted.log`：
      200 页 delete=1/flush=1/1.593s/残留 0；10 页 9.958s→1.700s；45 passed / exit 0）。
- [x] 复用既有 MV01–MV08 与 M3.3 检索保护 PASS 证据（`2026-12-18-v14-b03-mv/flush-matrix.csv`）。
- [ ] 全分片 A/C 对照与请求耗时中位数下降（全量）⇒ **阻塞**（小样同库顺序执行，不能替代全分片）。

## T05 交错跑全分片并与 D 对比

- [x] 交付可直接执行的四组 × 分片运行手册与脚本（`runbook.md` §4、`tools/run_b03_group.sh`、`runs_template.csv`）。
- [ ] `ABCD` / `DCBA` / `BADC` 三轮共 12 份分组记录与 D 的交互影响分离 ⇒ **阻塞**
      （缺四组独立服务/远程 runner 调度与时长预算；**不宣称已完成隔离归因**）。

## T06 复核新增测试文件

- [x] 未新增 integration 文件；新增 1 个 unit 文件 + 在既有 integration 文件补 1 节点，
      已声明 CI 节点基线需重算（文件清单不变；不改 `baseline.csv` 与 CI 分片配置）。
- [x] 冻结三轮同版校验守卫（`rounds --manifest`）+ 合成/负例单测（缺轮、重复、混版、未完成拒绝）。
- [ ] 冻结候选相同 SHA 连续三轮完整 CI、核心节点/覆盖率/跳过/独立门禁 ⇒ **阻塞**
      （无远程 CI 触发权限与固定 runner/镜像；提供 `rounds.json` 模板与校验命令）。

## T07 跨模块联验

- [x] 核对迁移单头 `0225`（`alembic heads`）与测试库升级路径（`_ensureSchema` → `alembic upgrade head`）。
- [x] 测试库真实备份→恢复→对账小样（0225=0225；53 PASS / 3 SKIP / 1 FAIL=P-01 空发布指针夹具；
      `evidence/restore-check-0225.log/csv`，临时恢复库已 DROP）。
- [ ] 迁移 0225 恢复后复查授权/旧权限不重授与完整样本（已发布文档/归属/证据/撤权）⇒ **阻塞**
      （需独立可销毁恢复实例、授权/撤权样本、备份窗口与 D 线配合；拒绝在生产演练）。
- [x] 与 INT-07/OPS-02 的交接材料：`runs.csv`、`runbook.md`、证据目录与 SHA256 清单。

## T08 恢复和交付

- [x] 恢复默认检查器 `restore-check` 实测（`full` / `false` / `true` 通过；`selective` 拒绝退出码 2）。
- [x] 单测固定保守默认契约（`resolveResetMode(None)=full`、`wikiBatchVectorDeleteEnabled=False`、
      `wikiVectorSyncEnabled=True`）。
- [x] 六件套 + `runs.csv` + `runs_template.csv` + `runbook.md` + 证据目录归档（`Harness/changes/2026-12-22-v15-int08/`）。
- [x] 回退步骤与历史残留只读对账入口登记（`rollback.md`；不自动重删）。
- [ ] 全量恢复后重跑关键正反例（需 T03–T07 的环境恢复）⇒ 待阻塞解除后执行（本地默认值/关键小样已验）。
