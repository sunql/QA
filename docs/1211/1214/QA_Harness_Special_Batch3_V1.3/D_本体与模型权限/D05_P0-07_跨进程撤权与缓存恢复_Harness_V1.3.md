# D05 · P0-07 跨进程撤权与缓存恢复

QA-System ｜ Harness V1.3 ｜ 本体与模型权限 ｜ W2–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　复用双进程测试、权限版本、p007_barrier_fixture.py 和缓存身份隔离。

**依赖与分工**　D01 提供权限规则；D07 负责 PDF 联验。本包只扩展缓存与屏障测试。

## 2. 源码与现有测试定位

- [backend/app/services/data_permission_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/data_permission_service.py)
- [backend/app/services/policy_version_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/policy_version_service.py)
- [backend/app/services/permission_cache_monitor.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/permission_cache_monitor.py)
- [backend/app/services/pending_delivery_query.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/pending_delivery_query.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'p007_barrier_fixture|revokeSubjectGrants|policy_version|pending_delivery_query' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P0-07|P007'
```

## 3. 本轮执行清单

- [ ] **D05.01**　同一测试库启动不同 PID，B 预热，A 分别撤权提交与回滚，绑定时钟和请求编号。

- [ ] **D05.02**　断开监听，注入乱序通知与旧值慢读回填；模拟无缓存恢复及权威源不可用。验证撤权后旧值不能重新成为有效决定。

- [ ] **D05.03**　在查询、流式分段、证据下载和导出前用屏障停住，提交撤权再恢复，检查后续交付及日志。

- [ ] **D05.04**　统计提交到首次拒绝的时延、样本数、最大值与异常，复用原阈值。生产观测未知单列。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P0-07.C01 | A事务回滚 | 版本不变，B仍按原有效权限服务 | 复验 |
| P0-07.C02 | A提交、B正常监听 | 普通缓存5秒内失效 | 复验 |
| P0-07.C03 | B丢通知 | 权威核对仍满足时限 | 复验 |
| P0-07.C04 | B收到旧序号 | 不回退且不覆盖新值 | 复验 |
| P0-07.C05 | 权威库不可用 | 敏感请求拒绝 | 复验 |
| P0-07.C06 | 已生成未领取的导出 | 撤权后下载失败 | 复验 |
| P0-07.X01 | 授权读取中途撤权后旧响应晚到 | 不能写回可用的旧许可 | 复验 |
| P0-07.X02 | 同日采购筛选不变但身份改变 | 无跨用户缓存复用 | 复验 |
| P0-07.V13-01 | 事务回滚不产生无效撤权，已提交撤权后的敏感交付为0 | 记录输入、期望及实测差异 | 本轮取证 |
| P0-07.V13-02 | 同问不同身份不串缓存，监听恢复不复活旧权限 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_table_acl_end_to_end.py app/tests/integration/test_p0_08_c05.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　timeline.csv、cache-recovery.md → D07

**回退演练**　停用决策缓存，走权威复核，无法确认则拒绝敏感交付。

在 Harness/changes/<日期>-v13-d05-p0-07/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
