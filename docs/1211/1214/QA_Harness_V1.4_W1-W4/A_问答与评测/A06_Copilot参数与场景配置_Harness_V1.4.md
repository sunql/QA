# A06 · Copilot参数与场景配置

QA-System　｜　Harness V1.4　｜　W2–3　｜　FIX-06 · V26

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　已有主句优先、槽位冲突让位和文本拼装。先验证必填约束适用范围与 seed 更新语义，不能直接改默认策略。

**协作与依赖**　仅处理通用渲染和配置幂等。接口输出交 A02，角色范围来自 D01。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/copilot_scenario_render.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/copilot_scenario_render.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'conflictKeywords|seed_copilot_scenarios|slotSchema' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **A06.01**　追踪场景选择、模板初始化、服务端渲染和工具参数四处，记录文本参数与强约束的区别
- [ ] **A06.02**　构造空主句、有主句、空列表、合法零值和多个冲突词。按既有契约修复明确的不一致，未定优先级给出两个预览并等待裁决
- [ ] **A06.03**　管理员修改上下限后重复初始化两次，对比自定义字段与系统默认值。若被覆盖则只迁移未定制默认项
- [ ] **A06.04**　检查场景权限缺失、加载失败和切换账号。使用只读替身验证渲染，不执行真实业务操作



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| A06-C01 | 同一模板重复初始化 | 管理员值保留 |
| A06-C02 | 文字与槽位矛盾 | 按已确认规则提示或明确取值，不静默扩大范围 |
| A06-C03 | 无授权或权限服务失败 | 不显示受限内容且后端拒绝 |
| A06-C04 | 合法零值 | 按类型校验，不误丢为缺失 |

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_a06_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  mapfile -t suites < <(git ls-files app/tests | grep -E "/test_.*(copilot_scenario).*\.py$" | sort -u)
  for x in app/tests/{integration,unit}/test_v14_a06*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
( cd frontend && npm run build )
git diff --check
```

## 6. 交付、回退与交接

**交付物**　slot-matrix.csv、seed-diff.json、场景决策记录 → A02/D07。

**回退验证**　切回旧渲染器，按修改前配置快照恢复受影响字段。

在 Harness/changes/实际日期-v14-a06/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
