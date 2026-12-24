# A05 · 四模式融合问答与G2

QA-System　｜　Harness V1.4　｜　W1–4　｜　P0-05

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　已有评分器、检索和事件基线。未找到 A05 独立交付。先查 scripts/eval/fusion 及运行器，缺什么补什么，保留现有检索评测 CLI。

**协作与依赖**　首日先运行 D1–D7 的 00 模式。正式评分依赖 A04 签核、A01–03、B01/B02、C01 及 D01/D04。与 D07 共享 J04，不互等最终报告。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/scripts/eval/run_eval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/run_eval.py)
- [backend/app/services/chat_document_context.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/chat_document_context.py)
- [backend/app/services/knowledge/unified_retrieval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/knowledge/unified_retrieval.py)
- [backend/scripts/eval/fusion/scoring.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/scoring.py)
- [backend/scripts/eval/fusion/approval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/approval.py)
- [backend/scripts/eval/fusion/association.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/association.py)
- [backend/scripts/eval/fusion/disputes.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/disputes.py)
- [backend/scripts/eval/fusion/manifest.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/manifest.py)
- [backend/scripts/eval/fusion/scope.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/scope.py)
- [backend/scripts/eval/fusion/sources.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/sources.py)
- [backend/scripts/eval/fusion/truth_status.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/truth_status.py)
- [backend/scripts/eval/p1_09_review.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/p1_09_review.py)
- [backend/scripts/eval/fusion/manifest.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/fusion/manifest.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'CHAT_DOC_CONTEXT|run_eval|scoring' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **A05.01**　核对批准题号与输入哈希，冻结代码、时点、用户、模型、业务及索引版本。候选技术预跑与正式批次分目录
- [ ] **A05.02**　核实运行器能否调真实问答。缺失时在 backend/scripts/eval 下补 run_fusion.py 或既有子命令，支持 manifest、模式、批次、输出、重放指定题号和断点续跑，拒绝生产配置
- [ ] **A05.03**　独立执行旧版及 00、10、01、11。每模式新会话、隔离缓存和配置，记录实际开关及是否命中统一适配器。串联 SQL、文档、模型与原文证据
- [ ] **A05.04**　比较 10 与 00 的数值、01 与 00 的查询计划、11 与旧版的事实及引用。引入冲突、无命中、超时、换版、撤权和续问
- [ ] **A05.05**　以批次、题号、模式确定唯一主记录。保存所有 attempt、执行号、耗时和错误；重试不得挑选最高分。失败归因到权限、解析、索引、召回、查询、证据或生成
- [ ] **A05.06**　输出逐题差异、分母、例外、复跑命令和入口回退。G2 分为技术执行、正式评分、业务批准三项判定

### 固定只读样本与运行约定

统计日 2026-12-14。按组织、订单、行号取数。逾期条件为交期早于统计日、未关闭且净未收大于零。日期为空单列。仅测试查询与解释。

| 样本 | 组织及订单行 | 交期 | 数量与事件 | 预期 |
|---|---|---|---|---|
| D1 | A PO01-10 甲 | 12-13 | 100 收 40+30 | 逾期 30 |
| D2 | A PO01-20 甲 | 12-14 | 50 收 10 | 今日不逾期 |
| D3 | A PO02-10 乙 | 12-12 | 60 收 60 | 结清 |
| D4 | A PO03-10 乙 | 空 | 20 收 0 | 单列异常 |
| D5 | B PO01-10 甲 | 12-12 | 100 收 20 | 逾期 80，A 不可见 |
| D6 | A PO04-10 乙 | 12-11 | 80 收 60 冲销 10 | 逾期 30 |
| D7 | A PO05-10 乙 | 12-10 | 20 收 0 | 已关闭排除 |

CHAT_DOC_CONTEXT 控制答案，CHAT_DOC_CONTEXT_SQL 控制计划，另核 CHAT_DOC_CONTEXT_UNIFIED 是否真正走预期服务。00 均关，10 仅答案，01 仅计划，11 均开。固定同一模型及授权真值，四种模式独立进程或隔离上下文。旧版不占 00 名额。7×4 技术冒烟与 40×4 正式成绩分开，入口覆盖另表，不重复计算。

建议主记录字段为 batch、sha、question_id、mode、attempt、principal_alias、snapshot_hash、flags_effective、execution_id、sql_digest、evidence_ids、outcome、latency_ms。只在受控环境保存必要的原始回放材料。


## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| A05-C01 | D1–D7 固定样例 | 组织 A 逾期 2 行 60 件，D4 单列，D5 在正文及证据均不可见 |
| A05-C02 | 10 对 00 | 条款增强不改数值；01 对 00 仅有生效批准规则才可改计划 |
| A05-C03 | 文档撤权或合同日期冲突 | 无失权引用，冲突标注双方依据 |
| A05-C04 | 重复结果、空分母、模式未生效或少题 | 报告不通过，不能补造分数 |
| A05-C05 | 40 道批准题各四模式 | 160 条唯一候选实测，旧版另列，越权 0，核心指标和事实证据覆盖率均 100% |
| A05-C06 | 11 正确题数除以 40 建议至少 36/40，准确引用除以实际引用建议 ≥95% | 报告建议线和真实结果，未解释关键退化单列 |

**原包回归边界**　同一版本40题×4模式须有160条唯一主结果，旧版另计。越权0，核心指标与关键事实证据覆盖100%，空分母不得过。11模式正确率建议≥90%即至少36题，正确引用/实际引用建议≥95%。合同日期冲突列双方来源，撤权、无原件和无命中不得生成假引用。新旧逐题对照，无未解释关键事实退化，回退后不重复落库。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_a05_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_p1_09_cases.py app/tests/unit/test_knowledge_unified_service.py app/tests/integration/test_p101_chat_event_baseline.py app/tests/unit/test_p1_09_review_gate.py)
  for x in app/tests/{integration,unit}/test_v14_a05*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　runs.jsonl、mode-diff.csv、g2-report.md、replay.sh、失败与重试记录 → D07/业务负责人。

**回退验证**　先停候选流量，再分别复核 Chat、Agent、API 的旧路径与持久化次数。保留失败现场，禁止生产切流。

在 Harness/changes/实际日期-v14-a05/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
