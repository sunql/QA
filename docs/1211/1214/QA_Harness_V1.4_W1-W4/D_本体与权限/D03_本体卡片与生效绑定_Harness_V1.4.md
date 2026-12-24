# D03 · 本体卡片与生效绑定

QA-System　｜　Harness V1.4　｜　W2–3　｜　FIX-05 · V14、V22

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用双维度卡片、详情抽屉、深链、字段侧栏和向导。新建要求父类存在，更新已有图检测，不将正常新增误判为环。

**协作与依赖**　D02 提供对象权限。已有类共享读取策略若与治理口径不符，记录待决，不能将类可读推导为数据可读。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [frontend/src/pages/OntologyPage.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/pages/OntologyPage.tsx)
- [frontend/src/pages/OntologyPropertyAdminPage.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/pages/OntologyPropertyAdminPage.tsx)
- [frontend/src/pages/BusinessObjectPage.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/pages/BusinessObjectPage.tsx)
- [frontend/src/components/ontology/PropertyTab.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/components/ontology/PropertyTab.tsx)
- [backend/app/api/v1/ontology.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/ontology.py)
- [backend/app/services/ontology_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/ontology_service.py)
- [backend/app/services/business_object_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/business_object_service.py)
- [frontend/src/components/ontology/ClassTab.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/components/ontology/ClassTab.tsx)
- [frontend/src/components/ontology/ClassCardGrid.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/components/ontology/ClassCardGrid.tsx)
- [backend/app/services/ontology_class_grouping_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/ontology_class_grouping_service.py)
- [backend/app/api/v1/object_workbench.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/object_workbench.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'onlyEffective|propertyCount|detectInheritanceCycle|classId' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D03.01**　复用现有卡片样本，在真实浏览器核同名不同人、部门下分组、类型缺失、责任字段缺失、仅待维护和去重数量
- [ ] **D03.02**　保存补录后核卡片重分组、返回位置和深链。非管理员与失权角色复验，分组异常不得回落到更宽列表
- [ ] **D03.03**　使用已有继承链，验证正常新建、父类更新、并发改父及图服务不可用，核对提交后 PG 和图关系。按失败修改
- [ ] **D03.04**　对照 effective 计数与明细，检查父失效、子超期、候选、冻结版本下确认及分页总数。按已定义状态码验证



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D03-C01 | 类型与责任多项缺失 | 逐项提示但同一类只计一次，维护后即时刷新 |
| D03-C02 | 深链不存在或失权 | 提示并清陈旧状态 |
| D03-C03 | 合法建类成功，非法成环被拒 | 无部分写入 |
| D03-C04 | 父失效或子超期 | 有效计数和明细均不泄漏 |

**原包回归边界**　共享读或收窄读均须有批准范围，详情、属性、列表、搜索计数一致。抽屉关闭后无陈旧 classId，断网及保存失败保留原状态。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d03_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_ont_02_acceptance.py app/tests/integration/test_ontology_class_grouping.py app/tests/integration/test_ontology_class_grouping_acceptance.py)
  for x in app/tests/{integration,unit}/test_v14_d03*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
( set -e; cd frontend; npm run test -- src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx src/tests/OntologyPage.test.tsx; npm run build )
git diff --check
```

## 6. 交付、回退与交接

**交付物**　read-policy.md、card-check.csv、补录前后脱敏截图 → D07。同步给 D10 提供 V27、V35 的实际行为、源码定位及回归结果。

**回退验证**　回退增量展示，保留服务端权限和原列表。图不一致先暂停受影响写入。

在 Harness/changes/实际日期-v14-d03/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
