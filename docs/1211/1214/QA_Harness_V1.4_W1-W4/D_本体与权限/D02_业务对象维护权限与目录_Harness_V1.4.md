# D02 · 业务对象维护权限与目录

QA-System　｜　Harness V1.4　｜　W1–2 优先　｜　FIX-05 · V15

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　6505765a 已覆盖目录读范围。服务端新建、修改、删除与工作台写依赖不同，先确认已有全局和对象级守卫。

**协作与依赖**　D01 提供角色样本，D02 独占业务对象 API 和目录，D03 消费范围并维护工作台。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [frontend/src/App.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/App.tsx)
- [frontend/src/pages/BusinessObjectPage.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/pages/BusinessObjectPage.tsx)
- [frontend/src/pages/DataDomainPage.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/pages/DataDomainPage.tsx)
- [backend/app/api/v1/business_object.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/business_object.py)
- [backend/app/services/business_object_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/business_object_service.py)
- [backend/app/api/v1/object_workbench.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/object_workbench.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'requireAdmin|createBusinessObject|deriveObjectScope' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D02.01**　列出查看者、域内维护者、跨域维护者和管理员对列表、详情、新建、修改、删除的批准权限。核实共享定义与业务数据范围
- [ ] **D02.02**　复用三角色测试。通过正常 API 检查服务层与路由已有约束，失败时验证事务无变化，先记录实际值
- [ ] **D02.03**　若确认缺口，在服务端复用既有权限服务，检查当前范围和变更目标域。前端按同一授权结果展示按钮，不能仅靠隐藏按钮
- [ ] **D02.04**　登录浏览器验证卡片、列表、搜索、分页、统计及工作台直达。角色规则未确认先交差异和限制建议



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D02-C01 | 全量、部分、无授权 | 同一六对象夹具分别 6、2、0，统计与明细一致 |
| D02-C02 | 普通查看者 | 无维护能力且无写入 |
| D02-C03 | 授权范围内维护 | 有效修改可追溯；域外及越界迁移不生效 |
| D02-C04 | 权限异常或切换用户 | 无旧缓存和无权摘要 |

**原包回归边界**　6/2/0 三组在列表、卡片和计数一致，越权直达不返回名称或字段。撤权后刷新与缓存命中均无旧记录，摘要超时无越权。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d02_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_ont_01_acceptance.py)
  for x in app/tests/{integration,unit}/test_v14_d02*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
( set -e; cd frontend; npm run test -- src/pages/__tests__/ont_01.test.tsx src/tests/BusinessObjectPage.test.tsx; npm run build )
git diff --check
```

## 6. 交付、回退与交接

**交付物**　directory-matrix.csv、三角色脱敏响应及界面截图 → D03/D07。

**回退验证**　关闭新维护入口，保留服务端范围约束。若旧路径更宽则暂停该项写入。

在 Harness/changes/实际日期-v14-d02/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
