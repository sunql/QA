# A03 · 结论证据与导出定位

QA-System　｜　Harness V1.4　｜　W1–3　｜　P1-03

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #234 结论绑定、原文指针、历史版本及已有迁移。原七组结构样例只作为回归。

**协作与依赖**　先以固定证据复核，真实版本取 B02、C01，撤权事件取 D05，输出给 A05、D07。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/policy_decision_recorder.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/policy_decision_recorder.py)
- [backend/app/services/chat_context.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/chat_context.py)
- [backend/app/services/data_access_guard.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/data_access_guard.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/history_visibility.py)
- [backend/app/tests/integration/test_p103_dependency_contract.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/tests/integration/test_p103_dependency_contract.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/documents.py)
- [backend/app/services/claim_evidence_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/claim_evidence_service.py)
- [backend/app/services/document_evidence_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/document_evidence_service.py)
- [backend/app/services/evidence_record_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/evidence_record_service.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'claim_id|claimId|versionId|document_evidence' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **A03.01**　把一条数值和一条合同解释分别绑定执行步骤、SQL 结果引用、资产与文档版本，检查页面渲染链
- [ ] **A03.02**　复用版本化预览，核验 PDF 页及区域、Excel 工作表与单元格和原图锚点。换版后旧回答不可跳最新
- [ ] **A03.03**　检查导出模板，若缺引用补序号、版本和授权回查入口。下载及导出交付前复核当前权限，禁止长期公开地址
- [ ] **A03.04**　核对撤权后历史、导出、预览和缩略图。缺依赖或原件返回明确原因，提供正确定位与不可定位各一例



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| A03-C01 | 同一结论引用两类证据 | 可分别回查，不串步骤 |
| A03-C02 | 同名文件换版 | 旧版页框与单元格不漂移 |
| A03-C03 | 原件缺失 | 无猜测页码、无假链接 |
| A03-C04 | 导出后撤权再访问受控资源 | 拒绝读取，不宣称能收回已离线下载的文件 |

**原包回归边界**　同一结论含数字和合同条款，两条引用独立可追溯。换版后回看原回答仍指旧版，撤权后原文及截图均不可读。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_a03_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p103_dependency_contract.py app/tests/integration/test_p0_09_t01_asset_key_gate.py app/tests/integration/test_p103_v13_a03_citation_target.py app/tests/integration/test_p103_v13_a03_claim_map.py app/tests/integration/test_p103_v13_a03_evidence_envelope.py app/tests/integration/test_p103_v13_a03_rollback.py app/tests/integration/test_p103_v13_a03_samples.py app/tests/unit/test_evidence_metric_result.py app/tests/unit/test_p103_v13_a03_locator.py app/tests/unit/test_v13_a02_execution_context.py)
  for x in app/tests/{integration,unit}/test_v14_a03*.py; do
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

**交付物**　evidence-schema.md、claim-map.jsonl、locator-check.csv → A05/D06。同步给 D10 提供 V34 的实际行为、源码定位及回归结果。

**回退验证**　关闭新增导出引用入口，保留原证据行及授权回查。

在 Harness/changes/实际日期-v14-a03/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
