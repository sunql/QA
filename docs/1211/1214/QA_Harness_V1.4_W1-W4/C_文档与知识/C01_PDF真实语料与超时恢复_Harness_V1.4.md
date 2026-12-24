# C01 · PDF真实语料与超时恢复

QA-System　｜　Harness V1.4　｜　W1–3　｜　P0-03

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #227 混排、表格与页状态。旧合成集 99.97% 只作历史记录。

**协作与依赖**　首日提供 A05 的原文真值，B01 负责索引切换，A03 消费页码及区域。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/document_parser_routing.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/document_parser_routing.py)
- [backend/app/services/document_parser.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/document_parser.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/documents.py)
- [backend/scripts/eval/pdf_region_corpus.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/pdf_region_corpus.py)
- [backend/scripts/eval/pdf_region_group_metrics.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/pdf_region_group_metrics.py)
- [backend/scripts/eval/pdf_region_metrics.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/pdf_region_metrics.py)
- [backend/scripts/eval/pdf_region_samples.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/pdf_region_samples.py)
- [backend/scripts/eval/pdf_region_screenshots.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/pdf_region_screenshots.py)
- [backend/scripts/eval/pdf_region_truth.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/pdf_region_truth.py)
- [backend/scripts/eval/run_pdf_region_eval.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/eval/run_pdf_region_eval.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'parsePdfRouted|_appendRecoveredTables|page_status' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **C01.01**　脱敏合同、双栏说明、扫描件、跨页表格、图纸批注分层，逐页标注真值及文件哈希。合成和真实分开统计
- [ ] **C01.02**　按同一批样本比较旧版与候选，定位重叠文本重复、双栏错序和表头误拼，按失败页补最小修复
- [ ] **C01.03**　现有重试路径注入页级超时，复跑失败区域并核对已成功页不重写、失败页可见、原始坐标不丢
- [ ] **C01.04**　把两版文件送 B01 隔离发布，核 A03 引用、导出与旧版本回查。交付未支持版式清单



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| C01-C01 | 清晰扫描、混排、表格、图纸 | 分别报告真值与分母，目标各 ≥95%，无真实样本单列 |
| C01-C02 | 所有输入页 | 页状态覆盖 100%，静默丢页 0 |
| C01-C03 | 跨页同表和邻接异表 | 不漏行不误拼，逐格核对 |
| C01-C04 | 部分 OCR 超时重跑 | 无重复块，坐标能复核 |

**原包回归边界**　清晰扫描≥95%，页状态覆盖100%，静默丢页0。混排、表格、图纸逐组目标≥95%，合成与真实分别列；未达不得宣称达标。相邻异表不得误拼，跨页同表不漏行，逐格真值可回查。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_c01_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_document_parser_routing.py app/tests/unit/test_document_parser.py app/tests/integration/test_p0_03_acceptance.py app/tests/integration/test_page_routing.py app/tests/unit/test_pdf_page_status.py app/tests/unit/test_pdf_region_corpus.py app/tests/unit/test_pdf_region_retry.py app/tests/unit/test_pdf_table_recovery.py)
  for x in app/tests/{integration,unit}/test_v14_c01*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　manifest.csv、page-diff.csv、cells.jsonl、quality-report.md、脱敏截图 → B01/A03/A05。同步给 D10 提供 V34 的实际行为、源码定位及回归结果。

**回退验证**　恢复旧解析路由，保留失败页标识及原始材料，请 B01 恢复指针。

在 Harness/changes/实际日期-v14-c01/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
