# QA-System 集成测试耗时与 Milvus 稳定性优化方案

B03 · P0-06 专项补充任务书 V1.0 ｜ 2026-12-17 ｜ 对应 Harness V1.3 ｜ [审查版本 993e7718](https://github.com/sunql/QA/commit/993e77184aff313b7794e03006c0d075255fa229)

**决策建议**　先提交一个仅增加耗时采集的 PR。保留四分片、当前限额、测试覆盖和执行顺序。用同一版本三轮实测找出耗时最大的环节，再按收益选择优化项。暂不提高 Milvus 配额、延长超时、固定挪走五个文件或删除生产 flush。

## 1. 目前能确定什么

| 运行 | shard 0 | shard 1 | shard 2 | shard 3 | 判断 |
|---|---:|---:|---:|---:|---|
| [#720](https://github.com/sunql/QA/actions/runs/49927785007) | 61:06 | 40:29 | 43:49 | 43:55 | pytest 共耗约189.35个执行器分钟，均值47:20，最慢分片高于均值29.1% |
| [#727](https://github.com/sunql/QA/actions/runs/49930042354) | 48:02 | 41:50 | 核查时未结束 | 36:28 | 归属和数量随版本变化，不能认定0号始终最慢 |

同一批工作量下，四分片理想均衡也需要约47分钟。若希望压到30分钟，按 #720 估算，四分片总耗时至少要减少约37%，且还要解决负载偏斜。先以相对改善验收，再根据新基线决定是否追求30分钟。

[CI 配置](https://github.com/sunql/QA/blob/993e7718/.github/workflows/ci.yml#L334-L383) 已将集合级 flush 配额配置为5 QPS。[#727 分片0日志](https://github.com/sunql/QA/actions/runs/49930042354/job/153891078768) 中第二次 flush 实测0.50秒。0.1 QPS 出现在配置注释。探针只反映启动时特定集合的表现，不能排除测试期间的限流、持久化等待或集合重复加载。

| 需复核的文件 | 已核对的主要路径 | 首先统计 |
|---|---|---|
| test_backfill_v2.py | insertDocumentChunksV2 被替身替换 | PG 装载、回填循环、夹具耗时 |
| test_backfill_expected_from_pg.py | dbSession.flush 属于 SQLAlchemy | PG 查询和事务 |
| test_milvus_document_fields.py | 真实调用文档向量写入、重复写和删除 | insert/upsert/delete/flush/load 分项及清理 |
| test_citation_version_anchor.py | 主要检索路径用替身 | 应用启动、引用定位与数据库准备 |
| test_graph_relations_integration.py | PostgreSQL 和 Neo4j | 建图、清理及驱动连接 |

每次运行以实际文件清单为准。CI 按排序后下标 mod 4 分片，文件增删可能使后续文件换组。五个文件只列为排查对象。HNSW 的 ef 与 limit 关系属检索参数校验，单独跟踪，不计入 flush 限流。

## 2. 可直接交给 Codex 的指令

在 sunql/QA 执行 B03 性能专项。先读取适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md 和测试规范。核对 [PR #231](https://github.com/sunql/QA/pull/231) 与当前 HEAD，复用已有三轮脚本、超时守卫、向量同步断言及恢复取证。未合并时避免覆盖其改动。先完成 T01–T03 和 T06 的测试框架，交付可运行的采集与归因 PR。T04 按实测选项，T05 先离线模拟，正式切换单独评审。

沿用专用测试 PG、Milvus 隔离库、Neo4j 测试实例及隔离对象前缀。不得连接生产做实验，不改变业务发布条件，不删除、跳过或调低失败断言。每项先记录基线，失败测试复现后再改。缺远程执行权限时交可复跑命令和未验清单，不将本地模拟算作 CI 验收。

### T01　保留原分片并采集逐项耗时

- [ ] 在 [ci.yml 集成测试步骤](https://github.com/sunql/QA/blob/993e7718/.github/workflows/ci.yml#L452-L477) 生成清单并检查非空后，保存实际文件名、SHA、run、attempt、分片编号和服务版本。增加 pytest 阶段计时与慢项摘要。不得更改分片索引校验、空参数拦截、退出码和完成标记。
- [ ] 在 backend 下新增独立 pytest 插件 ci_phase_times.py，仅在性能采集开启时通过 -p 加载。建议使用以下最小实现作为起点。只记录仓库相对路径与不含参数的测试名，不输出测试参数、原文、SQL、模型输入或连接信息。

```python
import hashlib
import json
import os
import time
from pathlib import Path

def pytest_runtest_logreport(report):
    target = os.environ.get("QA_PHASE_LOG")
    if not target:
        return
    node = report.nodeid.split("[", 1)[0]
    row = {
        "file": node.split("::", 1)[0],
        "test": node,
        "case": hashlib.sha256(report.nodeid.encode()).hexdigest()[:20],
        "phase": report.when,
        "outcome": report.outcome,
        "seconds": round(report.duration, 6),
        "timestamp": time.time(),
    }
    with Path(target).open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(row, ensure_ascii=False) + "\n")
```

- [ ] 以下为 backend 工作目录下的替换片段。保留原命令的 shell 数组和状态传递。先检查仓库 test_ci_integration_step.py 对命令的匹配，必要时改为断言等价行为，不能删除保护测试。

```bash
perf_dir="${RUNNER_TEMP:?}/qa-perf/${GITHUB_SHA:?}/${GITHUB_RUN_ID:?}/${GITHUB_RUN_ATTEMPT:?}/${shard_index}"
mkdir -p "$perf_dir" || fail_shard "cannot create timing directory"
printf '%s\n' "${shard_tests[@]}" > "$perf_dir/files.txt" || fail_shard "cannot save manifest"
export QA_PHASE_LOG="$perf_dir/phases.jsonl"
export PYTHONPATH="$PWD${PYTHONPATH:+:$PYTHONPATH}"
status=0
uv run pytest "${shard_tests[@]}" -q -p no:randomly -p ci_phase_times \
  --durations=50 --durations-min=1 || status=$?
echo "INTEGRATION_SHARD_DONE shard=$shard_index status=$status"
exit "$status"
```

- [ ] 在单独的 always() 步骤上传 runner.temp/qa-perf，使用 run、attempt、shard 唯一命名，建议保留14天。路径与上面输出一致。超时或取消导致标记缺失时，部分数据只用于定位，不能参与通过率或完整三轮比较。默认单进程执行，若后续引入 xdist 则各进程独立文件，防止重复计数。
- [ ] 增加 scripts/ci/summarize_integration.py，输入三次运行的产物目录，输出 file-times.csv、slow-tests.csv、shards.csv 和 findings.md。按轮、分片、文件聚合 setup/call/teardown，输出总和、次数、P50、P95、最大耗时、跳过及失败。分开报告服务启动、依赖安装、pytest 收集和未归因时间。不要把某个首次触发 session fixture 的测试永久当成慢文件。

### T02　同时记录外部依赖耗时

| 采集点 | 实现要求 | 直接回答的问题 |
|---|---|---|
| [Milvus 文档操作](https://github.com/sunql/QA/blob/993e7718/backend/app/infrastructure/milvus_document_search.py) | 测试进程内包装实际 SDK 方法，跟踪 insert、upsert、delete、flush、load、search、建删集合。保留原返回值、参数、timeout 和异常，finally 计时，结束解除包装 | 等待发生在写入、封存、加载还是清理？ |
| [Milvus 本体操作](https://github.com/sunql/QA/blob/993e7718/backend/app/infrastructure/milvus_client.py) | 区分类、属性、指标及文档集合。每轮保留现有探针结果，记录实际限流日志、RPC 重试与超时类型 | 是否真实触发限流？是哪个集合？ |
| [PG 与 Neo4j 夹具](https://github.com/sunql/QA/blob/993e7718/backend/app/tests/integration/conftest.py) | 对清表、种子、应用装配、图清理和建图分段计时。区分 session.flush 与 Collection.flush | 慢在测试准备、业务调用还是销毁？ |

输出 operations.jsonl。字段包括 run、attempt、shard、case、phase、service、operation、collection_alias、elapsed_ms、outcome、error_class。使用单调时钟，不记录原始向量和业务值。测试线程可按节点关联，异步后台任务无法可靠归因时列为 unassigned。SDK 内部重试无法观测时写 unknown，不将一次客户端调用当成一次 RPC。仅采信实际运行期日志，排除配置回显及脚本注释。

### T03　按证据选择优化项

- [ ] 先在同一 SHA 上执行三轮全分片，取各轮最大 pytest 时长的中位数作为基准。每轮计算偏斜率 = 最慢分片 / 四分片均值 − 1。比较总执行器时间和墙钟时间。计时采集自身开销用同一版本开关对照。
- [ ] 对五个指定文件及实测前十慢文件分别做单文件和原分片顺序复跑。相同数据、相同服务版本、干净测试命名空间。若单跑快、合跑慢，检查共享状态、后台任务和锁等待。
- [ ] 输出最慢三个环节、证据链接、可节约秒数及置信边界。外部调用时长属于阶段耗时的一部分，禁止把两者累加。并发操作用时间区间并集估算等待上界。若数据不足，列明待补点，不盲调参数。

| 观测结果 | 优先动作 |
|---|---|
| 实际 rate limit exceeded 与同集合慢 flush 同时出现 | 核容器配置、配额层级与请求时间线，先合并可安全合并的测试数据操作 |
| 无限流但 flush 或 load 很慢 | 查持久化、段数、索引就绪、服务资源与重复 load，分别测耗时 |
| setup/teardown 为主 | 优先处理重复清表、种子及应用装配，检查测试之间是否互相污染 |
| 调用总量稳定且耗时偏斜连续三轮超过15% | 进入 T05 历史加权分片模拟 |
| 各分片都慢且接近均衡 | 优先降低总工作量，再评估增加并发与执行器成本 |

### T04　公共夹具与真实 Milvus 优化

1. 仅复用已证实只读且无副作用的初始化结果。保留每例用户、权限、事务、向量与图数据隔离。多连接、后台提交、跨进程和迁移场景继续使用完整清理流程。不得全局用单事务回滚替代清库。
2. 需要验证持久化、真实搜索、换版、删除、重启恢复或一致性的测试保留真实操作。其他测试先检查现有替身，移除仅为准备测试数据而重复执行的可合并操作。不能跨断言、授权、版本或用例边界延迟 flush。
3. 若确需改写生产向量写入，另提独立 PR。以单次索引运行为边界，分别核对已写入、可检索、允许发布三个状态。保留调用方兼容和原超时策略。没有真实 topK、片段归属、候选不可见、失败重试及回退证据时，不变更发布逻辑。
4. 查询参数 ef 小于 limit 的问题另按检索参数回归处理，不通过更改 flush 或测试超时掩盖。

### T05　历史耗时加权分片，先模拟后切换

仅当 T03 证明持续偏斜时执行。取最近三次可比成功运行的逐文件中位耗时，按耗时降序，将下一个文件分给当前总权重最低的分片。相同权重按路径和分片号稳定排序。没有历史的新文件按同类中位数估计，并列入下一轮校正。分片内部保持原始文件顺序。

- [ ] 先验证 Milvus 测试库独立创建、Neo4j 残留节点清理、共享种子和随机顺序。建立可单跑与换序的回归用例。有依赖的文件暂时成组，不能只靠固定顺序掩盖缺陷。
- [ ] 将权重快照版本化。四个 job 使用同一清单。验证并集等于实际文件全集、两两无交集、每片非空、核心节点无损。清单失效时全局统一回退原算法，禁止单片自行切换。
- [ ] 原分片继续承担发布检查。新算法先在独立诊断任务跑相同 SHA，比较失败集合和耗时。通过后单独审核 CI 改动，不降低覆盖门槛或缩减集成测试范围。

## 3. 验收、排期与回退

| 窗口 | 主责 | 交付 |
|---|---|---|
| 第1工作日 | B03 测试发布 | 阶段采集、依赖计时、清单、产物上传与保护测试 |
| 第2工作日 | B03 联合 B01、D03 | 三轮数据和慢项归因，明确是否存在真实限流 |
| 第3–4工作日 | 各高耗时模块负责人 | 单因素优化及前后对照，需要时模拟分片 |
| 第5工作日起 | B03、D07 | 冻结候选、同版三轮、独立差异检查和回退演练 |

以上按执行器可用估算。诊断三轮只服务于定位，正式 G1 三轮须等待最终候选冻结，不能跨 SHA 拼接。

**T06 验收清单**

- [ ] 性能报告可从原始产物重建。覆盖成功、失败、跳过、setup 失败和取消。验证非零退出码及完成标记语义不变。
- [ ] 业务测试总集、核心检查、80%覆盖门槛、真实外部服务验证及独立差异检查不缩水。新增脚本测试至少覆盖空清单、重复文件、缺片、旧权重、新文件与取消。
- [ ] 建议采集开销不超过3%。若只调整分片，目标偏斜率≤15%、最慢分片中位耗时降低≥10%。若优化公共夹具，目标总执行器时间下降≥15%，最慢分片不退化。先用新基线复核目标，不以30分钟作为本轮硬门槛。
- [ ] 将结果归档到 Harness/changes/<日期>-v13-b03-ci-performance/。列出 SHA、run 链接、文件分配、慢项排行榜、正反例、三轮对照、未测项目与决定。失败集合需独立核对，工作流成功不代替子作业结论。
- [ ] 性能或正确性回退时，先全局切回原排序取模，再逐项回退夹具或批处理改动。诊断插件可独立卸载。保留失败记录，复验原路径与实际授权、版本边界。

## 4. 范围与资料

[原 B03 所在的 V1.3 任务包](https://chatgpt.com/library?file_id=libfile_08a4ff9081b08191928f17343572deee&account_id=72692582-0326-4191-96af-15d775030972) · [Milvus flush 说明](https://milvus.io/api-reference/pymilvus/v3.0.x/ORM/Collection/flush.md)

本文是实施任务书。CI 使用的 Milvus 镜像版本按仓库工作流核对，文档链接仅说明频繁封存的原理。示例代码需在项目环境集成验证。本次未修改仓库、生产配置或测试判定。
