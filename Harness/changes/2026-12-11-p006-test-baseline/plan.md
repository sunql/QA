# P0-06 测试与发布基线 — 实施计划

> 裁决已定（2026-12-11）：核心集合 = backend unit 分片全集 + ACL/导出/守卫集成套件 +
> frontend 全量；B-1 = mock 分离为主（real_model 探活 skip 留 reason）；main 直推也过
> 门禁裁决。设计见同目录 design.md。

## 全局约束

- 全量跑套件用 `TEST_DATABASE_URL=postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test
  TEST_NEO4J_URI=bolt://localhost:7688`（本地 5433，非 5434）
- **执行体纪律**（memory: unit-suite-not-a-gate）：全量普查跑一次归因可以，实现任务只跑定向
- 失败归因判据：`git diff HEAD --stat -- <失败文件+被测模块>` 为空 ⇒ 非本批引入
- 别用共享 stash 栈做基线对照（memory: ontology-knowledge-nl2sql）
- ruff 只查改动文件；conventional commit；不加 attribution

## Task 1（T1）：全量失败面普查 → failures.md

**产出**：`Harness/changes/2026-12-11-p006-test-baseline/failures.md`
**方法**：
1. 本地跑 backend 全量（unit+integration），收集全部失败/ERROR
2. 每条失败归因四类：B-1（模型服务不在线）/ B-2（假定空表 vs seed）/ B-3（残留）/
   环境红（SECRET_KEY 等 CI 侧已知）/ 新欠账（归因不出既有类）
3. 每条记录：测试名、失败现象（截断）、归因、涉及文件、建议处置（改相对断言 / mock 档 /
   skip-reason / 命名空间隔离 / 白名单）
4. frontend 侧跑一次全量确认为零红基线（当前已知绿）

**验收**：台账覆盖 100% 失败条目；B-2/B-3 的确切文件清单成形（供 T3/T4/T5 用例）。

## Task 2（T2）：Mock/真实模型分离

依赖 T1 的清单。产出：
- `app/tests/_model_support.py`：探活夹具（embedding/LLM 端点探活）+ `real_model` marker
- pyproject 注册 marker；依赖模型的用例改造为 mock 档（夹具保证不打网络）或 real_model 档（探活 skip 留 reason）
- CI 侧确认零网络依赖

## Task 3（T3）：B-2 相对断言改造

依赖 T1 清单。"假定空表"类用例改基线行数比差值；不是清库。

## Task 4（T4）：B-3 命名空间隔离

依赖 T1 清单。Milvus 用例独立 collection 前缀 + setup 清自己前缀；PG 侧确认 TRUNCATE 边界。

## Task 5（T5）：核心集合 + main 直推门禁

依赖 T1+T2。产出：
- 核心集合定义落进 merge-gate workflow（backend unit 分片 + ACL/导出/守卫集成套件 +
  frontend 全量）
- merge-gate 扩展 main push 触发（`push` 事件 + main 分支过滤）
- CI 环境红白名单（SECRET_KEY probe 等）进失败对差降噪

## Task 6（T6）：发布演练归档

三次发版 runbook 链接写进本目录 summary 验收节（不重做演练）。

## 执行顺序

T1（单独派发，1 天）→ T2 ∥ T3 ∥ T4（依 T1 清单分派）→ T5 → T6。
