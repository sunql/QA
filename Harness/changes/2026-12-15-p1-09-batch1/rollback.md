# P1-09 V1.2 回退方案

## 触发条件

1. 校验器把合法题库误判为非法（误拦）；
2. 题库契约变更导致 P0-05 / ONT-06 的消费方断裂；
3. 生成器产出与仓库内 jsonl 不一致（漂移）。

## 回退步骤（本包**全部为新增**，无既有代码改动 ⇒ 回退不影响生产功能）

| 情形 | 动作 |
|---|---|
| 校验器误判 | 临时改用 `--expected-count` 放宽或临时跳过该题；**不要**删校验规则 |
| 契约不兼容 | `git revert <本批提交>`；消费方（`handoff-p0-05-ont-06.json`）随之回退 |
| 题库漂移 | 重新执行 `python -m scripts.eval.build_fusion_cases` 生成（幂等：同输入同输出） |

```bash
cd backend
# 重新生成（幂等）
.venv/bin/python -m scripts.eval.build_fusion_cases
# 复验
.venv/bin/python -m scripts.eval.validate_cases \
  --input scripts/eval/fixtures/fusion/cases.jsonl --expected-count 40 \
  --plans scripts/eval/fixtures/fusion/plans.jsonl \
  --roster scripts/eval/fixtures/fusion/roster.jsonl
```

## 回退后复验

```bash
.venv/bin/python -m pytest -q -p no:randomly app/tests/unit/test_p1_09_cases.py
```

期望：21 passed（若已 revert 则该文件一并消失，消费方改用旧 `golden.json`）。

## 残留风险

- **已批准题数仍为 0**：回退不影响这一事实（业务确认未做）。
- 40 题全部 `candidate` ⇒ 不得被任何下游当作金标签署。
