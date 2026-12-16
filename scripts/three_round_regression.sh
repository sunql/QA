#!/usr/bin/env bash
# 同 SHA 三轮回归驱动（main push run 的三次 attempt）。
#
# ⚠️ **两处必须这么写**（2026-12-16 实测踩坑）：
# 1. 对 gh 的**瞬时失败要重试**（原版遇空 status 直接 break ⇒ 17:40 误判
#    「复跑触发失败」并结束脚本 ⇒ 轮 2/3 差点没跑成）；
# 2. 复跑**以 attempt 计数真的涨了**才算触发成功（run 还在跑时 gh 会返回
#    "cannot be rerun; This workflow is already running"）。
set -uo pipefail
RUN_ID="${1:-49750991830}"
OUT_DIR="${2:-/tmp/three_rounds}"
#: 轮次 = 同一 run 的几次 attempt（「同 SHA 三轮」⇒ 3）。
ROUNDS="${ROUNDS:-3}"
mkdir -p "$OUT_DIR"
log() { echo "[$(date '+%H:%M:%S')] $*"; }

_json() { gh run view "$RUN_ID" --json status,conclusion,attempt "$@" 2>/dev/null; }

# 等某个 attempt 跑完（瞬时失败 ⇒ 重试，不退出）
wait_attempt() {
  local want="$1" out status attempt
  while true; do
    out="$(_json)"
    status="$(printf '%s' "$out" | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("status",""))
except Exception: print("")' 2>/dev/null)"
    attempt="$(printf '%s' "$out" | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("attempt",""))
except Exception: print("")' 2>/dev/null)"
    if [ -n "$status" ] && [ "$status" = "completed" ] && [ "$attempt" = "$want" ]; then
      log "attempt ${want} 完成"; return 0
    fi
    sleep 45
  done
}

# 触发下一次复跑（等 attempt 计数真的涨了才算成功）
trigger_next() {
  local from="$1" out attempt
  while true; do
    gh run rerun "$RUN_ID" >/dev/null 2>&1
    sleep 20
    attempt="$(_json | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("attempt",""))
except Exception: print("")' 2>/dev/null)"
    if [ -n "$attempt" ] && [ "$attempt" -gt "$from" ]; then
      log "已触发 attempt $((from + 1))"; return 0
    fi
    sleep 30
  done
}

record() {
  local round="$1" want="$2"
  _json > "$OUT_DIR/attempt${want}.json" 2>/dev/null
  gh run view "$RUN_ID" --json jobs -q '.jobs[] | {name, conclusion, startedAt, completedAt, attempt}' \
    > "$OUT_DIR/attempt${want}_jobs.json" 2>/dev/null
  gh run view "$RUN_ID" --log-failed 2>/dev/null \
    | grep -E "^FAILED |AssertionError|Timeout \(>|ERROR at setup" \
    | sed 's/^[^ ]* *//' | cut -c1-220 | sort -u \
    > "$OUT_DIR/attempt${want}_fails.txt" 2>/dev/null
  # 兼容旧文件名（按**轮次号**）：轮 N = 第 N 次 attempt。
  cp "$OUT_DIR/attempt${want}.json" "$OUT_DIR/round${round}.json"
  cp "$OUT_DIR/attempt${want}_jobs.json" "$OUT_DIR/round${round}_jobs.json"
  cp "$OUT_DIR/attempt${want}_fails.txt" "$OUT_DIR/round${round}_fails.txt"
  log "第 ${round} 轮记录完成（attempt ${want}）：失败用例 $(wc -l < "$OUT_DIR/attempt${want}_fails.txt" | tr -d ' ') 条"
}

# 当前 attempt（可能已在跑）
cur="$(_json | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("attempt",1))
except Exception: print(1)' 2>/dev/null)"
# ⚠️ 轮次 = **同一 run 的三次 attempt**（轮 1 = 既有 push run，轮 2/3 = 复跑）。
#   原版循环是 `for round in 2 3` ⇒ 一次调用只触发**一次**复跑 ⇒ 最多拿到
#   attempt 1/2 两个 attempt，**凑不出三轮**（2026-12-17 B03 复核发现；
#   #221 的归档表能列三轮，是因为人工另外补触发过 attempt 3）。
#   ⇒ 改成三轮循环：每轮先等 attempt 跑完并记录，再触发下一次复跑。
for ((round=1; round<=ROUNDS; round++)); do
  want="${cur}"
  wait_attempt "$want"
  record "$round" "$want"
  if [ "$round" -lt "$ROUNDS" ]; then
    trigger_next "$want"
    cur=$((want + 1))
  fi
done
log "${ROUNDS} 轮结束，记录在 $OUT_DIR"
