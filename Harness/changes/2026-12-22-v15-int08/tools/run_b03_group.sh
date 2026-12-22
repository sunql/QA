#!/usr/bin/env bash
# B03-QA 单组实验驱动（V1.5.1 · INT-08）
#
# 用法（从仓库根目录调用）：
#   B03_PYTEST_LOCK=1 Harness/changes/2026-12-22-v15-int08/tools/run_b03_group.sh \
#     <A|B|C|D> <绝对且尚未存在的 OUT_DIR> <pytest 参数...>
#
# 行为：
# 1. 先过 scripts/ci/b03_experiment_guard.py group 守卫 —— 开关不符/目标不隔离
#    直接退出码 2，不会启动 pytest；输出的脱敏环境快照落 $OUT/env.json。
# 2. 强制 WIKI_VECTOR_SYNC_ENABLED=true（四组均保留向量同步主开关）。
# 3. 导出 QA_PHASE_LOG / QA_OPS_LOG / QA_SESSION_LOG，加载 ci_phase_times 插件，
#    记录 files.txt / files.nul / pytest.log / exit-code.txt。
# 4. 不修改 CI 分片算法、超时或测试门槛；调用方负责传入该组要跑的文件/节点。
set -euo pipefail

usage() {
  echo "usage: $0 <A|B|C|D> <绝对新目录 OUT_DIR> <pytest 参数...>" >&2
  exit 4
}
[[ $# -ge 3 ]] || usage
GROUP=$1
OUT=$2
shift 2
[[ "$GROUP" =~ ^[ABCD]$ ]] || usage
[[ "$OUT" = /* && ! -e "$OUT" ]] || { echo "拒绝：OUT 必须是绝对且尚未存在的目录" >&2; exit 4; }

ROOT=$(cd "$(dirname "$0")/../../../.." && pwd)
mkdir -p "$OUT"

(cd "$ROOT" && python3 scripts/ci/b03_experiment_guard.py group --group "$GROUP" --json > "$OUT/env.json") || exit 2

export WIKI_VECTOR_SYNC_ENABLED=true
export QA_PHASE_LOG="$OUT/phases.jsonl"
export QA_OPS_LOG="$OUT/operations.jsonl"
export QA_SESSION_LOG="$OUT/session.json"
export PYTHONPATH="$ROOT/backend${PYTHONPATH:+:$PYTHONPATH}"
printf '%s\n' "$@" > "$OUT/files.txt"
printf '%s\0' "$@" > "$OUT/files.nul"

cd "$ROOT/backend"
set +e
if [[ "${B03_PYTEST_LOCK:-0}" == "1" && -f /tmp/qa_pytest_lock.py ]]; then
  python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
    -p ci_phase_times --durations=50 --durations-min=1 "$@" > "$OUT/pytest.log" 2>&1
else
  .venv/bin/python -m pytest -q -p no:randomly \
    -p ci_phase_times --durations=50 --durations-min=1 "$@" > "$OUT/pytest.log" 2>&1
fi
rc=$?
set -e
printf '%s\n' "$rc" > "$OUT/exit-code.txt"
tail -n 20 "$OUT/pytest.log"
exit "$rc"
