# B01 · P0-02 真实向量发布与恢复

QA-System ｜ Harness V1.3 ｜ Excel与索引发布 ｜ W1–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　复用片段归属校验、版本指针、四态夹具及现有发布服务。替身测试仅证明分支逻辑。

**依赖与分工**　向 B02、C01 先提供版本状态和索引标识，真实检索与 A01 联验。独占公共发布逻辑。

## 2. 源码与现有测试定位

- [backend/app/services/document_index_publish_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/document_index_publish_service.py)
- [backend/app/tests/integration/test_p0_02_acceptance.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/tests/integration/test_p0_02_acceptance.py)
- [backend/app/services/knowledge/document_search.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/knowledge/document_search.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'document_index_publish|_filterHitsByPointer|embedding_dimension|release-fixture' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-02|P002'
```

## 3. 本轮执行清单

- [ ] **B01.01**　T04 隔离 Milvus 集合建立两版同名文件和唯一检索标记。记录模型、维度、运行号、实际 topK、PG 指针、命中归属及时间。

- [ ] **B01.02**　T05 先写错文档、错版本、缺归属和重复块，再测试两个候选并发、旧运行迟到及半写中断。核对指针与事件只成功提交一次。

- [ ] **B01.03**　T06 经原读取路径验证旧版、候选、发布、回滚四态。旧版高相似不得覆盖有效版，失权和禁用不交付。

- [ ] **B01.04**　T07 模拟 flush 超时、进程重启、乱序重发、模型或维度变化。先复查状态再有界重试，维度变化隔离重建，超时未证实可查不得发布。

- [ ] **B01.05**　T08 反向切回旧指针与关联索引，核对真实业务查询和重放幂等，附隔离集合清理记录。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-02.C01 | 旧版有效，候选写到一半中断 | 旧版仍可读且候选命中0 | 复验 |
| P0-02.C02 | 两个运行并发争用旧指针 | 一次成功，另一运行可重试且不覆盖赢家 | 复验 |
| P0-02.C03 | 片段数量相等但ID不符或向量不可见 | 禁止发布 | 复验 |
| P0-02.C04 | flush 超时后实际已落库 | 复查后不重复插入 | 复验 |
| P0-02.C05 | 提交后消息重复、乱序或进程重启 | 图和向量最终对账一致 | 复验 |
| P0-02.C06 | 发布后旧缓存命中、禁用或删除 | 正式结果违规命中0 | 复验 |
| P0-02.C07 | 回退目标已失效或权限收回 | 拒绝回退，安全下架 | 复验 |
| P0-02.X01 | 正确 ID 集合但错误文档或版本 | 真实读取不能越界，污染候选不得生效 | 复验 |
| P0-02.X02 | 旧无版本数据与当前候选共存 | 按兼容范围核验，缺归属不得进入正式结果 | 复验 |
| P0-02.V13-01 | 真实检索旧版可查→候选不可见→新版可查→回滚旧版 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-02.V13-02 | 向量返回条数相同但归属不符时拒绝发布 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p0_02_acceptance.py app/tests/integration/test_p0_02_batch1_recheck.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　release-fixture.json、topk.csv、recovery.md → B02/C01/A01/B03

**回退演练**　恢复两个版本指针的一致状态，保留失败候选证据，不删除有效集合。

在 Harness/changes/<日期>-v13-b01-p0-02/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
