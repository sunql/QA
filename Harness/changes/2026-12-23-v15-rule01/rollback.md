# RULE-01 业务规则与决策表 · 回退与恢复

## 1. 本包**没有**上线（默认不可用）

| 项 | 状态 |
|---|---|
| 生产部署 | **未部署**（不触碰生产） |
| 生产开关 | **无**（本包不引入生产开关；路由随 `main.py` 注册，但写面需 admin 且默认无任何规则集） |
| 数据 | 生产 `business_rule_set` / `business_rule_trial_run` **为空**（迁移只建表，不写数据） |
| G1–G5 签署 | **不代签** |

⇒ 回退门槛：**代码未上线 ⇒ 无生产回退动作**；下面是「若已部署」的完整步骤。

## 2. 回退步骤（若已部署）

### 2.1 业务层回退（优先，**不删数据**）

1. **停用**新规则集：对每个 `code` 执行 `POST /api/v1/business-rules/{code}/retire`
   （admin）⇒ 版本转 `ARCHIVED`、有效期右端点封口 ⇒ 跨实例缓存按 code 重载；
2. **恢复前版**：`POST /api/v1/business-rules/{code}/rollback`（admin）
   ⇒ 归档新版本、把前版恢复为 `PUBLISHED`（定义未变 ⇒ **原结论复原**）；
3. **重跑关键正反例**：`POST /{code}/evaluate`（D1–D7）⇒ 结论与回退前一致；
4. **核对审计**：`audit_outbox` 中 `business_rule_set` 的 `transition` 序列
   （`DRAFT → APPROVED → PUBLISHED → ARCHIVED → ROLLBACK`）齐全。

### 2.2 代码层回退

```bash
git revert <RULE-01 提交>            # 或按分支回退
cd backend && DATABASE_URL=<生产> python -m alembic downgrade 0226
```

⚠️ **不静默删数据**：`downgrade 0227` 会**删掉两张表**（含已发布规则与试算留痕）。
⇒ **落地为守卫**：`downgrade()` 先调 `_assertNoPublishedRuleWouldBeLost()`
⇒ `business_rule_set` **行数 > 0 ⇒ 直接抛 `RuntimeError`**（响亮失败，
**不自动删行 / 不改状态 / 不导出到别处**），**空表**才正常降级。
⇒ 即便守卫被绕过（如手工 DDL），**回退前仍必须先导出**：

```sql
SELECT code, version, status, definition, digest, effective_from, effective_to,
       created_by, approved_by, published_by
  FROM business_rule_set
 ORDER BY code, version;
SELECT run_id, rule_code, rule_version, snapshot_digest, result, created_by, created_time
  FROM business_rule_trial_run
 ORDER BY created_time;
```

⇒ 导出结果与 `deliverables/rule-templates.json` 一并归档后再回退；
本包**不提供**自动回填脚本（生产未启用 ⇒ 无需）。

### 2.3 缓存

- 业务层 retire / rollback **已经**广播 `pg_notify('business_rule_registry')`
  ⇒ 各副本按 code 重载 ⇒ 跨实例结论一致（集成用例 C05 / C08 覆盖）；
- 若走了代码层回退：**重启全部副本**或手动清缓存
  （`business_rule_registry.invalidate(None)`）⇒ 否则旧快照会继续服务。

## 3. 恢复后的复验清单

| # | 项 | 判据 | 覆盖用例 |
|---|---|---|---|
| 1 | 逾期 | A 共 2 行 60 件 | C02 |
| 2 | 临界交期 | D2 = 当天 ⇒ **不判逾期** | C02 |
| 3 | 收齐 | D3 归入已结清 | C02 |
| 4 | 缺日期 | D4 标异常单列 | C02 |
| 5 | 关闭行排除 | D7 不参与判定 | C02 |
| 6 | 越权 | 非 admin 写面 403 | C07 |
| 7 | 版本一致性 | 两实例同版本同结论 | C05 |
| 8 | 失效规则不被复用 | 已下线版本查不到 | C05 |
| 9 | 原结论复原 | 回退后结论与回退前逐条一致 | C06 / C08 |
| 10 | 审计 | `business_rule_set` 审计事件齐全 | C08 |
| 11 | 任务书后三步真值 | 同日再收 30 ⇒ A 只剩 D6 的 30 件；撤 B 不泄露旧 140 件；等量调整行级变化 | C10 |

⚠️ **迁移号顺延**：本包迁移原拟 `0227`，与并行 CHAT-01 包撞号 ⇒ 合并前由
**主控**顺延为 **`0228`**（`down_revision = "0227"`）；上面的 `alembic downgrade 0226`
相应改为 `alembic downgrade 0227`。⇒ 见 `summary.md §7`。

## 4. 异常处置

| 现象 | 立即动作 | 禁止 |
|---|---|---|
| 规则给出**相反结论**（同优先级） | 立即 `retire` 该 `code`；**不得**改测试门槛或加宽权限「绕过」 | 不得直接改 `PUBLISHED` 行 |
| 跨实例结论不一致 | 查 `pg_notify` 是否送达 + 各副本 `isReady()`；未就绪 ⇒ 副本报「不可评估」 | 不得把「空命中」当正常结论 |
| 试算疑似写了业务数据 | 停用写面；核对 `business_rule_trial_run` 与业务表行数 | 不得删除历史业务数据「自证清白」 |
| 越权可见 | 停用相关入口；保留最新撤权与审计 | 不得回退权限配置 |
