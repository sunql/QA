# C01 · P0-03 PDF 表格恢复与混排验证

QA-System ｜ Harness V1.3 ｜ PDF解析 ｜ W1–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　沿用 pdf_region_router.py、pdf_region_crop.py、document_region_service.py。原合成件混排86.95%、跨页表格37.50%、图纸43.33%。

**依赖与分工**　C线独立管理 PDF 专用模块。公共适配调用与 B02 协调，B01 提供版本，A03 消费定位；无真实语料先跑合成对照。

## 2. 源码与现有测试定位

- [backend/app/services/document_parser_routing.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/document_parser_routing.py)
- [backend/app/services/document_parser.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/document_parser.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/documents.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'pdf_region_router|pdf_region_crop|document_region_service|parse_engine|OCR' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-03|P003'
```

## 3. 本轮执行清单

- [ ] **C01.01**　T01 取原30份54页合成集作基线，另建经授权的脱敏业务集，按五组列每页文字、表格单元格、图片批注与坐标真值，保留失败页。

- [ ] **C01.02**　T05 优先恢复行列边界、跨行跨列和页眉，按列对齐及相邻页表头判断续表。重复表头不入数据，列不兼容拆表，跨页保留每个来源页框。

- [ ] **C01.03**　T02–04 补旋转与缩放逆变换，同位置同文字去重，不同位置同值不能丢。图纸批注单独裁剪，原生正文与扫描注释并存，坐标还原到原页。

- [ ] **C01.04**　T06 枚举空白、部分、失败、完成等实际页状态，单页失败按版本和区域重试，成功块不重复，未通过候选不得发布。

- [ ] **C01.05**　T07 固定归一化和分母，按组汇总 1−总编辑距离/参考字符总数，空白页单独审。另测合并单元格、行列和跨页准确性，不以文字分数替代结构检查。

- [ ] **C01.06**　T08 输出新旧差异、真实引擎配置和脱敏定位截图。联 B01 切回原版，撤权后预览拒绝且不输出截图。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-03.C01 | 纯文本含页眉 | 正文不重复且可追踪页眉 | 复验 |
| P0-03.C02 | 文字页嵌扫描批注 | 两个区域均有内容与位置 | 复验 |
| P0-03.C03 | 旋转页与双栏 | 原页定位正确，顺序符合人工标注 | 复验 |
| P0-03.C04 | 原生文本与OCR重叠 | 同一区域仅一个有效块 | 复验 |
| P0-03.C05 | 跨页表头重复、不同表相邻 | 续表正确，独立表不合并 | 复验 |
| P0-03.C06 | 空白、损坏、超时 | 状态可区分，禁止静默跳过 | 复验 |
| P0-03.C07 | 受限原件预览及引用 | 当前无权用户不能取得原文或截图 | 复验 |
| P0-03.X01 | 原生文字旁为图片扭矩值 | 同页两种来源都可定位，12.5 及单位不丢 | 复验 |
| P0-03.X02 | 两处相同金额与一处重复文字层 | 保留两个实际位置，重叠部分去重 | 复验 |
| P0-03.X03 | 单页超时后补跑 | 其余页标识稳定，未就绪候选不可见 | 复验 |
| P0-03.V13-01 | 清晰扫描≥95%，页状态覆盖100%，静默丢页0 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-03.V13-02 | 混排、表格、图纸逐组目标≥95%，合成与真实分别列；未达不得宣称达标 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-03.V13-03 | 相邻异表不得误拼，跨页同表不漏行，逐格真值可回查 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_document_parser_routing.py app/tests/unit/test_document_parser.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　manifest.csv、page-diff.csv、cells.jsonl、quality-report.md、脱敏截图 → B01/A03/A05

**回退演练**　关闭新表格策略并恢复旧发布指针，失败页保留待审。

在 Harness/changes/<日期>-v13-c01-p0-03/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
