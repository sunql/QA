# P0-06 第一批（V1.2）— tasks.md（逐项）

任务书：`docs/1211/1214/QA_Batch1_9_Harness_V1.2/01_P0-06_测试与发布基线_Harness_V1.2.md`
基线：`feat/p006-test-baseline` @ `898105f4`（origin/main）
日期：2026-12-14

| 任务 | 状态 | 证据 / 说明 |
|---|---|---|
| **T01 锁定测试集合（R1）** | ✅ 本批完成 | `baseline.md` + `baseline.csv`（1136 行：9 job / 41 core-suite / 482 core-node / 604 unit-file）。旧 41 套：缺失 0、重命名 0、新增（相对 #602）5 文件。复跑命令见 baseline.md §4 |
| **T06 验证门禁强制性（R3）** | ✅ 本批完成（分类 + 本地负例） | `gate-diff.md`：#602 gate 退出码 **6 = CI_SURFACE_CHANGED**（配置变更类，非新增失败；非旧 exit 5）；净新增 0 / 净丢失 0；核心集合 OK；日志 404 记录待核；分支必需项 `merge-gate / failure-set-diff`。本地负例 96 passed（含 `test_real_absolute_verdict_is_red_when_core_fails` 等） |
| T02 复现环境差异（R1） | ⏳ 未做（下一项） | 专用 PG 已备（`qa_metadata_test_p006`）、测试库已迁移到 0210；MinIO/隔离命名空间复跑待在下一轮 |
| T03 清理密钥豁免（R2） | 🟡 已核实「零豁免」事实，缺口仅补证 | `.github/ci-known-flaky-tests.json` = `{"entries": []}`（零豁免）；#602 9/9 job success（无失败需要豁免）。无需代码改动（任务书：零豁免有证据则结束本项，不改密钥初始化） |
| T04 验证对象存储（R2） | ⏳ 未做 | 待核对旧 15+7+2+5=29 项对象存储测试与真实 MinIO 读写 |
| T05 校验迁移和镜像（R2） | 🟡 部分 | 已做：本分支 `alembic heads` = 单头 `0210`；空库 `qa_metadata_test_p006` `alembic upgrade head` exit 0。待做：脱敏旧库升级、linux/amd64 镜像启动/带身份查询/对象读写、备份恢复耗时 |
| T07 同版本三次复跑（R3） | ⏳ 后置（等 P0-09 汇总新增节点后冻结） | 现有同 SHA 三轮只有旧 `be7a2247`（见 `Harness/changes/2026-12-13-p009-joint/runs.csv`），**不能当作最终候选** |
| T08 恢复演练（R4） | ⏳ 后置 | 同 P0-09 联合做 |
