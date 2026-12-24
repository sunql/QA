# D07 · 跨线增量联合验收与G1

QA-System　｜　Harness V1.4　｜　W1 建表 · W3–4 汇总　｜　P0-09

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　PR #238 尚未合并。已有 J01–J08 表、7 条新用例及 170 条回归的分支记录。J07/J08 部分完成，J04 混合结果当前整体隐藏。不能把分支结果记成主干已过。

**协作与依赖**　先核 #238 实际状态，引用 D01–06、D08/09、B03/B04、C03。J04 使用 A05 技术样本，无须等待 G2 签字。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/session_fork_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/session_fork_service.py)
- [backend/app/api/v1/session.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/session.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/history_visibility.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'p009_d07_support|test_p0_09_v13_d07|J01-J08' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
if command -v gh >/dev/null; then gh pr view 238 --repo sunql/QA --json state,headRefOid,mergeCommit,url; fi
```

## 3. 执行清单

- [ ] **D07.01**　查看 PR #238 的 HEAD 与主干差异。已合并则沿用 Harness/changes/2026-12-16-v13-d07-p0-09；未合并只读复核，不另起同名用例。若关闭未合，先查替代提交
- [ ] **D07.02**　复用 J01–08 的多行拆分及 X01–03，按受改动影响的场景复跑。保留 X02b 及 X03 实际拒绝层，不能将会话级阻断当作逐条指纹已覆盖
- [ ] **D07.03**　向 A05 核 J04 整条隔离与保留有权数值的差异，批准前不放宽。向 D06 收 J07 治理角色、J08 旧依赖裁决。分别列技术结果与决策状态
- [ ] **D07.04**　独立记录规则误降级、工具停用、对象维护及活跃任务回收，核生产调度身份、资产歧义、凭据轮换状态和多副本传播。只查批准证据，不自行轮换凭据
- [ ] **D07.05**　引用 B03 同候选回归、恢复与独立门禁，分代码、场景、生产三栏判定。发现未知填 UNKNOWN 并指定责任人、补证方式，禁止代签

### 分支证据不能直接代签

[PR #238](https://github.com/sunql/QA/pull/238) 的对照基准为 29e189eb。记录原始 PR SHA 与最终合并 SHA。#749 返回九项常规作业成功，独立 failure-set-diff 失败。核对实际轮次及裁决权限，即使属于上下文原因也要保留原状态。生产身份、资产歧义、凭据和多副本缺证一律 UNKNOWN。不得把计数未知填成零，不在本任务轮换任何密钥。


## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D07-C01 | J01/J03 | 同名不同 Owner、单步及多步行列收窄均有有效前态 |
| D07-C02 | J02/J04 | 部分撤权、混合回答、直接下载及引用均无失权原文 |
| D07-C03 | J05/X02 | 生成到交付间撤权无文件泄漏 |
| D07-C04 | J06/X01/X02b/X03 | 副本独立、flush 后故障原子回滚、续问和再次撤权均验证 |
| D07-C05 | J07/J08 | 治理读取有审计，旧依赖未知有明确处置或标 PARTIAL |
| D07-C06 | 四个新增场景和生产四项 | 各自有证据，缺项不得宣告生产可用 |

**原包回归边界**　每一条 J 项均有真实证据或明确阻塞原因。越权或恢复失败禁止放行，CI 总结不能覆盖独立检查失败。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d07_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p0_09_t01_asset_key_gate.py app/tests/integration/test_p0_09_t02_visible_history.py app/tests/integration/test_p0_09_t03_public_example.py app/tests/integration/test_p103_dependency_contract.py app/tests/integration/test_p0_09_batch1_recheck.py)
  for x in app/tests/integration/test_p0_09_v13_d07_{doc,scope}.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); else echo "分支用例待接入 $x"; fi
  done
  for x in app/tests/{integration,unit}/test_v14_d07*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　J01-J08.csv、X01-X03.csv（可从原表派生）、platform-extra.csv、prod-pending.csv、g1-checklist.md → 发布负责人/A05。

**回退验证**　不扩大灰度，关闭受影响入口，保留旧路由和受限访问，复验恢复后再评审。

在 Harness/changes/实际日期-v14-d07/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
