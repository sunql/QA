# A04 · 题库缺件与批准快照

QA-System　｜　Harness V1.4　｜　W1–3　｜　P1-09

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #236 的审批、真值、争议、来源、范围及评分模块。40 道候选、12 项争议为起查值，执行时重算，不重建 300 题名册。

**协作与依赖**　业务负责人签核，A05 可先消费候选清单。外部审批不阻塞冒烟。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/scripts/eval/run_eval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/run_eval.py)
- [backend/app/api/v1/retrieval_eval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/retrieval_eval.py)
- [backend/scripts/eval/fusion/approval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/approval.py)
- [backend/scripts/eval/fusion/association.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/association.py)
- [backend/scripts/eval/fusion/disputes.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/disputes.py)
- [backend/scripts/eval/fusion/manifest.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/manifest.py)
- [backend/scripts/eval/fusion/scope.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/scope.py)
- [backend/scripts/eval/fusion/scoring.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/scoring.py)
- [backend/scripts/eval/fusion/sources.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/sources.py)
- [backend/scripts/eval/fusion/truth_status.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/truth_status.py)
- [backend/scripts/eval/p1_09_review.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/p1_09_review.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'approval|truth_status|scoring' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **A04.01**　逐题关联来源、日期、模型、角色、真值、版本和审批凭据。核对曾登记的 6 道定位异常及 3 道范围异常是否仍存在
- [ ] **A04.02**　对动作执行题提出等价只读替代题，保留原 ID 映射与差异并重新送审。争议分配责任人，禁止自动批准
- [ ] **A04.03**　校验缺件、重复 ID、过期凭据、样本变更使原签核失效。分别生成预跑集和可正式计分集
- [ ] **A04.04**　给 A05 交不可变清单、校验和、批次号及评分器版本。无批准只交缺件报告和真实候选状态



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| A04-C01 | 未批准或缺来源 | 不计正式成绩 |
| A04-C02 | 替换题未重签 | 审批无效 |
| A04-C03 | 40 个不同有效题号 | 可冻结，160 条计划仍不算执行 |
| A04-C04 | 模型或数据版本变化 | 生成新批次并核验批准适用性 |

**原包回归边界**　未签核题进入正式集必须失败，候选可单独预跑。少1条、重复1条、同题跨版本混入均不能出合格结论。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_a04_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_p1_09_cases.py app/tests/unit/test_p1_09_review_gate.py)
  for x in app/tests/{integration,unit}/test_v14_a04*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　approval-gap.csv、approved-manifest.json、scoring-checks.md → A05。

**回退验证**　恢复上个已批准清单及评分版本，保留本批差异和实际审批记录。

在 Harness/changes/实际日期-v14-a04/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
