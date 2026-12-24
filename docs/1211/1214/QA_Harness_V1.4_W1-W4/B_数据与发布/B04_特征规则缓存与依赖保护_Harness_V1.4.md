# B04 · 特征规则缓存与依赖保护

QA-System　｜　Harness V1.4　｜　W1 优先　｜　FIX-02 · V3、V16、V17

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　隔离函数实验复现无关规则被清空后 HIGH 变 LOW。全 API 和跨进程尚待复验。已有局部 reloadOne，不通过只改 _loaded 修复。

**协作与依赖**　B 维护规则快照，D05 提供进程同步验证方法；D07 收到变更前后判定。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/feature_rule_registry.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/feature_rule_registry.py)
- [backend/app/api/v1/feature_rules.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/feature_rules.py)
- [backend/app/services/feature_definition_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/feature_definition_service.py)
- [backend/app/services/supplier_risk_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/supplier_risk_service.py)
- [backend/app/domain/models.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/domain/models.py)
- [backend/app/domain/schemas.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/domain/schemas.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'FeatureRuleRegistry|_decideLevel_via_rules|deleteFeature' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **B04.01**　专用 PG 准备同组两条及另一组一条命中规则，记录 ID、版本、分组及风险来源。分别删除无关规则、禁用、重新启用、修改分组，先通过 API 复现
- [ ] **B04.02**　核查 invalidate 与 reloadOne 的清空分支。按规则 ID 移除旧桶及旧分组，或构建完整新快照再原子替换。事务提交后通知，回滚不广播
- [ ] **B04.03**　复用已有版本或通知基础，验证第二个进程及通知延迟恢复。过期或重载失败不得当作正常空命中，返回不可评估并告警
- [ ] **B04.04**　复核历史异常 entity_type 是否破坏整页。保留写入校验，异常记录可定位且不泄露无权数据
- [ ] **B04.05**　核查被有效规则引用的特征删除、改名及并发。提交影响清单，按获批策略处理，未确认不擅自级联删除或改变业务规则

### 复现数据

组甲保留两条启用规则，固定一条有效指标能命中高等级。组乙使用独立 ID。先以接口读取命中来源，再移除组乙一条规则。对照甲组的规则 ID、风险级别、来源和版本。分别记录无关变更、全空指标和规则加载异常，不得仅检查 HTTP 200。

## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| B04-C01 | 删除无关项 | 原有效规则仍命中 HIGH，其他桶完整 |
| B04-C02 | 禁用后再启用及移动分组 | 只影响目标 ID，旧桶无残影 |
| B04-C03 | 冷启动、重载失败、真实无命中及全缺值 | 区分不可评估、正常结果及 UNKNOWN |
| B04-C04 | 双进程与失败事务 | 生效版本一致，回滚前后快照一致 |
| B04-C05 | 异常类型及引用依赖 | 列表可诊断，不能静默丢规则 |

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_b04_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  mapfile -t suites < <(git ls-files app/tests | grep -E "/test_.*(feature_rule|supplier_risk|feature_definition).*\.py$" | sort -u)
  for x in app/tests/{integration,unit}/test_v14_b04*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　rule-replay.csv、registry-versions.json、feature-impact.csv → D05/D07。

**回退验证**　停止异常自动判定，恢复上次有效快照并核对数据库版本。无法确认时明确待评估。

在 Harness/changes/实际日期-v14-b04/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
