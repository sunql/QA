#!/usr/bin/env bash
# 同 SHA 三轮回归（P0-06.T07 模式）：同一候选 SHA 连跑三轮 CI，
# 逐轮记录「核心集合红数 / 全量失败集合 / 已知环境红命中」。
#
# 用法：./scripts/three_round_regression.sh <run-id> <out-dir> [rounds]
#   <run-id>  该 SHA 在 main 上的 CI run（轮 1 已在跑）
#   <out-dir> 记录输出目录（默认 /tmp/three_rounds）
#   [rounds]  轮数（默认 3）
set -uo pipefail

RUN_ID="${1:?用法: three_round_regression.sh <run-id> [out-dir] [rounds]}"
OUT_DIR="${2:-/tmp/three_rounds}"
ROUNDS="${3:-3}"
mkdir -p "$OUT_DIR"

log() { echo "[$(date '+%H:%M:%S')] $*"; }

for round in $(seq 1 "$ROUNDS"); do
  if [ "$round" -gt 1 ]; then
    log "第 ${round} 轮：对 run ${RUN_ID} 触发复跑（同一 SHA ⇒ 同一代码）"
    gh run rerun "$RUN_ID" || { log "复跑触发失败"; break; }
    sleep 90
  fi
  log "第 ${round} 轮：等待 run ${RUN_ID} 完成…"
  while true; do
    status="$(gh run view "$RUN_ID" --json status -q .status 2>/dev/null)"
    [ "$status" = "completed" ] && break
    [ -z "$status" ] && { log "拿不到 run 状态"; break; }
    sleep 60
  done
  gh run view "$RUN_ID" --json databaseId,conclusion,headSha,createdAt,updatedAt,event \
    > "$OUT_DIR/round${round}.json" 2>/dev/null
  gh run view "$RUN_ID" --json jobs -q '.jobs[] | {name, conclusion, startedAt, completedAt}' \
    > "$OUT_DIR/round${round}_jobs.json" 2>/dev/null
  gh run view "$RUN_ID" --log-failed 2>/dev/null \
    | grep -E "^FAILED |AssertionError|Timeout \(>|ERROR at setup" \
    | sed 's/^[^ ]* *//' | cut -c1-220 | sort -u \
    > "$OUT_DIR/round${round}_fails.txt"
  log "第 ${round} 轮完成：失败用例 $(wc -l < "$OUT_DIR/round${round}_fails.txt" | tr -d ' ') 条"
done

log "三轮结束，记录在 $OUT_DIR"
