# ONT-09｜行业模板与批量导入导出 · P1

QA-System · V1.5.1 ｜ C_知识与本体 ｜ 第 2 批 ｜ [总控](../00_总控与派单顺序.md) ｜ [主线 00fd8735](https://github.com/sunql/QA/commit/00fd87355f870cd8574213896d7d49dd33c4dc30) ｜ 2026-12-22

## 1. 直接交给 Codex 的指令

在 sunql/QA 独立执行 ONT-09，完成下列实现、测试、恢复验证和归档。先读当前目录适用的 AGENTS.md、CLAUDE.md（若有）、Harness/agents/owner.md 及相关流程、权限、数据治理与测试规范。保留已有改动。先取证、再写失败测试、最小修复、回归。已有等价功能和有效同版证据直接引用，证据缺失先补测；不得为凑任务数重写。不要只交设计或静态样例。阻塞处登记责任人、缺件和复跑条件，继续不依赖该条件的工作。不得自行合并、发版、签署或修改生产环境。

| 执行边界 | 本包安排 |
|---|---|
| 已有基础 | 已有解析和映射 |
| 立即开始 | 补模板版本、导入预检、冲突与幂等回读 |
| 真实联调所需 | INT-02 草稿写入与统一校验，不等画布完工 |
| 交接方向 | ONT-08 批量采纳复用预览和错误模型 |

采购只读，禁止真实催交、审批、任务创建、发送和 ERP/SRM 写入。业务源仅用受控 SELECT；配置与测试写入限定授权隔离环境。模型调用复用网关及 TokenUsageService，日志不得含密钥、连接串或真实敏感正文。沿用现有接口、国际化、权限及审计规范。

## 2. 源码定位与复用依据

以 [本包起查文件](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/relation_access.py) 和下列相邻模块定位调用链。清单不限定改动范围。先查当前 HEAD、同主题 PR 与既有结果，已完成项只登记提交和证据。

- main · [backend/app/services/knowledge/relation_keys.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/knowledge/relation_keys.py)
- main · [backend/app/services/ontology_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/ontology_service.py)
- main · [backend/app/services/semantic_release_service.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/services/semantic_release_service.py)
- main · [frontend/src/pages/OntologyPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/OntologyPage.tsx)
- main · [frontend/src/pages/OntologyPropertyAdminPage.tsx](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/frontend/src/pages/OntologyPropertyAdminPage.tsx)

```bash
git status --short --branch
git rev-parse HEAD
git log -8 --oneline
git ls-files | grep -Ei 'OntologyPage|OntologyPropertyAdminPage|ontology_service|relation_keys|semantic_release_service|ont_09|ONT-09' | head -100
```

### V1.5.1 建设范围与完成条件

**复用与依赖**　沿用 Excel 解析、字段映射及 INT-02 单一草稿写入路径。与 ONT-07 共用校验器，可并行开发。

**建设顺序**　先交采购、供应商、物料模板与版本化 JSON 结构，明确稳定编码、父子关系、属性类型、约束、映射和责任归属。导入先预览新增、修改、冲突和无变化项，提供行列错误及依赖原因。默认不因缺行删除原有对象。批量确认只生成草稿，导出排除密钥和无权资源。

**验收与交付**　Excel 和 JSON 各完成一次导出、空环境导入、再导出，业务结构等价。重复导入新增为 0。缺引用、重复编码、循环继承、权限不足和中断均不污染生效版。交付模板、字段说明、错误样本与批次恢复记录。

## 3. 分步实施清单

执行顺序为 T01 盘点 → Δ 专项 → T02 至 T08 按依赖补缺。Δ 与后续步骤共用一次实现和测试，已有同版证据直接引用。真实联调依赖只约束对应场景，先交可用样本。

### ONT-09.Δ　首项差异验证

- [ ] 按稳定编码预览模板，输出行列错误、冲突及无变化统计，复用草稿校验器。
- [ ] 同一文件导入两次后导出再预览。将实际结果写入 C09，记录修复前后证据和下游复验人。
- [ ] 若现有能力已满足 C09，保留复用结论并跳过该项开发。

### ONT-09.T01　建立差异表

- [ ] 对照 既有字段映射和本体写服务，追踪入口、调用链、数据读写、权限、开关及测试。为下表逐行登记已有证据、仅补测、需修改或外部阻塞。冻结样本与比较基线，记录初始失败或已通过节点。

### ONT-09.T02　提供采购、供应商、物料模板及版本化 JSON

- [ ] 提供采购、供应商、物料模板及版本化 JSON。先固定“未知版本、缺必填列、重复编码”的输入与断言，再补缺口。
- [ ] 完成条件为明确文件、行列、字段和修复提示。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-09.T03　解析依赖图并预览新增、变化、冲突与无变化

- [ ] 解析依赖图并预览新增、变化、冲突与无变化。先固定“乱序父子、缺引用和循环继承”的输入与断言，再补缺口。
- [ ] 完成条件为乱序可解析，错误定位到原行，预览零写入。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-09.T04　复用维护权限和草稿服务原子提交

- [ ] 复用维护权限和草稿服务原子提交。先固定“提交时撤权或修订冲突”的输入与断言，再补缺口。
- [ ] 完成条件为批次不产生半成品，拒绝原因可审计。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-09.T05　按批次和稳定编码幂等处理

- [ ] 按批次和稳定编码幂等处理。先固定“重复上传及第二次文件缺一行”的输入与断言，再补缺口。
- [ ] 完成条件为重复新增0，缺行不删原对象。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-09.T06　导出脱敏Excel和JSON

- [ ] 导出脱敏Excel和JSON，独立库往返比较。先固定“模板导出后在空环境重建再导出”的输入与断言，再补缺口。
- [ ] 完成条件为结构等价，无密钥和隐藏对象。记录实际测试节点、前后差异和受影响的旧入口。

### ONT-09.T07　跨模块联验

- [ ] 中途中断后再次提交同一批次。验证可判定已提交或回滚，重试不重复发布。提供可复查的输入、原始结果与证据路径。ONT-08 批量采纳复用预览和错误模型。归属上游的缺陷仅提交复现和契约回归，复用上游修复。

### ONT-09.T08　恢复和交付

- [ ] 停用导入，撤销指定批次未发布草稿，保留其他用户修改。对照恢复前后版本、权限、业务结果和审计。交接前按第 4 节逐项更新状态，明确未覆盖的环境与角色。

## 4. 验收矩阵

逐行回填通过、失败、阻塞或经批准不适用，并附测试节点或证据路径。复用结果注明 SHA、环境与配置。C09 是本次增补场景。

| 编号 | 任务 | 输入与操作 | 必须断言 | 结果 |
|---|---|---|---|---|
| ONT-09.C01 | T02 | 未知版本、缺必填列、重复编码 | 明确文件、行列、字段和修复提示 | 待验证 |
| ONT-09.C02 | T03 | 乱序父子、缺引用和循环继承 | 乱序可解析，错误定位到原行，预览零写入 | 待验证 |
| ONT-09.C03 | T04 | 提交时撤权或修订冲突 | 批次不产生半成品，拒绝原因可审计 | 待验证 |
| ONT-09.C04 | T05 | 重复上传及第二次文件缺一行 | 重复新增0，缺行不删原对象 | 待验证 |
| ONT-09.C05 | T06 | 模板导出后在空环境重建再导出 | 结构等价，无密钥和隐藏对象 | 待验证 |
| ONT-09.C06 | T07 | 中途中断后再次提交同一批次 | 可判定已提交或回滚，重试不重复发布 | 待验证 |
| ONT-09.C07 | T08 | 权限不足或依赖不可用时重复首个相关场景 | 拒绝或报告待验，不扩权，不把未知状态当作成功 | 待验证 |
| ONT-09.C08 | T08 | 停用导入，撤销指定批次未发布草稿，保留其他用户修改 | 恢复后重跑关键正反例，保留审计及最新撤权，无新增业务副作用 | 待验证 |
| ONT-09.C09 | Δ | 同一文件导入两次后导出再预览 | 第二次无重复对象，往返后编码及关系保持一致 | 待验证 |

## 5. 起始测试与补测

以下测试作为相邻能力回归，不能代替本包新断言。先确认服务端、迁移目标和测试配置指向独立可销毁的真实 PostgreSQL，按模块启用相应依赖。不得对生产库运行，不以 SQLite 或模拟端点替代真实联验。缺失节点必须列出，不得静默通过。路径已迁移时查找等价节点并记录映射。

- main · [backend/app/tests/integration/test_v14_d03_inheritance.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_d03_inheritance.py)
- main · [backend/app/tests/integration/test_v14_ont03_governance.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/integration/test_v14_ont03_governance.py)
- main · [backend/app/tests/unit/test_v14_p105_relation_keys.py](https://github.com/sunql/QA/blob/00fd87355f870cd8574213896d7d49dd33c4dc30/backend/app/tests/unit/test_v14_p105_relation_keys.py)

从仓库根目录用 Bash 执行。先按仓库文档准备依赖与隔离环境。

```bash
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_v14_d03_inheritance.py app/tests/integration/test_v14_ont03_governance.py app/tests/unit/test_v14_p105_relation_keys.py)
  pending=()
  for f in "${pending[@]}"; do
    if test -f "$f"; then suites+=("$f"); else echo "待联调 $f"; fi
  done
  shopt -s nullglob
  for f in app/tests/{unit,integration}/test_v15_ont_09*.py; do suites+=("$f"); done
  test "${#suites[@]}" -gt 0
  for f in "${suites[@]}"; do test -f "$f"; done
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
  git diff --check
)
```

前端沿用当前页面与请求封装，分页按现有规范。以下为建议新增测试名，已覆盖时替换为真实路径。验证空态、超时、错误重试、长文本、键盘、窄屏、中英文、失权及旧深链，留脱敏截图与实际响应。先确认依赖与测试服务。

```bash
(
  set -e
  cd frontend
  npm run test -- src/pages/__tests__/v15_ont_09.test.tsx
  npm run build
  npm run test:e2e -- e2e/v15_ont_09.spec.ts
)
```

## 6. 交付、回退和完成定义

1. 复用同主题归档，否则使用 `Harness/changes/<日期>-v15-ont-09/`。baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 分别登记基线、契约、实施、验证、恢复及结论。仓库有专门模板时按其规范组织。
2. 每条 C 编号关联真实测试节点或人工操作、期望/实际、提交与环境、角色、数据/模型版本、退出码、失败和重试原件。仓库覆盖率不低于 80%，不降低更严标准。新增 integration 文件交 INT-08 统一核基线，不自行调分片。涉及迁移验证唯一头、旧数据兼容与恢复。
3. **本包回退**　停用导入，撤销指定批次未发布草稿，保留其他用户修改。任何越权、泄露或业务写入立即停止受影响路径。不可用的依赖保留待验，不修改测试门槛。
4. **交付给下游**　ONT-08 批量采纳复用预览和错误模型。按“复用、补测、实际修改、仍阻塞”分别列出路径与证据，独立判断可交接、可验收、可启用。未取得真实回执或业务确认不代签。
