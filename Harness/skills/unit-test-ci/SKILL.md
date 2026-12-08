---
name: unit-test-ci
description: 覆盖率验证与 CI 门禁；含「AI 执行体只跑定向测试、禁止全量 unit 套件作门禁」的硬纪律
---

# 覆盖率验证技能

## ⛔ 硬纪律：AI 执行体只跑定向测试（先读这段）

**本仓库 `backend/app/tests/unit` 全量套件在本地/AI 执行体上会挂死**（实测 2026-12-08：
`pytest app/tests/unit -q` 阻塞在连 `localhost:51717`（vite 前端 dev server），
11 分钟不出结果；套件内有用例会去连前端 dev server）。

⇒ **禁止把全量 unit 套件当作门禁**。CI 侧另有分片机制（4 分片 + 40 分钟 job 超时，
见 `.github/workflows/ci.yml`），CI 能跑全量；**你（AI 执行体）不能**。

| 场景 | 命令 |
|---|---|
| ✅ 验证本次改动 | `cd backend && .venv/bin/python -m pytest app/tests/unit/test_<你的文件>.py -v` |
| ✅ 验证相关回归 | `cd backend && .venv/bin/python -m pytest app/tests/unit -k "<关键字>" -v` |
| ❌ 禁止 | `pytest app/tests/unit`（全量）、`pytest app/tests`（全量）、`pytest --cov=app`（全量+覆盖） |

**覆盖率怎么取**：不自己跑全量覆盖率。跑你改动相关的定向用例即可；
真实覆盖率门禁由 CI 分片给出（`merge-gate`）。

**禁止后台轮询等待循环**：不要写 `until pgrep ...; do sleep N; done` 这类等待脚本，
也不要为一次测试叠多个 watcher。测试前台跑 + 合理 timeout 即可。
（2026-12-08 实踩：为一个挂死的全量套件叠了 8 个轮询循环 ⇒ 任务列表出现 9 个
background task，全部空转。）

**跑测试前**：`pgrep -fl pytest` 查僵尸 pytest，有则杀掉再跑；**串行单进程**。

## 命令
```bash
# 后端（定向 + 覆盖率；--cov 只作用于本次用例集）
cd backend
.venv/bin/python -m pytest app/tests/unit/test_<你的文件>.py -v \
  --cov=app --cov-report=term-missing --cov-fail-under=80

# 前端
cd frontend
npm run test:coverage
```

## 门禁规则
- 覆盖率 < 80% -> CI 失败，阻断合并。
- 关注 `term-missing` 输出的未覆盖行，补测试或标注 `pragma: no cover`。

## 排除
- `app/tests/*`、`app/alembic/*` 不计入覆盖。
- 纯数据类、`if TYPE_CHECKING` 可排除。

## 新增代码要求
新功能 PR 必须附带测试，新增行覆盖率应接近 100%。

## 关联

- [测试规范](../../rules/测试规范.md) —— 真实 PG 强制要求、测试执行纪律
- [开发流程规范](../../rules/开发流程规范.md) —— 10 阶段工作流与 CI 判据
