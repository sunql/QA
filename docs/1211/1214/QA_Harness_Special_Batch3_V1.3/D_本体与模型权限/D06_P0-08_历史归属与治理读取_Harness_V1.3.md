# D06 · P0-08 历史归属与治理读取

QA-System ｜ Harness V1.3 ｜ 本体与模型权限 ｜ W1–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　复用混合归属预览过滤、fork、审计与回填回退工具。

**依赖与分工**　D05 共用撤权场景，D07 执行 J07/J08 联验；普通管理员和治理授权分离方案需有业务决策。

## 2. 源码与现有测试定位

- [backend/app/api/v1/session.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/session.py)
- [backend/app/services/history_visibility.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/history_visibility.py)
- [backend/app/services/session_fork_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/session_fork_service.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'HistoryVisibility|session_guard|forkSessionCopy|ownership' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-08|P008'
```

## 3. 本轮执行清单

- [ ] **D06.01**　依据 T05 决策书写普通用户、普通管理员、治理授权、无主会话矩阵。未批准不新增角色、不扩大正文读取。

- [ ] **D06.02**　构造本人、混合、无主、公共样例与历史依赖未知数据，验证列表、分页、详情、复制、续问、导出可见集合一致。

- [ ] **D06.03**　核对正文读取审批依据与审计，审计失败不能返回受限内容。缺失历史依赖禁止伪造执行时权限。

- [ ] **D06.04**　在隔离副本做只读盘点，复用已有演练。新增缺陷才重跑修复、重复执行与回退，生产只交核对单。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-08.C01 | 本人已归属 | 可读，正常续问 | 复验 |
| P0-08.C02 | 普通他人 | 读取、删除、导出均拒绝 | 复验 |
| P0-08.C03 | 历史无主或混合所有者 | 隔离，不自动认领 | 复验 |
| P0-08.C04 | 全新合法会话 | 服务端绑定当前用户 | 复验 |
| P0-08.C05 | 本人已失权 | 旧结果、引用、下载不可用 | 复验 |
| P0-08.C06 | 公开副本 | 可读脱敏内容，原件不可达 | 复验 |
| P0-08.X01 | 已登记空会话与遗留无主同测 | 不能自动认领其他会话 | 复验 |
| P0-08.X02 | 回填后人工修改再回退 | 保留人工修改并登记冲突 | 复验 |
| P0-08.V13-01 | 拒绝访问不新增消息、任务或副本，审计按既有规则写入 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-08.V13-02 | 混合归属列表不暴露他人预览，未知依赖策略未决不签验收 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_session_guard_api.py app/tests/integration/test_p0_08_c05.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　role-matrix.csv、ownership-counts.csv、audit-proof.md → D07

**回退演练**　关闭新增治理读路径，恢复测试副本，保留审计记录。

在 Harness/changes/<日期>-v13-d06-p0-08/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
