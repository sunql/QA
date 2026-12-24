# B03-QA 任务清单

- [x] Q1 冻结基线（main SHA、#246 状态、482 文件清单、工具链 SHA256、SDK/主机信息）
- [x] Q2 实验设计与本地小样：组合候选 `789ae718` 上 3 轮 × A/B/C/D，每轮 26 用例（12/12 exit 0）
- [~] Q3 最终组合候选 `c3c7bd0e` 全分片对照
  - [x] Round 1：A（full/false）— 4/4 分片通过，4808 passed，job_sum 9405.0s
  - [x] Round 1：B（selective/false）— 4807 passed + 1 偶发失败（隔离复跑通过），job_sum 5936.1s（-36.88%）
  - [x] Round 1：C（full/true）— 4/4 分片通过，4808 passed，job_sum 9290.1s（-1.22%）
  - [x] Round 1：D（selective/true）— 4/4 分片通过，4808 passed，job_sum 5554.2s（相对 A -40.94%）
  - [x] Round 2：D（4/4 rc=0）、C（4/4 rc=0）、B（3/4 rc=0 + 1 超时失败，Neo4j 本地偶发不可达）— **pre-rebase 数据，仅方向性证据**
  - [ ] Round 2：A、Round 3 A/B/C/D — 因 main 前进到 `12077da8` 且候选需重建，**作废待新候选重跑**
- [ ] Q4 统一判定（四片累计执行器、最慢片、偏斜、PG/Wiki 分项收益、覆盖率与失败集合）
- [x] Q5 回退演练（D→C→B→A 各 19/19 passed；只读孤儿对账脚本真实库 rc=0）
- [~] Q6 归档（summary/design/tasks/verification/rollback/runs.csv/证据已生成；Round 2/3 补齐后定稿）

## 2026-12-19 main 推进后的重开事项

- [x] #248 / #249 rebase 到 `12077da8` 并推送（PG `a94922a9`、MV `17a587ef`）
- [x] 核对 C02 冲突面：C02 改 `wiki_import_service.py`，#249 零冲突；rebase 后本地回归通过
- [x] #248 夹具加固：跨 schema FK、活动并发会话、RESTART IDENTITY、实际行数 vs reltuples；三模式 48 passed
- [x] 两 PR 补 `ci-surface-ruling.md` 并在 PR 评论提交裁决材料
- [x] 新组合候选 `qa/v14-b03-final-r2` @ `c0d73a13` 已构建并冻结 496 文件清单（`full-r2/manifest/`，节点 4878）
- [ ] 等待两 PR 在 `12077da8` 上的新 CI 结果
- [ ] 在 `12077da8 + a94922a9 + 17a587ef` 组合候选（496 集成文件）上重建冻结清单并重跑三轮全分片 A/B/C/D
- [ ] 两 PR 合并后，按测试规范统一重算一次 `Harness/changes/2026-12-16-v13-b03-p0-06/baseline.csv`（+2 文件，不要逐 PR 重算）
- [ ] merge-gate `CI_SURFACE_CHANGED` 的书面豁免与最终合并评审
