# P0-08 历史会话隔离 — V1.2 批次汇总

## 工作包信息

```
工作包  P0-08 历史会话隔离（派单序号 02/09，V1.2 增量）
基线    origin/main 6edf8468（计划审查基线 d4dfb459）
分支    feat/p0-08-history-isolation（未 push、未合并；任务书限制）
结论    代码可交接；T05「治理授权与普通管理员分开」待决；生产回填未执行
```

## 实际改动文件

| 文件 | 改动 |
|---|---|
| `backend/app/services/session_history_service.py` | `_buildLastMessageContentMap` / `_hiddenLastAnswerSessions` 非 admin 按调用者 `user_id` 过滤（混合归属会话预览不再泄露他人消息） |
| `backend/app/services/token_usage_service.py` | `listSessions` 的 `lastQuestion` `max(id)` 子查询非 admin 按调用者 `user_id` 过滤 |
| `backend/app/tests/integration/test_p0_08_acceptance.py` | +4 用例（X01、混合预览、分页、T06 副作用计数） |
| `backend/app/tests/integration/test_p0_08_c05.py` | +fork 撤权 403 / 恢复 200 断言 |

无迁移、无数据写入、无接口契约变化。

## 未重写的现有能力（复用）

- 归属守卫 / 原子认领 / 无主与混合隔离 / 公共示例只读 / 管理员 `SESSION_ACCESS` 审计。
- 回填/回退服务与 CLI、C05 二次授权与消息级隔离。
- 既有 25 条 guard、7 条 c05、17 条 acceptance、19 条 public example 测试全部保留。

## 测试结果

| 集合 | 结果 |
|---|---|
| P0-08 四套件（acceptance 21 + c05 7 + guard 25 + unit 3） | **56 passed**（exit 0） |
| 关联回归 7 套件 | **92 passed**（exit 0） |
| `git diff --check` | exit 0 |
| 定向覆盖率（两改动文件，P0-08 子集） | 50% / 56%，合计 52%（非门禁命令；全量门禁在 CI） |

## T04/T08 演练（隔离库，合成数据）

- dry-run：personal 2 / organization 1 / public 1 / unknown 2 / conflict 1，total 7（= 互斥之和）；重复预演稳定且不写库。
- apply #1：applied 2 / skipped 5；apply #2：applied 0（新增/修改 0）。
- 人工修订 1 行后 rollback：reverted 1 / conflict 1，人工修改未被覆盖。
- 交付物：`routes.csv`、`ownership-dry-run.csv`、`batch-restore.md`、`evidence/*`。

## 向 P0-09 交接

- 合成演练计数仅作口径样本，**生产存量盘点未执行**（需批准后在隔离副本跑 `dry-run` 取得真实无主/混合/已隔离数量）。
- J07 角色矩阵（详见 `test_p0_09_t03_public_example.py` 与本批 `routes.csv` / `verification.md`）：

| 操作 | 本人 | 他人 | 历史无主 | 混合 | 公共副本 | 管理员 |
|---|---|---|---|---|---|---|
| 读 / 导出 | 允许 | 403 | 403 | 403 | 允许（脱敏副本） | 允许 + 审计（无主审计失败 503） |
| 删除 / 续问 | 允许（扣除权 403） | 403 | 403 | 403 | 403（先 fork） | 公共副本 403；他人/无主 允许 |
| 复制（fork） | 允许（扣除权 403） | 403 | 403 | 403 | 允许 | 仅公共副本 / 本人独占 |
| 列表预览 | 仅本人消息 | 不出现 | 不出现 | 仅本人消息 | 不涉及 | 跨用户视角 |

## 未解除阻塞 / 待决

1. **T05 治理授权与普通管理员分开**：仓库 RBAC 仅 `admin` 角色、无公共示例创建 HTTP 入口；
   需 RBAC / 公共示例入口设计（负责人：安全后端 + 平台后端）。
2. **生产存量盘点与回填**：禁止在本包执行；运维/安全批准后在隔离副本 dry-run → 人工确认 → apply，回退走 `rollback --batch-id`。
3. **组织归属自动分配**：`organization` 分类只登记不落库，需组织 ACL 决策「成员授权 → 指定归属者」。
4. **CI 全量门禁**：本包未 push；合并后由 CI 运行。
