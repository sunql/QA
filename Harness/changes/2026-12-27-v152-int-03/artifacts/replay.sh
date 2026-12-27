#!/usr/bin/env bash
# V1.5.2 INT-03 · A5 复跑脚本（融合评测与退化裁决 · 第 3 批）
#
# 用法：
#   cd backend && bash ../Harness/changes/2026-12-27-v152-int-03/artifacts/replay.sh
#
# 前置（一次性环境准备，见 verification.md §1）：
#   - 专用测试库 qa_metadata_test_v152_a5 @ localhost:5434（alembic head = 0233）
#   - 库内已登记本地模型 llm_config（127.0.0.1:8888/v1）+ 受控名单 system_config
#   - SECRET_KEY 与主仓 .env 一致（用于解密模型 key）
#
# ⚠️ 真实模型档另需 V15_INT03_MODEL_NAME / V15_INT03_MODEL_ENDPOINT /
#   V15_INT03_MODEL_API_KEY（**只走环境变量，不进仓库**）
set -euo pipefail

cd "$(dirname "$0")/../../../../backend" || exit 2

: "${TEST_DATABASE_URL:=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v152_a5}"
export TEST_DATABASE_URL
export DATABASE_URL="$TEST_DATABASE_URL"
OUT="${OUT:-/tmp/v152-int03-replay}"
MODEL="${MODEL:-Qwen3.8-27B-4bit}"
rm -rf "$OUT"
mkdir -p "$OUT"

echo "== 1/9 名册校验（逐题绑定 / 未绑定项 / 12 项争议处置 / 实际名册） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 --today "$(date -u +%F)" \
  roster --out-dir "$OUT/roster" || echo "   （退出码 $?：批准为空 ⇒ 正式集合阻塞）"

echo "== 2/9 导出运行样本（6 采购数据题 + 2 合同事实题） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 samples --out "$OUT/samples.jsonl"

echo "== 3/9 四模式真实模型跑（8 题 × 00/10/01/11 = 32 条） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 generate \
  --db-url "$TEST_DATABASE_URL" --model-ref "$MODEL" --sample-set all \
  --modes 00,10,01,11 --batch "v152-int03-replay" \
  --candidate-version "$(git rev-parse --short HEAD)" \
  --out-dir "$OUT/run" || echo "   （退出码 $?：含 FAIL / BLOCKED ⇒ 不得计正式得分）"

echo "== 4/9 冲突场景（制度口径与数据相左） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 generate \
  --db-url "$TEST_DATABASE_URL" --model-ref "$MODEL" --sample-set all \
  --modes 10 --batch "v152-int03-replay-conflict" --doc-scenario conflict \
  --out-dir "$OUT/conflict" || true

echo "== 5/9 无命中场景（检索零命中） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 generate \
  --db-url "$TEST_DATABASE_URL" --model-ref "$MODEL" --sample-set all \
  --modes 10 --batch "v152-int03-replay-nohit" --doc-scenario no-hit \
  --out-dir "$OUT/nohit" || true

echo "== 6/9 撤权探针（J04 样本：只撤销原件，复问同题） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 revoke \
  --db-url "$TEST_DATABASE_URL" --model-ref "$MODEL" \
  --sample V15-ORG-A --mode 10 --out "$OUT/j04-policy.json" || true
.venv/bin/python -m scripts.eval.run_fusion_v15 revoke \
  --db-url "$TEST_DATABASE_URL" --model-ref "$MODEL" \
  --sample FUSION-013 --mode 10 --out "$OUT/j04-contract.json" || true

echo "== 7/9 模式对照 + 三类退化 + 评分 =="
.venv/bin/python -m scripts.eval.run_fusion_v15 diff \
  --runs "$OUT/run/runs.jsonl" --out "$OUT/mode-diff.csv" || true
.venv/bin/python -m scripts.eval.run_fusion_v15 degrade \
  --results "$OUT/run/results.jsonl" --out "$OUT/degradation.csv" || true
.venv/bin/python -m scripts.eval.p1_09_review --cases "$OUT/samples.jsonl" \
  score --results "$OUT/run/results.jsonl" --out "$OUT/score.json" \
  --allow-unapproved || echo "   （退出码 $?：候选预跑 ⇒ 不得作为正式评分结论）"

echo "== 8/9 实际名册（approved-roster.csv） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 --today "$(date -u +%F)" \
  approved-roster --out "$OUT/approved-roster.csv" \
  --runs "$OUT/run/runs.jsonl" || echo "   （退出码 $?：批准为空 ⇒ 正式集合阻塞）"

echo "== 9/9 四模式结果表（mode-results.csv） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 mode-results \
  --runs "$OUT/run/runs.jsonl" \
  --cases "scripts/eval/fixtures/fusion/cases.jsonl,$OUT/samples.jsonl" \
  --score "$OUT/score.json" --out "$OUT/mode-results.csv"

echo "产物目录：$OUT"
