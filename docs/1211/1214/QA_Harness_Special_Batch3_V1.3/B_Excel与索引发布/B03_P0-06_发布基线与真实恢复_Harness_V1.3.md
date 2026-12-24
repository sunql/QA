# B03 · P0-06 发布基线与真实恢复

QA-System ｜ Harness V1.3 ｜ Excel与索引发布 ｜ W1 准备，W3–5 复跑 · 发布协同 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　沿用51套核心集合，核对当前清单。0205→0216与末级往返已有证据，f46761a1 三轮不代表新候选。

**依赖与分工**　先发环境清单，D07 先给联合测试节点，各线代码冻结后执行最终轮次。D07 收集结论。

## 2. 源码与现有测试定位

- [.github/workflows/ci.yml](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/.github/workflows/ci.yml)
- [.github/scripts/check_core_test_set.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/.github/scripts/check_core_test_set.py)
- [backend/app/tests/unit/test_ci_check_core_test_set_absolute.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/tests/unit/test_ci_check_core_test_set_absolute.py)
- [.github/ci-core-test-set.json](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/.github/ci-core-test-set.json)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'check_core_test_set|ci-core-test-set|flush|pytest-timeout' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-06|P006'
```

## 3. 本轮执行清单

- [ ] **B03.01**　比对实际 CI 与测试节点，核 #221 守望脚本，空状态不作失败，轮次须有实际 attempt 递增。输出增删与重命名，门禁变更独立提审。

- [ ] **B03.02**　复用 Milvus 限流定位，验证超时止于单用例且其他用例继续。拆分 testSyncMissingEmbeddings 的类和属性同号场景，核实预期后才修断言，不跳过真实错误。

- [ ] **B03.03**　用隔离备份恢复到另一测试库，对照迁移头、关键表计数、会话归属、证据、索引指针与向量可检索性。若新增迁移补实际头升级，记录既有漂移，禁止顺手改历史迁移。

- [ ] **B03.04**　同一候选 SHA 连续三轮，逐轮记录前端及8个后端作业、核心缺失和独立差异检查。没有 CI 操作权限时准备命令和本地结果，远程轮次标待跑。

- [ ] **B03.05**　独立检查失败保留原日志、退出码、配置差异与裁决，不能把旧版裁决移植过来。变更 SHA 重新冻结。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-06.C01 | 核心用例出现一项失败 | 核心检查非零 | 复验 |
| P0-06.C02 | 分片取消或收集为零 | 结果不可用，不计绿 | 复验 |
| P0-06.C03 | 测试密钥无效 | 保留配置错误负例 | 复验 |
| P0-06.C04 | 无真实MinIO | 依赖缺失，不得静默跳过 | 复验 |
| P0-06.C05 | 升级前后 | 单头、保留存量数据、差异有处置 | 复验 |
| P0-06.X01 | CI 总结成功但独立检查失败 | 保留两个结论及作业 ID，不能自动签署 | 复验 |
| P0-06.X02 | 仅更换测试集合或修改提交 | 原轮次不并入新基线 | 复验 |
| P0-06.V13-01 | 三轮同 SHA、核心失败0且无静默丢失，常规失败与独立门禁分别披露 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-06.V13-02 | 恢复库与备份校验一致，旧版迁移成功不能替代恢复 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_ci_check_core_test_set_absolute.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　runs.csv、gate-diff.md、restore-check.csv → D07

**回退演练**　恢复上次已审配置与隔离测试快照，保留失败日志和未完成项。

在 Harness/changes/<日期>-v13-b03-p0-06/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
