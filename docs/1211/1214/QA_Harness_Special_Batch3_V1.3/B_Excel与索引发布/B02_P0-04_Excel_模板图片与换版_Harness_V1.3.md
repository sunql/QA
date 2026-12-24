# B02 · P0-04 Excel 模板图片与换版

QA-System ｜ Harness V1.3 ｜ Excel与索引发布 ｜ W1–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　保留 excel_cell_semantics.py 的原式、缓存状态及坐标，沿用 formulaCells / formulaSupport，新增下游消费。

**依赖与分工**　与 C01 分离适配器，B02 管 office_adapters.py，B01 管发布，A03 消费定位。

## 2. 源码与现有测试定位

- [backend/app/services/office_adapters.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/office_adapters.py)
- [backend/app/services/document_parser.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/document_parser.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/documents.py)
- [backend/app/services/excel_cell_semantics.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/excel_cell_semantics.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'formulaCells|formulaSupport|_parseXls|parseProfile|_excelLocator|image_anchor' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-04|P004'
```

## 3. 本轮执行清单

- [ ] **B02.01**　T01 为 XLS、XLSX、隐藏页、合并多级表头、浮动图片、缺公式缓存各建一对版本，列原件哈希、预期差异和受控范围。

- [ ] **B02.02**　T02 从上传、模板重分配、换版、重解析、重索引追踪 profile 的请求、PG、任务载荷和实际读取，先定位丢失点。

- [ ] **B02.03**　T03 复用配置实体，显式选择优先，兼容才继承，冲突待确认。模拟服务重启和延迟旧任务，拒绝覆盖新配置。

- [ ] **B02.04**　T04 恢复合并表头路径及原始坐标，消费公式元数据。真零、缺缓存、旧格式不可读必须可辨。隐藏内容未获授权不得发布。

- [ ] **B02.05**　T05 提取原图字节与 SHA256，区分单点、双点、绝对锚点，保存页签及坐标。隔离转换 XLS 对照图片和页签数，保留原件；有损转待复核。

- [ ] **B02.06**　T06 按内容哈希和配置版本判定复用，移动只更新引用，换图重新提取；同图两处保留两个位置。测试插行、改名、断点续跑及重复任务。

- [ ] **B02.07**　T07–08 走 B01 真实换版与恢复，复查旧引用、公式定位及图片预览，输出每个样本五路径结果。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-04.C01 | XLS转换前后图片或页签数不符 | 待复核，不发布缺失内容 | 复验 |
| P0-04.C02 | 合并标题及隐藏页 | 主格定位保留，隐藏策略生效 | 复验 |
| P0-04.C03 | 缓存缺失的公式与实际零值 | 状态不同 | 复验 |
| P0-04.C04 | 相同图片出现在两处 | 内容复用，位置有两个 | 复验 |
| P0-04.C05 | 插行、工作表改名和图片移动 | 新锚点正确，旧引用不漂移 | 复验 |
| P0-04.C06 | 换版中断重跑 | 无重复块，未完成版本不可检索 | 复验 |
| P0-04.C07 | 模板重分配后重索引 | 配置版本保持，回退后原版仍可查 | 复验 |
| P0-04.X01 | 旧任务运行期间重新分配模板 | 晚到结果不覆盖当前配置 | 复验 |
| P0-04.X02 | 同图出现两处后仅移动一处 | 一份内容、两个定位，原版不漂移 | 复验 |
| P0-04.X03 | 主路径与降级路径读同一公式 | 原式和缓存语义一致或明确标不可用 | 复验 |
| P0-04.V13-01 | 同图移位原哈希不变，换图哈希改变，旧版位置不漂移 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-04.V13-02 | 转换不完整阻断发布，缺转换引擎仅记待验 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_office_adapters.py app/tests/unit/test_document_parser.py app/tests/unit/test_excel_cell_semantics.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　pairs.csv、profile-trace.csv、anchors.jsonl、version-diff.csv → A03/A05

**回退演练**　切回旧配置和发布版本，恢复旧锚点，禁止原位覆盖原件。

在 Harness/changes/<日期>-v13-b02-p0-04/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
