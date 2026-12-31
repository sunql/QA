# Q4-C02 · rollback

## 1　本包改了什么（回退面）

| 类别 | 内容 | 回退办法 |
|---|---|---|
| **样板作用域** | `navSampleScope.ts`：新增批次登记表 + 启用清单 | **按路由撤销启用清单**（任务书 §5）—— 从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除批次 id 即可，**不需要回滚代码** |
| **表单** | `BusinessObjectFormModal.tsx`：双列/单列 + `isDirty` 取消保护 | `git revert` 该文件改动 |
| **工作台** | `ObjectWorkbenchPage.tsx`（按视角分区 + 技术入口）、`ObjectWorkbenchIntro.tsx`（`canModel`） | `git revert` 两个文件 |
| **列表页** | `BusinessObjectPage.tsx`（+34/-，随工作台同口径） | `git revert` |
| **既有测试** | `ont_02.test.tsx`（2 用例 ⇒ 技术视角） | 与组件改动**同批回退**（否则测试与实现口径不一致） |
| **新增测试** | `objectWorkbenchLabels.test.tsx`（技术视角 + 身份切换用例） | `git revert` |
| **5433 / 共享栈** | **零写入**、**未重建前端镜像** | 无需回退；共享栈仍是旧 bundle，源码改动未生效 |

## 2　回退步骤（按任务书 §5「按路由撤销启用清单，保留旧壳和原验证逻辑」）

1. **样式层**（最小回退）：从 `NAV_SAMPLE_SCOPE_ENABLED_BATCHES` 移除 `v32-object-workbench`
   ⇒ `/object-workbench` 立即回到旧壳；`v31-business-objects` 若也要撤则一并移除
2. **行为层**（需要回滚代码时）：`git revert d11ccc25` ⇒ 三块改动与配套测试**同批回退**
   （组件与测试口径必须一致，否则测试会挂）
3. **共享栈**：本包**未重建前端镜像** ⇒ 源码改动未进 bundle ⇒ 无需重建/回滚镜像；
   若已重建则按 `docker compose` 常规 recreate 流程切回上一个前端镜像 tag

## 3　取证失败时的处置

保留失败现场（测试输出、`tsc` 输出、任何截图）**原样不动**，停止相关写入，
按 §2 逐项回退，**不得**为了让报告好看而改写已落盘的证据。

## 4　不得回退的东西

- `baseline.md` 的 12 条差异清单与三层事实源定位 —— 是实测结果
- `verification.md` §2 的因果判定（回退组件后 ont_02 通过）—— 是定位证据
