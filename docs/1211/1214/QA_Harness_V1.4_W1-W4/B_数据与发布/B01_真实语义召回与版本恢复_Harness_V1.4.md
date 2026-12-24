# B01 · 真实语义召回与版本恢复

QA-System　｜　Harness V1.4　｜　W1–2　｜　FIX-06 · V23

## 1. 直接交给 Codex 的指令

在 sunql/QA 中执行本任务，交付可复核的改动、测试和验收证据。先读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范，核对本地 HEAD、相关 PR 和 Harness/changes。基线为 [29e189eb](https://github.com/sunql/QA/commit/29e189eb5337351f24e34d370f55b01c24f9e0bd)。若更新已实现目标，记录文件、测试节点及提交后跳过对应开发。已有实现缺证只补测。缺陷先复现再做最小修改，预先失败与新回归分别登记。业务规则未定时保留现有安全边界，继续不受影响的工作。

**已知基础**　复用 #225 真实 Milvus 加确定性向量的机制验证，已有 list_collections 检查、动态 ef 和 verifyAndPublishIndexRun，新增真实模型语义结果。

**协作与依赖**　先用已授权小语料建集合，B02、C01 提供版本对后再跑联合发布。B01 独占发布指针。

只做前四周增量，采购样例限只读。排除询价及催货状态机、审批、外发和 ERP 写入。不得替业务签核、部署或扩大生产流量。

## 2. 代码定位与边界

- [backend/app/services/document_index_publish_service.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/document_index_publish_service.py)
- [backend/app/tests/integration/test_p0_02_acceptance.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/tests/integration/test_p0_02_acceptance.py)
- [backend/app/services/knowledge/document_search.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/services/knowledge/document_search.py)
- [backend/app/infrastructure/milvus_client.py](https://github.com/sunql/QA/blob/29e189eb5337351f24e34d370f55b01c24f9e0bd/backend/app/infrastructure/milvus_client.py)

上述为定位入口。改名时按符号追踪，禁止复制既有服务或覆盖并行任务。先在仓库根目录运行以下只读检查。

```bash
set -euo pipefail
git rev-parse HEAD
git status --short
git grep -nE 'hnswSearchParams|rollbackToVerifiedRun|_ownershipMatches' -- backend/app backend/scripts frontend/src scripts/ci .github | sed -n '1,65p'
```

## 3. 执行清单

- [ ] **B01.01**　核对真实模型名、版本、维数、度量、归一化与集合身份。列出全部 HNSW 调用，已走统一函数只登记证据
- [ ] **B01.02**　使用隔离命名空间与 D04 许可的真实模型。为固定同义提问准备真值 ID、干扰文档和两版文档，记录 TopK、排名和召回分母
- [ ] **B01.03**　插入、核验数量与 ID 及归属，再切换指针。模拟超时后先读回核验，禁止假定失败直接重复写入。区分存储可见和语义有效
- [ ] **B01.04**　核对换版、恢复旧指针、重复运行与隔离清理，交同一版本清单给 A01、B02、C01



## 4. 验收矩阵

| 用例 | 条件与动作 | 判定依据 |
|---|---|---|
| B01-C01 | 断连重连及 limit 大于 64 | 健康检查执行，ef 不低于 limit |
| B01-C02 | 数量同但归属错 | 禁止发布 |
| B01-C03 | 超时后部分可见 | 未通过对账不切换 |
| B01-C04 | 真实模型检索 | 报告 Recall@K、漏召及授权过滤，合成向量不得冒充 |
| B01-C05 | 恢复旧版本 | 新查询和历史定位均指向预期版本 |

**原包回归边界**　真实检索旧版可查→候选不可见→新版可查→回滚旧版。向量返回条数相同但归属不符时拒绝发布。已有等价证据可以引用，新增改动影响到的路径再跑。

逐行记录 PASS、FAIL、BLOCKED 或有依据的 N/A。核对前态、实际返回和副作用，保留负例。仅有历史报告、环境错误、跳过或未运行时，不填本轮通过。

## 5. 起始回归与补测

执行前核对应用、迁移和测试夹具最终连接到专用可销毁 PG、隔离缓存、Milvus、Neo4j 和 MinIO。不得指向生产或共享数据。单库串行，真实业务源只读。依赖不可用时先做静态、单元或独立工作，记录真实复跑条件。前端有改动先按锁文件准备依赖并跑受影响组件测试。

在仓库根目录用 Bash 执行。以下是起始套件，新增后端测试可采用 test_v14_b01_*.py，修改既有测试要将其加入数组。还须逐项执行上表中的场景并保留原有覆盖率门槛。

```bash
set -euo pipefail
(
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/integration/test_p0_02_acceptance.py app/tests/integration/test_p0_02_batch1_recheck.py app/tests/integration/test_p0_02_v13_real_milvus.py app/tests/integration/test_p0_02_v13_recovery.py)
  for x in app/tests/{integration,unit}/test_v14_b01*.py; do
    if [[ -f "$x" ]]; then suites+=("$x"); fi
  done
  (( ${#suites[@]} > 0 )) || { echo '没有匹配的测试，请按符号定位或补测试'; exit 2; }
  uv run pytest --collect-only -q "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

## 6. 交付、回退与交接

**交付物**　release-fixture.json、topk.csv、recovery.md → B02/C01/A01/B03。同步给 D10 提供 V31 的实际行为、源码定位及回归结果。

**回退验证**　恢复上次 verified 指针，保留异常 run，只清本轮带独立标记的集合。

在 Harness/changes/实际日期-v14-b01/ 下按仓库规范写入任务、设计、验证、回退与摘要，已有报告引用原位置及 SHA。证据应含样本指纹、角色、环境别名、命令、退出码、实际与预期、跳过原因及下游接收人。禁存明文凭据、个人信息及未脱敏业务正文。回复分别列出复用、改动、实测、阻塞与下一动作，区分能否交接、通过验收、允许启用。
