#!/usr/bin/env bash
# A05 · P0-05 复跑脚本（V1.4 W1 首日产物重放）
# 用法：sh Harness/changes/2026-12-17-v14-a05-g2/artifacts/replay.sh
# 前提：backend/.venv 已 uv sync --frozen --extra dev；测试库 qa_metadata_test_v14a05 可用。
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "$0")/../../../.." && pwd)"
BACKEND="$REPO_ROOT/backend"
ARCH="$(dirname "$0")"

export TEST_DATABASE_URL="${TEST_DATABASE_URL:-postgresql+asyncpg://qa_user:qa_pg_dev_2026@localhost:5433/qa_metadata_test_v14a05}"
export TEST_NEO4J_URI="${TEST_NEO4J_URI:-bolt://localhost:7688}"
export MILVUS_DB_NAME="${MILVUS_DB_NAME:-qa_v14a05}"

cd "$BACKEND"

echo "== 1. A05 套件（串行锁）=="
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/unit/test_v14_a05_main_record.py \
  app/tests/integration/test_v14_a05_runner.py

echo "== 2. 160 主记录槽位（40 题 × 4 模式）=="
.venv/bin/python -m scripts.eval.run_fusion plan \
  --out "$ARCH/main-record-slots.csv" --batch formal-40x4

echo "== 3. D1–D7 × 00 模式实跑（批次 smoke-v14a05-w1-00）=="
.venv/bin/python -m scripts.eval.run_fusion smoke \
  --db-url "$TEST_DATABASE_URL" --modes 00 \
  --samples D1,D2,D3,D4,D5,D6,D7 \
  --batch smoke-v14a05-w1-00 --out-dir "$ARCH" --resume

echo "== 4. D1–D7 × 四模式技术冒烟（批次 smoke-v14a05-w1-4mode）=="
.venv/bin/python -m scripts.eval.run_fusion smoke \
  --db-url "$TEST_DATABASE_URL" --modes 00,10,01,11 \
  --samples D1,D2,D3,D4,D5,D6,D7 \
  --batch smoke-v14a05-w1-4mode --out-dir "$ARCH" --resume

echo "== 5. 模式对照 → mode-diff.csv =="
.venv/bin/python -m scripts.eval.run_fusion diff \
  --runs "$ARCH/runs.jsonl" --out "$ARCH/mode-diff.csv"

echo "== 6. A04 工具消费（批准快照 / 清单 / 评分门禁）=="
.venv/bin/python -m scripts.eval.p1_09_review precheck --out "$ARCH/a04-approval-gap.csv" || echo "exit=$?（3=业务批准为空，正式集合阻塞）"
.venv/bin/python -m scripts.eval.p1_09_review manifest --out "$ARCH/a04-approved-manifest.json"
.venv/bin/python -m scripts.eval.p1_09_review score --results "$ARCH/runs.jsonl" \
  --out "$ARCH/a04-score.json" --allow-unapproved || echo "exit=$?（3=非正式集合，不得作为正式评分结论）"

echo "== 完成；主记录：$ARCH/runs.jsonl =="
