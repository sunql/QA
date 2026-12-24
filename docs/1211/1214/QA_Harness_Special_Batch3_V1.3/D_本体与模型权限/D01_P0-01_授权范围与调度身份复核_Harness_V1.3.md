# D01 · P0-01 授权范围与调度身份复核

QA-System ｜ Harness V1.3 ｜ 本体与模型权限 ｜ W1–2 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　复用 deriveObjectScope、scope-fixtures.json、资产完整键及调度审计，不重建权限服务。

**依赖与分工**　D02 消费范围，D05 消费权限版本。真实三方言条件不足时独立列证据缺口。

## 2. 源码与现有测试定位

- [backend/app/services/data_table_keys.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/data_table_keys.py)
- [backend/app/services/data_access_guard.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/data_access_guard.py)
- [backend/app/services/data_permission_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/data_permission_service.py)
- [backend/app/services/policy_decision_recorder.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/policy_decision_recorder.py)
- [backend/app/services/data_permission_object_scope.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/data_permission_object_scope.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'deriveObjectScope|scope-fixtures|source_conflict|policy_decision_recorder' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-01|P001'
```

## 3. 本轮执行清单

- [ ] **D01.01**　复跑全权、两个对象、无权夹具。主附域不得扩大授权，未绑定类沿原维护语义。记录主体、资产键、授权时点和可见集合。

- [ ] **D01.02**　在只读测试数据源执行同名异 owner、异 database、视图解析失败、列掩码和范围收窄，对比 PG、Oracle、MySQL 实际行与列。

- [ ] **D01.03**　对隔离副本启用调度任务按有效、缺失、停用、冲突、待补录计数，核对总数与资产歧义。生产只输出只读核对步骤，缺数据不得填零。

- [ ] **D01.04**　验证权限系统异常时受限内容不进入生成、重排或导出。向目录提供稳定键与三组期望，不直接修改目录页面。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-01.C01 | 仅授权 PURCHASE.ORDER_DETAIL | FINANCE 同名表拒绝 | 复验 |
| P0-01.C02 | 计划源A、执行源B | 不触发数据库调用 | 复验 |
| P0-01.C03 | 同一供应商两名采购员 | 仅汇总本人可见订单 | 复验 |
| P0-01.C04 | 授权表再关联未授权表 | 拒绝整条查询 | 复验 |
| P0-01.C05 | 缺失调度身份 | 不执行且产生告警 | 复验 |
| P0-01.C06 | 权威元数据不可用 | 受控失败，无数据 | 复验 |
| P0-01.X01 | 授权保留但金额列被禁用 | 不可通过聚合返回旧金额 | 复验 |
| P0-01.X02 | 未绑类对象与附属域 | 可维护与可查询分开判定，不能借附属域扩权 | 复验 |
| P0-01.V13-01 | 完整授权6、部分2、无权0，数据源交叉和同名不扩权 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-01.V13-02 | 方言编译成功与真实执行分别记账 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_agent_scheduler_identity.py app/tests/integration/test_p0_09_t01_asset_key_gate.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　asset-check.csv、scope-proof.json、identity-audit.csv → D02/D05/D07

**回退演练**　撤回本次范围适配，保留既有拒绝策略，冲突项只列单。

在 Harness/changes/<日期>-v13-d01-p0-01/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
