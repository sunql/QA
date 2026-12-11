# P0-06 测试与发布基线 — 设计（V1.0）

> 对应 `docs/1211/05_P0现状核查修订_V1.0.md` P0-06 行；修正估时 6–8 人日。
> 来源：`Harness/backlog.md` D 层三项欠账 + 方案 .03.01–.03.05。
> 通则：先复现核查，已完成事项关闭而非重建。

## 1. 目标

「核心测试集合」可定义、可稳定复现、CI 强制门禁；三项已知欠账（B-1 环境依赖 /
B-2 结构性错配 / B-3 残留）消除或有明确的归属处置。

## 2. 现状（已核查部分）

### 2.1 CI 现状（✅ 基础比方案假设的好）

- `.github/workflows/ci.yml`：frontend typecheck+coverage、backend unit 分片 ×4
  （独立 PG/runner、空分片防假绿守卫、分片总数与脚本一致性守卫）
- `.github/workflows/merge-gate.yml`：PR 事件跑失败集合对差并创建 required check
- **缺口 1**：merge-gate 仅 `pull_request` 事件触发，**main 直推无裁决**（admin 直推
  是已知通道，memory: branch-protection-gate-plan）
- **缺口 2**：CI 侧自有环境红（SECRET_KEY 无效 ⇒ 6 条 probe 红，memory）⇒ 「失败
  集合对差」的基线不干净

### 2.2 三项欠账现状（⚠️ 形态已演化，文件名与 11-19 归因时不同）

11-19 归因的 `test_knowledge_compiler_reconcile.py` / `test_ontology_reconcile_sync.py`
文件名已不存在（现存量：`test_knowledge_compiler_service.py` / `test_reconcile_kpi_counts.py`
等）。**B-2/B-3 的确切当前失败面必须在 .01 用「本地全量跑 + 分类」重新圈定**，
不能沿用 11-19 的文件名单。

## 2.3 T1 首轮已捞出的两个缺陷（2026-12-11，已修）

| # | 缺陷 | 性质 | 修法 |
|---|---|---|---|
| D1 | `PauseCode.IDENTITY_UNRESTORABLE`（0202 引入）**未同步进 `agent_orchestration_run.pause_code` 的 CHECK 约束**（0135 建）⇒ runner 写暂停态触发 CheckViolation ⇒ run 永远卡 RUNNING ⇒ 租约过期被新 worker 领起 ⇒ 再崩 ⇒ **无限重试循环** | **生产级缺陷**（潜伏在已上生产的 0202 里） | 迁移 **0204** 放宽约束（0202 已部署不能改）+ ORM 同步 + downgrade 先清该码行 |
| D2 | 编排集成测试的 run 用桩身份（`created_by="tester"` / 请求头 `acceptance-*`），库里无对应用户 ⇒ 身份不可还原 ⇒ runner 一开始就暂停 ⇒ 15 个用例红 | 测试夹具没跟上新语义（**生产语义正确**） | 新增 `app/tests/_orchestration_identity_support.ensureUser`：补真实 users 行，**且角色/部门必须一起补**——桩认证命中 DB 用户后 roles/departments 改由 DB 加载（请求头被丢弃）⇒ 只建用户会把 admin 降级（审计 API 403）、owner ACL 也判不过 |

**教训（进 T2 的执行体纪律）**：
1. **枚举值加进 Python enum 必须同步 DB CHECK 约束**——PG 约束是最后一道网，
   它替我们抓到了 D1；这类"ORM 加了枚举、迁移没加"的模式要在代码评审清单里固化。
2. **子 agent 死后可能留下孤儿后台进程**（本次留下一个跑了 55 分钟 CPU 的全量
   pytest，与后续测试抢同一个 TRUNCATE 库 ⇒ 假失败）。派发长跑任务时必须：
   ① 记录 PID；② 回收时先杀孤儿再重跑；③ 失败面普查不要与其它任务并发跑。

## 2.4 状态

> **⏸ 暂停点（2026-12-11 暂停）已恢复**：孤儿树迁移完成并提交（`bbc2546c`）：
> 9 个文件迁入 `app/tests/{unit,integration}/` + import 改为 `app.*` + 20 个陈旧夹具
> 逐条修复 + 丢弃 1 个已被主树覆盖的陈旧副本（test_chat_l4_agent.py）；
> 顺带修一个真非确定性缺陷（KpiMatchCache.warmUp 缺 ORDER BY ⇒ 匹配序漂）。
> **验证**：迁移文件 + 相关回归 117 passed；ruff 全清。
>
> ② **integration 普查**：恢复后重启 4 分片（输出 `/tmp/p006_i{0..3}.txt`，
>    分片清单 `/tmp/shard_i{0..3}.list`，4 个隔离库 `qa_metadata_test_p006s0..3`
>    已迁移到 0204，可直接复用）。
> ③ unit 普查**不做**（本地 4 小时不可行，见 failures.md §5-2）⇒ 靶心是 integration。
>
> **已完成的提交**：`0652b4df`（迁移 0204 修 D1）、`e2b63fd5`（修 D2 身份夹具）、
> `63db339a`（failures.md 台账）、`bbc2546c`（孤儿树迁移 + KPI 顺序确定性）。

- T1 首轮（编排簇）已完成并修复两个缺陷 ⇒ 见 §2.3
- 全量普查（backend 全套件）运行中 ⇒ 结果写入本目录 `failures.md`
- T2–T5 待普查清单成形后分派

## 3. 设计

### 3.1 任务分解（对应方案 .03.01–.03.05）

| # | 任务 | 内容 | 验收 |
|---|---|---|---|
| T1 | **全量失败面普查** | 本地跑全量 backend 套件，逐条失败归因到 B-1/B-2/B-3/新欠账，产出《失败面台账》（放本目录 `failures.md`）。用既有省事判据：先 `git diff HEAD --stat -- <失败文件+被测模块>` 判空 = 非本批引入 | 台账覆盖 100% 失败 |
| T2 | **Mock/真实模型分离**（.03.02） | 依赖 embedding/LLM 的测试分两档：`@pytest.mark.mock_model`（CI 可跑，夹具保证不打网络）与 `@pytest.mark.real_model`（本地/带服务环境跑，服务不在线时 **skip 且留 reason**——pytest.mark.skipif 探活，输出可见）。探活夹具统一放 `app/tests/_model_support.py` | CI 套件零网络依赖；skip 数量在报告可见 |
| T3 | **B-2 相对断言改造** | 对 T1 圈出的"假定空表"类用例：记基线行数比差值（改造前先 `SELECT count` 存基线），不是清库 | 目标用例在带种子库上绿 |
| T4 | **B-3 命名空间隔离**（.03.03） | Milvus 用例用独立 collection 前缀（测试命名空间），用例 setup 清**自己的**前缀而非全库；PG 侧同理确认 TRUNCATE 边界 | 两用例连跑互不污染 |
| T5 | **核心集合 + 强制门禁**（.03.04） | 圈定核心集合（见 §4 裁决项）；merge-gate 扩展：**main 直推也跑裁决**；CI 环境 red（SECRET_KEY probe 等）归档为"已知环境红"白名单并给失败对差降噪 | gate 对 main push 生效；白名单外的失败阻止合并 |
| T6 | **发布演练归档**（.03.05） | amd64 镜像与迁移演练已实跑三批（1210-perm01(+b/c) runbook 化）——**归档引用即可，不重做**：把三次 runbook 链接写进本目录 summary 的验收节 | 验收节含链接 |

### 3.2 明确不做

- 不重写 CI 分片框架（已有防假绿守卫足够）
- 不追求"全量套件零红"——环境性 red 走白名单 + skip-reason，**核心集合必须零红**
- 不动 `Harness/backlog.md` C 层（特性 follow-up）

## 4. 裁决项（用户定）

1. **核心集合构成**：建议 = backend unit 分片全集 + integration 的 ACL/导出/守卫套件 +
   frontend 全量。备选：再加 e2e。
2. **B-1 环境**：本地 embedding 服务（11434/507）是拉起来（运维动作）还是测试全改
   mock 档？建议：mock 分离为主，本地服务拉起为辅（真实模型档留给发版前验证）。
3. **main 直推门禁**：给 main push 也跑 merge-gate 裁决？还是保持"PR 必须、main
   直推只记录"？建议：跑裁决（admin 直推也应见红）。

## 5. 顺序与依赖

T1 → T3/T4（依赖 T1 圈定的清单）∥ T2（独立）→ T5（依赖 T1+T2）→ T6（随时）。
预计 6–8 人日不变（T1 实测约 1 天）。

## 6. 验收（对照方案）

- [ ] 失败面台账 100% 覆盖
- [ ] 核心集合连续三次 CI/本地一致（零红）
- [ ] 必需测试失败阻止合并（main push 也裁决）
- [ ] skip 均有原因且可见
- [ ] amd64/迁移演练归档引用（不重做）
