# D10 · 知识文档与守卫测试对齐

QA-System　｜　Harness V1.4　｜　W1–4 分批　｜　FIX-07 · V27–V35

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　seed_menu_config 文档数字不一致，schema 版本实际使用 SHA256，预览已保留 versionId。旧 wiki 批次提交 88435c05 未取到，按当前目录查找，不重建不存在的条目。

**协作与依赖**　D 线测试负责人汇总。A 复核路由与 Agent，B 复核存储，C 复核引用，D 复核菜单与工具。模块作者提交差异，本包只汇总缺项及独立文档改动。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/scripts/seed_menu_config.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/scripts/seed_menu_config.py)
- [backend/app/services/schema_introspection_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/schema_introspection_service.py)
- [backend/app/api/v1/documents.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/api/v1/documents.py)
- [backend/app/services/agent_runtime_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/agent_runtime_service.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'max_iterations|AgentLoopResult|unified_id|AGENT_RUN|DocumentQaCitationList|routing_metrics_service' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **D10.01**　建立编号、原文、实际符号和回归节点对照。文件缺失先查路径迁移和已有 PR，缺源登记未核验
- [ ] **D10.02**　逐条核对菜单叶数、循环和返回结构、缓存与状态顺序、降级计量，引用程序定义替代硬编码统计
- [ ] **D10.03**　核对数据模型、路由分级、工具白名单、预览版本、Schema 指纹及指标桶。旧断言先确认业务语义，不能通过删断言或改回旧行为解决
- [ ] **D10.04**　纯说明与执行测试分开提交，检查链接、代码片段和真实节点。测试改动与模块作者同步，不在本包改产品行为



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| D10-C01 | V27 菜单、V28 循环和结果、V29 缓存顺序 | 分别有定义与实际路径 |
| D10-C02 | V30 模型计量、V31 存储模型、V32 Chat 路由 | 列出对应版本或待验原因 |
| D10-C03 | V33 工具清单 | 数量来源可重算 |
| D10-C04 | V34 预览 | 重定向保留请求版本，有行为测试 |
| D10-C05 | V35 哈希及 L3 桶 | 注释、计算和兼容策略一致 |

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_d10_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  mapfile -t suites < <(git ls-files app/tests | grep -E "/test_.*(routing_metrics|document_preview|schema_introspection|seed_menu).*\.py$" | sort -u)
  for x in app/tests/{integration,unit}/test_v14_d10*.py; do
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

**交付物**　wiki-verdict.csv、引用差异清单、守卫测试结果 → D07及各模块作者。

**回退验证**　按文档或测试提交分别回退，保留正确的生产实现。

在 Harness/changes/实际日期-v14-d10/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
