# D04 · 模型默认值与用量核算

QA-System　｜　Harness V1.4　｜　W2–3　｜　FIX-04 · V7、V8、V10、V38

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #233 模型许可、重试和用量表。前端默认 1/1，后端 10/0.05。旧七条缺口与本次报告按实际调用点去重。

**协作与依赖**　A02 提供 executionId 与 attempt，B01 提供向量化记录。D08 独占工具注册表。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/model_router_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/model_router_service.py)
- [backend/app/services/llm_retry_policy.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/llm_retry_policy.py)
- [backend/app/services/embedding_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/embedding_service.py)
- [backend/app/api/v1/model_config.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/model_config.py)
- [frontend/src/pages/ModelConfigPage.tsx](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/frontend/src/pages/ModelConfigPage.tsx)
- [backend/app/domain/schemas.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/domain/schemas.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'sessionTurnCount|cost_threshold|recordUsage|_recordDirectUsage' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D04.01**　按入口和能力建立实调清单，覆盖导入增强、质量和特征规则、研究 SQL、本体发现、向量化、Agent 直跑及文档、Wiki、研究、报表。核查统一 SDK 是否已落账
- [ ] **D04.02**　对实证缺口补统一记录与许可校验。区分逻辑请求、尝试、供应商请求和计量单位，补超时、部分成功、降级及并发硬额度测试
- [ ] **D04.03**　让新建页读取后端唯一默认值，分别通过 UI 和 API 新建并比对。保留历史配置及管理员显式值
- [ ] **D04.04**　一轮多次模型调用对照亲和窗口，交 V38 决策。批准按问答计轮后再修，调用费用仍按实际逐次记录
- [ ] **D04.05**　脱敏对账供应商汇总与平台账，无法获得实际用量记未知。不得主动产生未经批准的付费调用



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D04-C01 | 空白新建 | 权重 10、阈值 0.05，显式值不覆盖 |
| D04-C02 | 重试/降级 | 无重复计量且不扩大模型许可 |
| D04-C03 | 一轮四次调用 | 并列展示轮数与四次调用费用 |
| D04-C04 | 未计量与无费用分开 | 每个差异有原因、责任人及复验方式 |
| D04-C05 | 并发超额 | 受限请求不调用外部模型 |

**原包回归边界**　未授权外部请求0次，同能力降级，重试有界。断流与失败有记录，计费成功调用无漏记或双计。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d04_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_model_router.py app/tests/unit/test_embedding_service.py app/tests/unit/test_llm_retry_policy.py app/tests/integration/test_v13_d04_route_policy.py app/tests/integration/test_v13_d04_usage_reconcile.py app/tests/unit/test_v13_d04_concurrency_quota.py app/tests/unit/test_v13_d04_retry_budget.py app/tests/unit/test_v13_d04_route_authorization.py app/tests/unit/test_v13_d04_usage_reconcile.py)
  for x in app/tests/{integration,unit}/test_v14_d04*.py; do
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

**交付物**　route-policy.csv、usage-diff.csv、reject-tests.md → A02/B01/D07。同步给 D10 提供 V30 的实际行为、源码定位及回归结果。

**回退验证**　恢复原路由和显示，保留许可控制及用量流水，不批量重写历史配置。

在 Harness/changes/实际日期-v14-d04/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
