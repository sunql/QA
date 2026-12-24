# A01 · 统一检索与业务域隔离

QA-System　｜　Harness V1.4　｜　W1–2　｜　FIX-05 · V21

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #224 三入口适配、预算扩召与融合排序。旧路径仍作对照。检查具体业务入口是否真正消费返回值。

**协作与依赖**　先以 D01 角色快照建夹具。真实召回需要 B01 发布记录。向 A02 提供检索结果、拒绝、空结果与部分成功四种返回。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/knowledge/facade.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/knowledge/facade.py)
- [backend/app/services/knowledge/document_search.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/knowledge/document_search.py)
- [backend/app/services/chat_document_context.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/chat_document_context.py)
- [backend/app/api/v1/knowledge_facade.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/knowledge_facade.py)
- [backend/app/services/knowledge/unified_retrieval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/knowledge/unified_retrieval.py)
- [backend/app/services/agent_tools_procurement.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/agent_tools_procurement.py)
- [backend/app/api/v1/procurement_knowledge_documents.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/procurement_knowledge_documents.py)
- [backend/scripts/v13_a01_route_diff.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/v13_a01_route_diff.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'KnowledgeScopeError|matchScore|_narrowRequest' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **A01.01**　列出 Chat、Agent、API 的调用点、开关、用户与组织来源，核实未指定业务对象时仍有服务端授权上限
- [ ] **A01.02**　建两个组织的同名对象、两份文档及同义名称，记录路由前候选、授权后命中、重排和模型输入摘要。比较中文名称、企业键、同名歧义的排序，先确认评分规则再改
- [ ] **A01.03**　核实权限异常直接停止，普通超时只允许在同一范围内输出有依据的结果并标不完整。若旧路径无法证明等价授权则不降级
- [ ] **A01.04**　将实际命中证据和权限版本交给 A02，向 D07 提供仅文档失权的可回放样本



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| A01-C01 | 无对象过滤且仅授权组织 A | 三个入口均没有 B 的片段、标题、统计和引用 |
| A01-C02 | 高分候选均无权且低位有可见项 | 预算内扩召有结果，耗尽明确标记 |
| A01-C03 | 权限服务异常与普通超时分别注入 | 前者不得重试宽权限路径，后者无伪造引用 |
| A01-C04 | 企业键命中与中文同名 | 记录实际分数和排序，不能越过可见域 |

**原包回归边界**　只命中第4条时扩召可达，真实 Recall@10≥90%，@5≥95%为优化目标。撤权后候选、模型输入和最终响应均无受限文本，三入口不扩大授权。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_a01_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_knowledge_document_search.py app/tests/unit/test_chat_document_context.py app/tests/unit/test_knowledge_unified_service.py app/tests/unit/test_knowledge_budget.py app/tests/unit/test_p103_t02_reference_loss_baseline.py app/tests/unit/test_v13_a01_entry_adapter.py app/tests/unit/test_v13_a01_entry_cases.py app/tests/unit/test_v13_a01_review_fixes.py app/tests/unit/test_v13_a01_route_diff.py)
  for x in app/tests/{integration,unit}/test_v14_a01*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　entry-map.csv、recall.jsonl、route-diff.csv → A02/A03/A05。同步给 D10 提供 V30、V32 的实际行为、源码定位及回归结果。

**回退验证**　按入口关闭统一检索，复验旧路由相同授权。不可证明时暂停该入口。

在 Harness/changes/实际日期-v14-a01/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
