# P0-06.T07｜同版本三次复跑（V1.2 批次 1 收官）

> 2026-12-15 · run `49458655673`（main push，head **`323e3ad3`** = V1.2 批次 1 全部 8 包 + PR #205）
> 原始记录：`runs.csv`（3 轮 × 9 job + 闸门行 = 30 行，列与 `2026-12-13-p009-joint/runs.csv` 一致）

## 1. 结论

| 判据 | 结果 |
|---|---|
| 同一 SHA 连续三轮 | ✅ attempt 1 / 2 / 3，SHA 全为 `323e3ad3` |
| 核心失败 0（连续三轮） | ✅ **三轮均为 0** —— 闸门的「核心测试集合检查（absolute）」每轮结果 **OK** |
| 前端 80% 门槛未降低 | ✅ `vitest.config.ts` thresholds 保持 `lines/functions/branches/statements = 80`，未下调 |
| 每轮 9 个 job 的收集/失败/跳过 | 见 `runs.csv` |

## 2. 三轮明细

| 轮次 | attempt | 9 job 结论 | 核心集合检查 | 备注 |
|---|---|---|---|---|
| 第 1 轮 | 1 | **9/9 success** | OK | |
| 第 2 轮 | 2 | **9/9 success** | OK | `gh run rerun`（同 SHA） |
| 第 3 轮 | 3 | **8/9 success**，`Backend / integration shard 3` = failure | **OK** | 唯一红项**不在**核心集合内（见 §3） |

## 3. 第 3 轮那 1 条红的定性（诚实记录，不粉饰）

- 失败项：`app/tests/integration/test_ontology_api.py::testCreatePropertyClassNotFound`
  （**ERROR at setup**，非断言失败）。
- 根因：分片内 Milvus `collection.flush(timeout=flushTimeoutSeconds())` **挂住**，
  触发 `pytest-timeout` 600s 上限（`Failed: Timeout (>600.0s) from pytest-timeout`），
  其后用例在 setup 阶段被级联打断。
- `test_ontology_api.py` 与 `test_milvus_document_fields.py` **均不在核心测试集合**（51 个 integration 文件）
  ⇒ 闸门「核心集合检查」结果仍为 **OK**，**核心失败 0** 的判据成立。
- 交叉印证：同一族不稳定在更早的基线 run `49448482220`（main@`bf480f0e`）上同样出现
  （`testCreateProperty` / `testCreateClassDuplicateAfterSoftDeleteNamesTheTombstone` 两条 setup ERROR，
  日志同样停在 flush）⇒ 与本批代码无关，是 **CI runner 上 Milvus flush 的时序性挂起**。

## 4. 同一轮里另外两类「红」的定性（供后续对照）

| 现象 | 真实性质 | 证据 |
|---|---|---|
| 基线前端 job 红（`Frontend / typecheck + coverage`） | `Test Files 310 passed (310)`、覆盖率 `86.41/83.11/80.45/86.41` **四项全达标**，却因 `Vitest caught 1 unhandled error during the test run` 退出 1 ⇒ **未处理错误**（jsdom `window.getComputedStyle(elt, pseudoElt)` 逃逸） | 基线 run `49448482220` 前端 job 日志 |
| 闸门 exit 5（净丢失 3 条） | 闸门基线取「PR CI 事件派发**之前**最新完成的 main push run」⇒ 被冻结在旧 run `49448482220`（含上述环境红）；闸门自己会提示「基线 run 的 commit ≠ PR run 的 main 侧底座」 | 闸门 summary |

## 5. 待办（不在本轮范围，但已定位）

**CI 上 Milvus flush 偶发挂起 600s** ⇒ integration 分片假红。属独立工程问题，建议单开一条：
定位 flush 挂起的具体用例（`test_milvus_document_fields.py::TestRoundTrip::*`），
按「超时即失败」改成**用例级超时**（避免一个用例挂住把整个分片打成级联 ERROR），
并评估是否把该文件纳入核心集合（当前不在 ⇒ 这类环境红不会挡闸门，但会污染失败集合对差）。

## 6. 复跑方式（可复现）

```bash
# 同一 run 连跑三轮（不新推 commit ⇒ SHA 不变）
gh run rerun <run_id>     # 依次触发 attempt 2 / attempt 3
# 每轮 job 明细
gh api repos/sunql/QA/actions/runs/<run_id>/attempts/<n>/jobs
```
