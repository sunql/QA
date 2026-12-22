# B03-PG ｜ PostgreSQL 公共测试夹具按实际状态清理
V1.4 · P0 · 可单独派给 Codex · 建议分支 perf/v14-b03-pg-reset

> 在 sunql/QA 最新主干核对下列路径，按 P1–P6 执行，先 RED 再 GREEN。只改测试夹具、相关守卫和本包归档。交付可关闭的试验实现及真实等价证据，禁止改业务事务、生产库或迁移。若不能证明隔离，保持全清并交付原因，不得以跳过测试达成性能目标。

## P1　冻结基线

读适用的 AGENTS.md、CLAUDE.md、Harness/agents/owner.md、Harness/rules/测试规范.md 及开发流程。核实 HEAD、在审改动与以下 [926c6a24 代码](https://github.com/sunql/QA/blob/926c6a24d03bd66b2b5b25bed743a4e717426d10/backend/app/tests/_pg_support.py#L134)。从仓库根目录执行。

```bash
git rev-parse HEAD
git grep -nE '_truncateAll|pgApiClient|assertTestDatabase|warmAgentCaches|RESTART IDENTITY' -- backend/app/tests
git grep -nE 'pg.truncate|QA_OPS_LOG' -- backend/app backend/ci_phase_times.py
```

- 当前 _pg_support.py 的 _truncateAll 在 engine.begin 内枚举 public 中除 alembic_version 外所有表，执行 TRUNCATE … RESTART IDENTITY CASCADE。pgApiClient 和 tests/conftest.py 的 pg_client 都调用此入口。integration/conftest.py 的 client、dbSession、warmAgentCaches 依赖清理后的初始化顺序。保留函数签名、引擎销毁、全局工厂恢复及种子行为。
- 先在隔离的本机专用测试库记录表数、真实非空表、序列、外键关联、TRUNCATE 触发器、锁等待及种子成本。复用 resolveTestDatabaseUrl 和 assertTestDatabase 的库名、主机双校验，连接后核实实际库名。误配直接拒绝，全清也不得执行。仅由现有测试初始化走 Alembic。不可使用生产连接、SQLite、固定 151 表清单或 ORM 写入名单。
- 新增 backend/app/tests/integration/test_b03_pg_reset.py。先用真实 PG 和 API 证明旧路径对大量空表也执行 TRUNCATE；记录旧实现的隔离契约。新增模式的测试必须先因缺失能力失败，不能让旧实现无条件全清也通过性能断言。

## P2　分离策略，保留参照

新增测试专用模块 backend/app/tests/_pg_reset.py，_truncateAll 保留外层 timedOperation("postgres","pg.truncate",…) 计时，覆盖探测、锁、清理和回退总耗时。测试进程读取建议变量 QA_TEST_PG_RESET，full 为默认，shadow 计算方案后仍执行 full，selective 为受控试验。未知值明确告警并选 full。full 沿用原表范围、事务和 RESTART IDENTITY CASCADE。不把模式写入生产配置。

- 首次初始化、迁移/DDL、后台写入无法收敛、跨进程或同库并发未隔离时执行 full 或拒绝运行。并发写者仍在运行时先中止并定位，不让全清误伤另一任务。每个 worker、服务栈使用独占测试库。
- 同库首次、变更识别和候选判断以实际 catalog 为准，不依赖 Python 进程内的“上一次用例”。不能只靠 ORM 监听、pg_stat_user_tables、reltuples 或用例标记判断空表。连接池、原生 SQL、独立事务、服务自提交均可能绕过。

## P3　实现首选方案

1. 在一个短事务中稳定排序获取表、OID、拥有序列、外键与特殊对象。锁定与探测使用同一连接。使用 schema 限定、数据库方言引用标识符。确认独占测试环境，以确定顺序一次对候选范围加能阻止并发写入的表锁，设置局部有限锁等待，锁后核对目录变化。常规表锁无法拦截独立 nextval 或新建表，故仍须阻止并发迁移、后台写入。锁超时先回滚，禁止带着失效事务继续。
2. 合并生成只读 EXISTS 探测，按合理规模拆成少数往返。每表只需判断有无首行，不做全量计数，也不逐表往返。RLS、权限不全、分区继承、跨 schema 级联、特殊触发器、未识别对象等无法证明等价时走安全路径。不得扩大清理边界或隐藏错误。
3. 取非空表并集，再加入拥有已推进序列的空表。用 pg_depend 识别 serial 与 identity 的归属，核对 seqstart、last_value、is_called。nextval 后回滚、删光行或 setval 后空表仍可能需要重置。无法识别时保守加入所属表或退回 full。无归属序列保持与原实现一致，不统一 setval(1)。
4. 对外键引用取反向闭包，处理多级、循环、自引用及实际 CASCADE 扩张。禁止触及 alembic_version 或非预期 schema。若原全清本身也会破坏保护对象，则终止并报告。普通表一次合并 TRUNCATE … RESTART IDENTITY CASCADE，空集合不发无效 SQL。计入实际扩张表数。
5. 对可恢复的探测异常先完整回滚，再在新事务核验安全条件并按原入口 full 一次，记录原因。清理执行失败、权限问题、锁冲突和取消不得吞错或无限重试。禁止关闭约束、触发器、种子和提交。探测/锁成本抵消收益时保留 full，给出瓶颈数据。
6. 独立采集策略、探测耗时、锁等待、直接表数、闭包表数、序列补入数、回退原因及总时间。复用现有统计格式或单独写脱敏诊断文件。新增子计时不得与外层 pg.truncate 重复相加。

## P4　必须通过的回归

| ID | 准备与故障注入 | 断言 |
|---|---|---|
| PG01 | 非白名单主机、错误库名、缺连接、错误模式 | 前三种零清理，错误模式在安全测试库回退 full |
| PG02 | API 创建并提交、另一连接原生 SQL 提交，下一用例读取 | 两侧均无残留，两个 fixture 入口结果一致，版本表不变 |
| PG03 | nextval 后回滚、插入再删除、非 1 起始值、identity、serial、无归属序列 | 对照 full 后下一值相同，不能只检查空表 |
| PG04 | 父子、循环、自引用、空子表有序列、保留字表名 | 外键生效，闭包正确，无额外清理 |
| PG05 | DDL 新表、表重建、特殊触发器、探测异常 | 重新识别或回退，验证回退确实发生；授权错误不得放行 |
| PG06 | 故意占锁、异步后台任务、取消异常 | 有界失败，无半清理、无遗留事务，不影响独立库 |
| PG07 | 同组正序、逆序、固定种子乱序重复，包含旧迁移、Wiki、权限和模型缓存样例 | 逐节点结果、种子快照、权限、审计及下一主键与 full 一致 |
| PG08 | 全空、稀疏写入、接近全量写入 | 稀疏样本实际受清理表数下降，返回真实成本；全量场景不丢表 |

## P5　执行与交付

```bash
set -euo pipefail
cd backend
: "${TEST_DATABASE_URL:?必须指向本机独占测试库}"
uv run python -c 'from app.tests._pg_support import resolveTestDatabaseUrl; resolveTestDatabaseUrl()'
for mode in full shadow selective; do
  QA_TEST_PG_RESET="$mode" uv run pytest -q -p no:randomly \
    app/tests/integration/test_b03_pg_reset.py \
    app/tests/integration/test_wiki_batch_delete_api.py --durations=30
done
uv run ruff check app/tests/_pg_support.py app/tests/_pg_reset.py app/tests/integration/test_b03_pg_reset.py
```

模式切换测试使用显式环境隔离，避免覆盖整套运行的模式。上述是新增文件完成后的起跑集，另按仓库规范执行相关迁移、权限和测试库保护套件、覆盖率≥80%及 03 的四分片对照。缺真实库时交付守卫和待验清单，不可写 PASS。

## P6　退出和回退

在 Harness/changes/<日期>-v14-b03-pg/ 提交 summary、design、tasks、verification、rollback、runs.csv 和 reset-matrix.csv，列出回退原因分布、全量及选择性实际耗时、最慢片与失败集。仅当隔离零差异、三轮累计执行器中位耗时下降≥15%、最慢片中位不退化才建议切换。若有效性不足，保留 full，避免常态增加探测开销。回退时设 QA_TEST_PG_RESET=full，重启测试进程，在已核验的独占测试库完成原清理及 PG02、03、07 复跑。不得以删库代替。
