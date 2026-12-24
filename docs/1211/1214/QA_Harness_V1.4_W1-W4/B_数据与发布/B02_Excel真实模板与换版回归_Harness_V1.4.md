# B02 · Excel真实模板与换版回归

QA-System　｜　Harness V1.4　｜　W1–2　｜　P0-04

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 993e7718 模板、公式缓存、合并表头、隐藏页和图片锚点。仅按真实文件差异修改解析。

**协作与依赖**　先离线解析，索引切换调用 B01，向 A03 交单元格和原图证据。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/office_adapters.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/office_adapters.py)
- [backend/app/services/document_parser.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/document_parser.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/documents.py)
- [backend/app/services/excel_cell_semantics.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/excel_cell_semantics.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE '_parseXlsx|_excelLocator|excel_cell_semantics' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **B02.01**　准备脱敏 XLS 和 XLSX 作业指导书及新版。记录哈希、工作表、打印区、合并范围、原图与坐标真值。样本不足先用合成夹具
- [ ] **B02.02**　用真实转换引擎比较转换前后工作表、公式/缓存、图片数量与可定位性。列出格式不可逆的变化，禁止不完整文件发布
- [ ] **B02.03**　构造同图移位、原位换图、公式无缓存和隐藏页混合，跟踪配置从模板到最终 chunk 的传递
- [ ] **B02.04**　经 B01 完成两版切换和回滚，A03 回查旧版，记录重试是否造成重复片段



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| B02-C01 | 空缓存公式 | 保留原式并标未知，不写零 |
| B02-C02 | 同图移位及换图 | 前者原图哈希不变、位置变化，后者哈希变化 |
| B02-C03 | 隐藏页与跨列合并 | 按配置处理且字段有来源 |
| B02-C04 | 缺转换引擎 | 真实转换待验；漏图或结构缺失阻止发布 |
| B02-C05 | 新旧版对照 | 引用仍命中正确工作表及原图 |

**原包回归边界**　同图移位原哈希不变，换图哈希改变，旧版位置不漂移。转换不完整阻断发布，缺转换引擎仅记待验。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_b02_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_office_adapters.py app/tests/unit/test_document_parser.py app/tests/unit/test_excel_cell_semantics.py)
  for x in app/tests/{integration,unit}/test_v14_b02*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　pairs.csv、profile-trace.csv、anchors.jsonl、version-diff.csv → A03/A05。

**回退验证**　恢复原模板版本与解析配置，请 B01 切回上次有效索引，保留原文件。

在 Harness/changes/实际日期-v14-b02/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
