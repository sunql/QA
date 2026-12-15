# ONT-02 交付报告

> 分支 `feat/ont-02-object-workbench`（基点 `6bbbcb82`）· 工作区 `.worktrees/b2-ont02/`

## 状态

**DONE_WITH_CONCERNS** —— T01–T04、T06–T08 完成，T05 部分满足；5 项未完成/阻塞已登记（见 `summary.md` §4）。
⚠️ 归档由主控补齐：实现代理在写归档阶段被 API 限流中断，`component-map.md` / `summary.md` / 本报告
由主控依据代理已提交的 `tasks.md` / `verification.md` / `design.md` 与实测复跑补齐（内容未新增结论）。

## 提交

| 提交 | 内容 |
|---|---|
| `6aba1723` | feat(ont02): 对象工作台后端 —— 上下文装配 + 字段乐观并发写入 |
| `e21bb8c7` | feat(ont02): 对象工作台前端 —— 详情布局 / 字段侧栏 / 建模向导 / 冲突保留 |
| （本提交） | docs(ont02): 归档补齐 —— component-map + summary + report |

## 实测（主控复跑，非代理转述）

| 命令 | 结果 |
|---|---|
| `backend/.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_object_workbench_service.py` | **18 passed** in 9.76s |
| `backend/.venv/bin/python -m pytest -q -p no:randomly app/tests/integration/test_ont_02_acceptance.py` | **22 passed** in 21.91s |
| `frontend: npx vitest run src/pages/__tests__/ont_02.test.tsx src/pages/__tests__/ont_02_wizard.test.tsx src/tests/objectScope.test.ts src/tests/objectWorkbenchApi.test.ts` | **4 files / 33 tests passed** in 5.41s |
| `frontend: npx tsc --noEmit` | 无输出（通过） |

环境：专用库 `qa_metadata_test_ont02`（5433，alembic head `0213`）、`TEST_NEO4J_URI=bolt://localhost:7688`（测试实例）。

## 顾虑

1. **未做前端全量回归**：只跑了本包 4 个前端测试文件 + 旧目录页 17 条（代理记录）。
   全量前端套件（310 文件）**未在本地跑**（同机还有包在并行、且全量数字不作验收依据）⇒ 由 CI 裁决。
2. **未做后端回归**：只跑了本包两个文件；受影响的 `test_governance_write_route_auth.py`
   已被改动（+15 行），**需要在 CI 上验证**该文件仍绿。
3. `test_object_workbench_service.py` 有 14 条 `PytestWarning`（`@pytest.mark.asyncio` 标在非 async 函数上）
   ⇒ 不影响结果，但属于噪声，建议后续清理。
4. **T05 的治理动作口径**依赖 T05 决策（OQ-1/OQ-2）；若决策变更，本包写入口权限判定需跟着调整
   （改动面集中在 `object_workbench_access.py` + 路由守卫）。
