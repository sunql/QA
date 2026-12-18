# B04 · FIX-02 回退方案与验证

## 1. 代码回退

- 本包代码全部位于 commit `bfaf5bf2`（单提交，基线 `712dc73a`）。
- 回退 = `git revert bfaf5bf2`（或发布镜像回滚到 712dc73a 构建）。无迁移 ⇒ **无需 alembic downgrade**，无数据回填。
- 新增文件（monitor / 两个 scripts / 两个测试套件）随 revert 一并消失，无残留状态。

## 2. 运行态回退（不回退代码时的止血）

| 场景 | 止血动作 |
|---|---|
| 异常自动判定（风险等级误判） | 停止对应入口（Chat 供应商风险 Agent / `GET /api/v1/supplier-risk/*`）——由发布负责人授权执行 |
| registry 快照不可信（`isReady()=False`） | 修复语义下系统自动返回 `UNKNOWN / registry_not_ready`（不会误降 LOW）；恢复手段：重启后端（lifespan warmUp + monitor 初始同步） |
| 跨进程通知异常 | monitor 启动失败不阻塞启动（降级为单副本 reloadOne 语义）；恢复：重启后端 |
| V16 脏行隔离 | 回退前：整页 422（旧行为）；回退后恢复旧行为，脏行需先修 DB 数据（以日志 `event=FEATURE_DEFINITION_ROW_UNREADABLE` 定位 id） |

## 3. 恢复上次有效快照的核对

1. 重启后端 → lifespan `seedFeatureRules + feature_rule_registry.warmUp`（幂等 upsert）。
2. 核对 DB 版本：`SELECT id, code, version, enabled FROM feature_rule ORDER BY id;`，
   与 `deliverables/registry-versions.json` 的 `rules` 数组比对（ID/版本/启用）。
3. 判定恢复：`GET /api/v1/supplier-risk/<key>`（seed 过 4 feature 的样例供应商）
   `levelSource` 应回到 `supplier_risk_score_main`；若返回 `registry_not_ready`
   说明注册表未就绪，按 §2 处理，**不得**当作 LOW。

## 4. 无法确认时的口径

- 无法取得专用环境复跑时，回退验证标记 **待评估（unknown）**，不填通过。
- 本包在生产未部署（未 push / 未开 PR / 未发版），生产回退暂无对象；上生产前按上述步骤在预发复跑 `reproduction/run_v14b04.sh`。
