# merge-gate 人工裁决记录（PR #205）

> 2026-12-15 · 判据面：核心测试集合 41 → 51（`.github/ci-core-test-set.json`）
> 闸门：merge-gate / failure-set-diff，**退出码 5 = NEEDS_REVIEW（净丢失失败用例）**
> 裁决：**可合并**（admin squash，`323e3ad3`）

## 1. 闸门给出的结论

| 项 | 值 |
|---|---|
| 基线 run | `49448482220`（head `bf480f0e` = main，push 事件）—— 失败 **3 条** |
| PR run | `49450804802`（head `07d2d3c2` = merge(main@bf480f0e, PR head)）—— 失败 **0 条** |
| 净新增 | **0 条** |
| 净丢失 | **3 条** ⇒ 闸门要求人工确认「不是把失败藏起来了」 |
| 核心集合检查 | 声明 **41 个文件**（= **main 的口径**）⇒ 结果 OK（合并后 51 个套件才进入强制范围） |

## 2. 裁决依据（三条独立证据）

### 2.1 本 PR 的 diff 不含任何被测代码

```
.github/ci-core-test-set.json       ← CI 判据文件
scripts/local_release_v12_batch1.sh ← 本地发版脚本（不进 CI）
Harness/changes/**                   ← 归档文档
```

**0 行** Python / TypeScript 变更 ⇒ 结构上不可能「藏掉」测试失败。

### 2.2 基线那 3 条失败的真实性质（拉 job 日志逐条查证，非推测）

| 基线失败项 | 真实性质 | 证据 |
|---|---|---|
| `Frontend / typecheck + coverage`（1 条） | **310 个测试文件全部 passed**（`Test Files 310 passed`）；job 红在**覆盖率门槛**（输出 coverage 报告后 `exit code 1`）⇒ 与「有没有测试失败」无关 | 基线 job 日志尾部 |
| `test_ontology_api.py::testCreateProperty`<br>`test_ontology_api.py::testCreateClassDuplicateAfterSoftDeleteNamesTheTombstone` | **pytest-timeout 600s 级联的下游 setup ERROR**（`Failed: Timeout (>600.0s) from pytest-timeout`）：分片内先有测试挂满 600s，随后这两个用例在 setup 阶段被级联打断 ⇒ **不是断言失败** | 基线 `Backend / integration shard 3` 日志 |

⇒ 三条都是**基线自身的环境/时序红**（CI runner 上 Milvus 相关路径偶发超时 + 覆盖率阈值处于边缘），
在 PR run（同一 tree + merge commit）里 9/9 全绿 ⇒ 未复现。

### 2.3 与批次内先例一致

V1.2 批次 1 的 #197 / #198 / #199–#204 均按同一口径人工裁决并留痕（PR 评论 + 归档），
本 PR 沿用该做法。

## 3. 遗留判据事项（不随合并消失）

- `.github/ci-core-test-set.json` 变更 = **改判据** ⇒ 仍请 CODEOWNER 过目。
- merge-gate **读 main 的判据文件** ⇒ PR 阶段按 41 套件判，**合并后才按 51 套件强制**。
  ⇒ 合并后的 main run 与 T07 三轮复跑，才是 51 套件口径下的真实闸门表现。

## 4. 证据留痕

- PR 评论：`https://github.com/sunql/QA/pull/205#issuecomment-7722789361`
- 基线 run：`49448482220`（失败 job：`Backend / integration shard 3`、`Frontend / typecheck + coverage`）
- PR run：`49450804802`（9/9 success）
