# D01 · 数据授权与调度身份复验

QA-System　｜　Harness V1.4　｜　W1–3　｜　P0-01

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　已有资产键、权限范围和调度测试。只补真实方言与身份不明确的路径。

**协作与依赖**　先发两组织、三角色快照给 A01、D02，生产四项由 D07 登记。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/data_table_keys.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/data_table_keys.py)
- [backend/app/services/data_access_guard.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/data_access_guard.py)
- [backend/app/services/data_permission_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/data_permission_service.py)
- [backend/app/services/policy_decision_recorder.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/policy_decision_recorder.py)
- [backend/app/services/data_permission_object_scope.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/data_permission_object_scope.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'deriveObjectScope|owner|scheduler_identity' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D01.01**　从已授权测试源建同名不同 Owner 的表，列清数据源、库、模式、对象和用户的完整映射
- [ ] **D01.02**　复用现有矩阵，核对 Oracle/MySQL/PG 实际标识规则与视图歧义。记录用户、调度主体、组织权限版本及解析来源
- [ ] **D01.03**　按最小读取范围盘点缺失身份和歧义资产，只交分组数量与脱敏记录。无环境交待验清单
- [ ] **D01.04**　联验问答、模型上下文及目录统计，异常时检查是否有未授权名称或摘要



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D01-C01 | 跨源同名仅一项授权 | 只返回可见资产 |
| D01-C02 | 调度身份缺失 | 不自动提升权限，审计可追溯 |
| D01-C03 | 解析歧义或异常 | 模型输入、引用和统计无额外对象 |
| D01-C04 | 缺真实源 | 该方言标待验，不能用 PG 推算 |

**原包回归边界**　完整授权6、部分2、无权0，数据源交叉和同名不扩权。方言编译成功与真实执行分别记账。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d01_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_agent_scheduler_identity.py app/tests/integration/test_p0_09_t01_asset_key_gate.py)
  for x in app/tests/{integration,unit}/test_v14_d01*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　asset-check.csv、scope-proof.json、identity-audit.csv → D02/D05/D07。

**回退验证**　撤回受影响映射，暂停身份不明的调度，保留只读证据。

在 Harness/changes/实际日期-v14-d01/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
