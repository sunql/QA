# D04 · P1-07 模型路由与用量对账

QA-System ｜ Harness V1.3 ｜ 本体与模型权限 ｜ W1–3 ｜ 专项补齐

## 1. 交给 Codex 的执行指令

在 sunql/QA 执行本文件。先读当前目录适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、相关规则与同主题 changes。对照[审查版本](https://github.com/sunql/QA/commit/9f2ae68777035e1b91d0b67541c72b126469b0c6)和本地 HEAD，优先使用仓库真实路径。遇到同功能未合并 PR 先核差异，继续独立项，不复制分支或覆盖他人修改。逐项登记“已有证据 / 仅补测 / 需修改 / 外部待验”。已有等价实现与充分证据直接复用，缺证先跑原测试，确认缺陷后先写失败测试再最小修改、复跑和归档。执行到可交接，不止输出方案。

只在隔离工作区和测试环境执行。确认应用、迁移及夹具指向独立可销毁 PG，隔离 MinIO 前缀、Milvus 集合、Neo4j 与缓存；业务源只读。不得清共享库、部署生产、外发业务内容或代签。依赖缺失继续独立测试，记录待验原因与复跑条件。迁移如确有需要先核实际 head 并协调编号。

**复用边界**　保留能力类型、Chat 受控路由、同类降级及0214向量身份绑定。

**依赖与分工**　A02 负责 Chat 编排，D04 提供公共路由与计量能力，B01 负责重建。

## 2. 源码与现有测试定位

- [backend/app/services/model_router_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/model_router_service.py)
- [backend/app/services/llm_retry_policy.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/llm_retry_policy.py)
- [backend/app/services/embedding_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/embedding_service.py)
- [backend/app/services/chat_service.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/services/chat_service.py)
- [backend/app/api/v1/model_config.py](https://github.com/sunql/QA/blob/9f2ae68777035e1b91d0b67541c72b126469b0c6/backend/app/api/v1/model_config.py)

从仓库根目录执行。路径改名时按符号定位并更新记录。

```bash
git status --short
git rev-parse HEAD
git grep -nE 'LLM_CONTROLLED_DATA_ALLOWED_MODELS|capability_type|TokenUsageService|embedding_dimension' -- backend/app frontend/src backend/scripts .github
git ls-files Harness/changes | grep -Ei 'P1-07|P107'
```

## 3. 本轮执行清单

- [ ] **D04.01**　列文档、Wiki、L4、研究、报表、OCR及重排实际调用路径，标注能力、主体、数据级别和供应商。无客户端只登记缺失，不虚报接入。

- [ ] **D04.02**　在原路由强制许可交集，指定模型、旧亲和及降级都重新判定。受控数据空名单拒绝外部调用，模拟供应商计数必须为0。

- [ ] **D04.03**　核配额并发占用与释放，超时、取消、429、无候选和异常均要结束计量；统一 SDK 与应用重试总预算，避免叠乘。

- [ ] **D04.04**　按 executionId 对照实际请求及 TokenUsageService，Wiki 和向量既有账本防重复。模型或维度切换交 B01 走新索引；逐入口测试开关关闭。

## 4. 验收矩阵

原编号用于回归，V13 项补本轮验收。将每项绑定到自动化节点或可重放的场景步骤。已有结果注明版本及复用依据。

| 编号 | 输入与验收要求 | 期望或核对方法 | 动作 |
|---|---|---|---|
| P1-07.X01 | 同一请求命中旧亲和模型但授权已撤 | 排除旧模型，无许可时受控拒绝 | 复验 |
| P1-07.X02 | 超预算且最便宜模型禁止外发 | 软预算仅在合规集合降级，硬配额耗尽不调用 | 复验 |
| P1-07.X03 | 超时、限流、永久错误各一次 | 仅瞬时错误有限重试，记录实际调用次数 | 复验 |
| P1-07.X04 | 并发争用最后配额后取消 | 不超发，释放占用并保持用量一致 | 复验 |
| P1-07.X05 | 同维不同模型和不同维度各换一次 | 旧索引不混入新空间，候选失败可恢复 | 复验 |
| P1-07.X06 | 流式已出首段再失败 | 不重复输出，不重复计费 | 复验 |
| P1-07.X07 | 重排和视觉均未配置 | 明确能力不可用，不偷偷调用外部模型 | 复验 |
| P1-07.X08 | 失败一次后成功再重放记录 | 实际尝试可追踪，账单不重计，日志无敏感正文 | 复验 |
| P1-07.V13-01 | 未授权外部请求0次，同能力降级，重试有界 | 记录输入、期望及实测差异 | 本轮取证 |
| P1-07.V13-02 | 断流与失败有记录，计费成功调用无漏记或双计 | 记录输入、期望及实测差异 | 本轮取证 |

## 5. 起始验证与新增测试

先核环境隔离和依赖，再从仓库根目录用 Bash 执行。前端如涉及改动，先按仓库锁文件准备依赖。

```bash
set -e
(
  set -e
  cd backend
  uv sync --frozen --extra dev
  suites=(app/tests/unit/test_model_router.py app/tests/unit/test_embedding_service.py app/tests/unit/test_llm_retry_policy.py)
  uv run pytest -q --collect-only "${suites[@]}"
  uv run pytest -vv -p no:randomly "${suites[@]}"
)
git diff --check
```

起始套件只用于基线。把新增用例加入对应测试目录及执行清单，再跑矩阵、故障注入与回退，记录完整命令、退出码、通过/失败/跳过及覆盖率。保留原有 80% 门槛。无用例、仅收集、替身及缺环境不能代替真实联验。对已有失败用干净基线同环境复现并单列。

## 6. 交付、回退及退出条件

**专项交付**　route-policy.csv、usage-diff.csv、reject-tests.md → A02/B01/D07

**回退演练**　停用未验证入口或切回许可内模型，不放宽名单。

在 Harness/changes/<日期>-v13-d04-p1-07/ 归档 baseline.md、design.md、tasks.md、verification.md、rollback.md、summary.md 及上述专项文件。记录实际 SHA、环境别名、数据版本、责任边界、脱敏证据位置及各项结论。未执行不生成冒充实测的空报表。向接收包交付可复跑记录，不能用未合并代码认定主干完成。

最终回复逐项说明复用、修改、实测和剩余阻塞，分别判定能否交接、能否验收、是否可启用。未获批准不切换生产流量。
