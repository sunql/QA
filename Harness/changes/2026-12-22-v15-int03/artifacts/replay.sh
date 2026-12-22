#!/usr/bin/env bash
# INT-03 复跑脚本（V1.5 A 线 · 真实模型融合与评测收口）
#
# 用法：
#   cd backend && bash ../Harness/changes/2026-12-22-v15-int03/artifacts/replay.sh
#
# 前置（一次性环境准备，见 verification.md §1）：
#   - 专用测试库 qa_metadata_test_v15a @ localhost:5434（alembic head = 0225）
#   - 测试库内已登记本地模型 llm_config（127.0.0.1 端点）+ 受控名单 system_config
#   - SECRET_KEY 与 docker/.env 一致（用于解密模型 key）
set -euo pipefail

cd "$(dirname "$0")/../../../../backend" || exit 2

: "${TEST_DATABASE_URL:=postgresql+asyncpg://qa_user:***@localhost:5434/qa_metadata_test_v15a}"
export TEST_DATABASE_URL
export DATABASE_URL="$TEST_DATABASE_URL"
OUT="${OUT:-/tmp/v15-int03-replay}"
MODEL="${MODEL:-Qwen3.8-27B-4bit}"
rm -rf "$OUT"
mkdir -p "$OUT"

echo "== 1/6 名册校验（逐题绑定 / 未绑定项 / 12 项争议） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 --today "$(date -u +%F)" \
  roster --out-dir "$OUT/roster" || echo "   （退出码 $?：批准为空 ⇒ 正式集合阻塞）"

echo "== 2/6 导出运行样本 =="
.venv/bin/python -m scripts.eval.run_fusion_v15 samples --out "$OUT/samples.jsonl"

echo "== 3/6 四模式真实模型跑（D1～D7 派生样本 × 00/10/01/11） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 generate \
  --db-url "$TEST_DATABASE_URL" --model-ref "$MODEL" \
  --modes 00,10,01,11 --batch "v15-int03-replay" \
  --candidate-version "$(git rev-parse --short HEAD)" \
  --out-dir "$OUT/run" || echo "   （退出码 $?：含 FAIL / BLOCKED ⇒ 不得计正式得分）"

echo "== 4/6 模式对照（10/01/11 vs 00） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 diff \
  --runs "$OUT/run/runs.jsonl" --out "$OUT/mode-diff.csv" || true

echo "== 5/6 三类退化注入（过时引用 / 错误口径 / 越权） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 degrade \
  --results "$OUT/run/results.jsonl" --out "$OUT/degradation.csv" || true

echo "== 6/6 撤权探针（J04 样本：只撤销制度原件，复问同题） =="
.venv/bin/python -m scripts.eval.run_fusion_v15 revoke \
  --db-url "$TEST_DATABASE_URL" --model-ref "$MODEL" \
  --sample V15-ORG-A --mode 10 --out "$OUT/j04-sample.json" || true

echo "== 评分（只评业务已签核题；批准为空 ⇒ 阻塞） =="
.venv/bin/python -m scripts.eval.p1_09_review --cases "$OUT/samples.jsonl" \
  score --results "$OUT/run/results.jsonl" --out "$OUT/score.json" \
  --allow-unapproved || echo "   （退出码 $?：候选预跑 ⇒ 不得作为正式评分结论）"

echo "产物目录：$OUT"
